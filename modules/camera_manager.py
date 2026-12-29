"""Camera CRUD + connection testing + ONVIF discovery endpoints."""
from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, url_for)

from database import db
from modules.auth import login_required, role_required, current_user
from modules.utils import encrypt_secret, gen_token, log_activity, utcnow_iso

bp = Blueprint("camera_manager", __name__, url_prefix="/cameras")

CAM_TYPES = ["usb", "browser", "rtsp", "ip", "onvif"]
TYPE_LABELS = {"usb": "USB Webcam", "browser": "Android Browser", "rtsp": "Android RTSP",
               "ip": "IP Camera", "onvif": "ONVIF Camera"}


def _manager():
    return current_app.extensions["camera_manager"]


def _row_for_form():
    return {"id": None, "name": "", "camera_type": "usb", "location": "",
            "device_index": 0, "rtsp_url": "", "ip_address": "", "stream_path": "",
            "username": "", "port": 554, "ai_enabled": 1, "is_enabled": 1}


@bp.route("/")
@login_required
def index():
    rows = db.query("SELECT * FROM cameras ORDER BY id")
    statuses = {s["camera_id"]: s for s in _manager().all_status()}
    logs = db.query("SELECT * FROM camera_status_logs ORDER BY id DESC LIMIT 40")
    webcam_list = []
    return render_template("cameras/index.html", rows=rows, statuses=statuses,
                           type_labels=TYPE_LABELS, cam_types=CAM_TYPES, logs=logs)


@bp.route("/new", methods=["GET", "POST"])
@role_required("investigator")
def create():
    if request.method == "POST":
        try:
            cid = _save_camera(None)
        except ValueError as exc:
            flash(str(exc), "danger")
            return render_template("cameras/form.html", row=_row_for_form(),
                                   type_labels=TYPE_LABELS, cam_types=CAM_TYPES)
        flash("Camera added.", "success")
        ctype = request.form.get("camera_type") or "usb"
        if ctype == "browser":
            from datetime import datetime, timedelta, timezone
            token = gen_token(24)
            expires = (datetime.now(timezone.utc) +
                       timedelta(hours=current_app.config["DEVICE_SESSION_HOURS"]))
            label = (request.form.get("device_label") or "").strip()
            db.execute(
                "INSERT INTO device_sessions (token, camera_id, device_label, user_id, "
                "ip_address, expires_at) VALUES (?,?,?,?,?,?)",
                (token, cid, label, current_user()["id"], request.remote_addr or "",
                 expires.strftime("%Y-%m-%dT%H:%M:%SZ")))
            log_activity("device_session_create", "camera", cid)
            row = db.query("SELECT * FROM cameras WHERE id=?", (cid,), one=True)
            row = dict(row)
            row.pop("password_enc", None)
            return render_template(
                "cameras/form.html", row=row, type_labels=TYPE_LABELS,
                cam_types=CAM_TYPES, generated_token=token,
                mobile_url=f"{request.url_root.rstrip('/')}/monitoring/mobile",
                expires=expires.strftime("%d %b %Y, %H:%M UTC"))
        if request.form.get("start_now"):
            _manager().start(cid)
        return redirect(url_for("camera_manager.index"))
    webcams = []
    return render_template("cameras/form.html", row=_row_for_form(), webcams=webcams,
                           type_labels=TYPE_LABELS, cam_types=CAM_TYPES)


@bp.route("/<int:cid>/edit", methods=["GET", "POST"])
@role_required("investigator")
def edit(cid):
    row = db.query("SELECT * FROM cameras WHERE id=?", (cid,), one=True)
    if not row:
        abort(404)
    if request.method == "POST":
        try:
            _save_camera(cid)
        except ValueError as exc:
            flash(str(exc), "danger")
            return render_template("cameras/form.html", row=row, type_labels=TYPE_LABELS,
                                   cam_types=CAM_TYPES)
        w = _manager().worker(cid)
        if w and w.is_alive():
            fresh = db.query("SELECT * FROM cameras WHERE id=?", (cid,), one=True)
            w.reload_config(fresh)
        flash("Camera updated.", "success")
        return redirect(url_for("camera_manager.index"))
    row = dict(row)
    row.pop("password_enc", None)
    return render_template("cameras/form.html", row=row, type_labels=TYPE_LABELS,
                           cam_types=CAM_TYPES)


def _save_camera(cid):
    f = request.form
    name = (f.get("name") or "").strip()
    ctype = f.get("camera_type") or "usb"
    if ctype not in CAM_TYPES:
        raise ValueError("Invalid camera type.")
    if not name:
        raise ValueError("Camera name is required.")
    rtsp_url = (f.get("rtsp_url") or "").strip()
    ip = (f.get("ip_address") or "").strip()
    if ctype in ("rtsp", "ip", "onvif") and not (rtsp_url or ip):
        raise ValueError("RTSP URL or IP address is required for stream cameras.")
    values = dict(
        name=name, camera_type=ctype, location=(f.get("location") or "").strip(),
        device_index=int(f.get("device_index") or 0),
        rtsp_url=rtsp_url, ip_address=ip,
        stream_path=(f.get("stream_path") or "").strip(),
        username=(f.get("username") or "").strip(),
        port=int(f.get("port") or 554),
        ai_enabled=1 if f.get("ai_enabled") else 0,
        is_enabled=1 if f.get("is_enabled") else 0)
    pwd = f.get("password") or ""
    if cid:
        old = db.query("SELECT password_enc FROM cameras WHERE id=?", (cid,), one=True)
        values["password_enc"] = encrypt_secret(pwd) if pwd else (old["password_enc"] if old else "")
        sets = ", ".join(f"{k}=?" for k in values)
        db.execute(f"UPDATE cameras SET {sets}, updated_at=? WHERE id=?",
                   (*values.values(), utcnow_iso(), cid))
        log_activity("camera_edit", "camera", cid)
        return cid
    values["password_enc"] = encrypt_secret(pwd)
    values["added_by"] = current_user()["id"]
    cols = list(values.keys())
    cid = db.execute(
        f"INSERT INTO cameras ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        tuple(values.values()))
    log_activity("camera_add", "camera", cid, ctype)
    return cid


@bp.route("/<int:cid>/delete", methods=["POST"])
@role_required("investigator")
def delete(cid):
    _manager().remove(cid)
    db.execute("DELETE FROM cameras WHERE id=?", (cid,))
    log_activity("camera_delete", "camera", cid)
    flash("Camera removed.", "success")
    return redirect(url_for("camera_manager.index"))


# ------------------------------------------------------------ control API
@bp.route("/api/<int:cid>/control", methods=["POST"])
@login_required
def api_control(cid):
    action = (request.get_json(silent=True) or {}).get("action") \
        or request.form.get("action")
    m = _manager()
    if action == "start":
        ok, msg = m.start(cid)
    elif action == "stop":
        ok, msg = m.stop(cid)
    elif action == "pause":
        ok, msg = m.pause(cid)
    elif action == "resume":
        ok, msg = m.resume(cid)
    elif action == "restart":
        ok, msg = m.restart(cid)
    else:
        return jsonify({"ok": False, "error": "unknown action"}), 400
    return jsonify({"ok": ok, "message": msg})


@bp.route("/api/<int:cid>/ai", methods=["POST"])
@login_required
def api_toggle_ai(cid):
    enabled = 1 if (request.get_json(silent=True) or {}).get("enabled") else 0
    db.execute("UPDATE cameras SET ai_enabled=?, updated_at=? WHERE id=?",
               (enabled, utcnow_iso(), cid))
    w = _manager().worker(cid)
    if w and w.is_alive():
        with w._lock:
            w.cam["ai_enabled"] = enabled
            if not enabled:
                w.last_detections, w.last_candidates = [], {}
    log_activity("camera_ai_toggle", "camera", cid, f"enabled={enabled}")
    return jsonify({"ok": True, "ai_enabled": bool(enabled)})


@bp.route("/api/status")
@login_required
def api_status():
    return jsonify({"cameras": _manager().all_status(),
                    "ai": _ai_status_safe()})


def _ai_status_safe():
    try:
        from ai import pipeline
        return pipeline.ai_status()
    except Exception as exc:
        return {"yolo_state": "unknown", "dino_state": "unknown", "error": str(exc),
                "matching_ready": False}


# ---------------------------------------------------------- test connection
@bp.route("/api/test", methods=["POST"])
@role_required("investigator")
def api_test():
    """Test a camera configuration without saving it (or test a saved row)."""
    data = request.get_json(silent=True) or request.form.to_dict()
    ctype = data.get("camera_type") or "usb"
    if cid := data.get("id"):
        row = db.query("SELECT * FROM cameras WHERE id=?", (cid,), one=True)
        if row:
            from modules.utils import decrypt_secret
            data.setdefault("username", row["username"])
            data.setdefault("password", decrypt_secret(row["password_enc"]))
            data.setdefault("rtsp_url", row["rtsp_url"])
            data.setdefault("ip_address", row["ip_address"])
            data.setdefault("stream_path", row["stream_path"])
            data.setdefault("port", row["port"])
            data.setdefault("device_index", row["device_index"])
            ctype = row["camera_type"]
    result = {"ok": False, "message": "", "latency_ms": None}
    import time as _t
    started = _t.time()
    try:
        if ctype == "usb":
            from camera.usb_camera import open_capture
            idx = int(data.get("device_index") or 0)
            cap = open_capture(idx)
            if cap is None:
                result["message"] = f"USB camera {idx} could not be opened."
            else:
                ok, frame = cap.read()
                cap.release()
                if ok and frame is not None:
                    result["ok"] = True
                    result["message"] = f"USB camera {idx} OK ({frame.shape[1]}x{frame.shape[0]})."
                else:
                    result["message"] = f"USB camera {idx} opened but returned no frame."
        elif ctype == "browser":
            result["ok"] = True
            result["message"] = ("Browser cameras connect from the phone page. "
                                 "Open /mobile-camera on the phone and enter the device token.")
        else:
            from camera.rtsp_camera import open_capture
            cfg = {"rtsp_url": data.get("rtsp_url"), "ip_address": data.get("ip_address"),
                   "stream_path": data.get("stream_path"), "port": data.get("port"),
                   "username": data.get("username"), "password": data.get("password")}
            cap, url = open_capture(cfg)
            if cap is None:
                result["message"] = (f"Could not open stream ({url or 'no URL'}). "
                                     "Check IP, credentials, stream path, firewall, and that "
                                     "Wi-Fi client isolation is off.")
            else:
                ok, frame = cap.read()
                cap.release()
                if ok and frame is not None:
                    result["ok"] = True
                    result["message"] = f"Stream OK ({frame.shape[1]}x{frame.shape[0]})."
                else:
                    result["message"] = "Stream opened but no frame arrived (wrong path or codec)."
    except Exception as exc:
        result["message"] = f"Test error: {exc}"
    result["latency_ms"] = int((_t.time() - started) * 1000)
    return jsonify(result)


# ------------------------------------------------------------ ONVIF routes
@bp.route("/api/onvif/discover", methods=["POST"])
@role_required("investigator")
def api_onvif_discover():
    from camera.onvif_discovery import discover_onvif_cameras
    found = discover_onvif_cameras(timeout=4)
    return jsonify({"ok": True, "devices": found,
                    "note": "Discovery uses WS-Discovery multicast; it cannot cross VLANs "
                            "or networks that block multicast. Add cameras manually if empty."})


@bp.route("/api/onvif/stream-uri", methods=["POST"])
@role_required("investigator")
def api_onvif_stream_uri():
    from camera.onvif_discovery import onvif_get_stream_uri, onvif_list_profiles, rtsp_url_from_onvif
    data = request.get_json(silent=True) or {}
    url = (data.get("device_url") or "").strip()
    user = data.get("username") or ""
    pwd = data.get("password") or ""
    if not url:
        return jsonify({"ok": False, "error": "device_url required"}), 400
    profiles, err = onvif_list_profiles(url, user, pwd)
    token = (data.get("profile_token") or (profiles[0] if profiles else "000"))
    uri, err = onvif_get_stream_uri(url, user, pwd, token)
    if not uri:
        return jsonify({"ok": False, "error": err, "profiles": profiles})
    return jsonify({"ok": True, "stream_uri": uri,
                    "rtsp_url": rtsp_url_from_onvif(uri, user, pwd),
                    "profiles": profiles})


# ------------------------------------------------------------ webcam probe
@bp.route("/api/webcams")
@role_required("investigator")
def api_webcams():
    from camera.usb_camera import list_webcams
    return jsonify({"devices": list_webcams()})
