"""Live monitoring: MJPEG streaming for every camera type, multi-camera grid,
Android browser camera page + authenticated frame transport.

Streaming design:
- Server-captured cameras (usb/rtsp/ip/onvif): MJPEG over HTTP from the
  per-camera worker's annotated JPEG buffer - separate from AI inference so
  the stream never freezes while models run.
- Browser cameras: the phone pushes JPEG frames via POST (device-token
  authenticated); viewers pull the same MJPEG buffer. This works over plain
  LAN HTTP; for the phone's camera permission the local HTTPS setup in the
  README is required.
"""
import json

from flask import (Blueprint, Response, abort, current_app, flash, jsonify,
                   redirect, render_template, request, session, url_for)

from database import db
from modules.auth import login_required, role_required, current_user
from modules.utils import gen_token, log_activity, utcnow_iso

bp = Blueprint("multi_camera", __name__, url_prefix="/monitoring")

MJPEG_BOUNDARY = "findtrackframe"


def placeholder_jpeg(text="OFFLINE / NOT STARTED"):
    """Plain grey JPEG placeholder - clearly marked, never fakes live video."""
    import numpy as np
    try:
        import cv2
    except ImportError:                      # pragma: no cover
        return b""
    img = np.full((270, 480, 3), 38, dtype=np.uint8)
    img[:, :] = (48, 42, 34)
    cv2.putText(img, "FINDTRACK AI", (130, 110), cv2.FONT_HERSHEY_SIMPLEX,
                0.9, (222, 179, 92), 2, cv2.LINE_AA)
    cv2.putText(img, text, (120, 160), cv2.FONT_HERSHEY_SIMPLEX,
                0.6, (200, 200, 200), 1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
    return buf.tobytes() if ok else b""


# ---------------------------------------------------------------- pages
@bp.route("/")
@login_required
def live():
    cams = db.query("SELECT * FROM cameras WHERE is_enabled=1 ORDER BY id")
    return render_template("monitoring/live.html", cams=cams,
                           max_cameras=current_app.config["MAX_CONCURRENT_CAMERAS"])


@bp.route("/mobile", methods=["GET", "POST"])
def mobile():
    """Phone page. The device token IS the authentication."""
    token = (request.args.get("token") or request.form.get("token") or "").strip()
    if request.method == "POST":
        token = (request.form.get("token") or "").strip()
        row = _valid_session(token)
        if row:
            return redirect(url_for("multi_camera.mobile", token=token))
        flash("Invalid or expired device token.", "danger")
    sess = _valid_session(token)
    cams = []
    if current_user():
        cams = db.query("SELECT id, name, camera_type, location FROM cameras "
                        "WHERE camera_type='browser' ORDER BY id")
    return render_template("monitoring/mobile_camera.html", sess=sess, token=token, cams=cams)


@bp.route("/mobile/claim", methods=["POST"])
@role_required("investigator")
def mobile_claim():
    """Investigator generates a device session token for a browser camera."""
    cid = int(request.form.get("camera_id") or 0)
    label = (request.form.get("device_label") or "").strip()
    cam = db.query("SELECT * FROM cameras WHERE id=? AND camera_type='browser'",
                   (cid,), one=True)
    if not cam:
        abort(404)
    token = gen_token(24)
    from datetime import datetime, timedelta, timezone
    expires = (datetime.now(timezone.utc) +
               timedelta(hours=current_app.config["DEVICE_SESSION_HOURS"]))
    db.execute("INSERT INTO device_sessions (token, camera_id, device_label, user_id, "
               "ip_address, expires_at) VALUES (?,?,?,?,?,?)",
               (token, cid, label, current_user()["id"], request.remote_addr or "",
                expires.strftime("%Y-%m-%dT%H:%M:%SZ")))
    log_activity("device_session_create", "camera", cid)
    flash(f"Device token created for {cam['name']}. Open the mobile page on the phone.",
          "success")
    return redirect(url_for("multi_camera.sessions"))


@bp.route("/mobile/sessions")
@role_required("investigator")
def sessions():
    rows = db.query(
        "SELECT ds.*, c.name AS camera_name FROM device_sessions ds "
        "JOIN cameras c ON c.id=ds.camera_id ORDER BY ds.id DESC LIMIT 100")
    cams = db.query("SELECT id, name FROM cameras WHERE camera_type='browser' ORDER BY id")
    return render_template("monitoring/sessions.html", rows=rows, cams=cams)


@bp.route("/mobile/sessions/<int:sid>/revoke", methods=["POST"])
@role_required("investigator")
def revoke_session(sid):
    db.execute("UPDATE device_sessions SET is_active=0 WHERE id=?", (sid,))
    log_activity("device_session_revoke", "device_session", sid)
    flash("Device session revoked.", "success")
    return redirect(url_for("multi_camera.sessions"))


def _valid_session(token):
    if not token:
        return None
    row = db.query("SELECT ds.*, c.name AS camera_name, c.location AS camera_location "
                   "FROM device_sessions ds JOIN cameras c ON c.id=ds.camera_id "
                   "WHERE ds.token=? AND ds.is_active=1", (token,), one=True)
    if not row:
        return None
    if row["expires_at"]:
        from datetime import datetime, timezone
        try:
            exp = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp:
                return None
        except ValueError:
            return None
    return row


# ---------------------------------------------------------------- MJPEG
def _mjpeg_response(worker):
    def generate():
        last_ver = -1
        idle = 0
        while True:
            jpeg = worker.get_jpeg() if worker.is_alive() else None
            if jpeg is None:
                idle += 1
                # offline placeholder frame (clearly marked, not real video)
                yield placeholder_jpeg()
                if worker._stop_evt.is_set() or idle > 1800:
                    break
                time_sleep(0.5)
                continue
            idle = 0
            if worker._jpeg_ver == last_ver:
                time_sleep(0.08)
                continue
            last_ver = worker._jpeg_ver
            yield (b"--" + MJPEG_BOUNDARY.encode() + b"\r\n"
                   b"Content-Type: image/jpeg\r\n"
                   b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
                   + jpeg + b"\r\n")
            time_sleep(0.03)
    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=" + MJPEG_BOUNDARY)


def time_sleep(s):
    import time
    time.sleep(s)


@bp.route("/stream/<int:cid>")
@login_required
def stream(cid):
    """MJPEG stream for any started camera."""
    m = current_app.extensions["camera_manager"]
    w = m.worker(cid)
    if not w or not w.is_alive():
        # lazily start enabled cameras when someone opens the stream
        cam = db.query("SELECT * FROM cameras WHERE id=?", (cid,), one=True)
        if not cam:
            abort(404)
        if cam["is_enabled"] and cam["camera_type"] != "browser":
            m.start(cid)
            w = m.worker(cid)
    if not w:
        # not started: serve a clearly-marked placeholder stream instead of an error
        return _placeholder_response()
    return _mjpeg_response(w)


def _placeholder_response():
    def generate():
        for _ in range(120):          # ~1 minute of placeholder, then close
            yield (b"--" + MJPEG_BOUNDARY.encode() + b"\r\n"
                   b"Content-Type: image/jpeg\r\n"
                   b"Content-Length: " + str(len(placeholder_jpeg())).encode() + b"\r\n\r\n"
                   + placeholder_jpeg() + b"\r\n")
            time_sleep(0.5)
    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=" + MJPEG_BOUNDARY)


@bp.route("/api/<int:cid>/latest-frame")
@login_required
def latest_frame(cid):
    """Single JPEG snapshot (used as grid poster / fallback)."""
    m = current_app.extensions["camera_manager"]
    w = m.worker(cid)
    jpeg = w.get_jpeg() if w else None
    if jpeg:
        return Response(jpeg, mimetype="image/jpeg")
    return Response(placeholder_jpeg(), mimetype="image/jpeg")


# ------------------------------------------------------- mobile frame API
@bp.route("/api/camera/frame", methods=["POST"])
def api_camera_frame():
    """Android browser camera frame upload. X-Device-Token header required."""
    token = request.headers.get("X-Device-Token") or request.form.get("token") or ""
    sess = _valid_session(token)
    if not sess:
        return jsonify({"ok": False, "error": "invalid device token"}), 401
    frame_file = request.files.get("frame")
    if not frame_file:
        return jsonify({"ok": False, "error": "no frame"}), 400
    jpeg = frame_file.read()
    if len(jpeg) > 1_500_000:
        return jsonify({"ok": False, "error": "frame too large"}), 413
    from camera.browser_camera import decode_jpeg_bytes
    if decode_jpeg_bytes(jpeg) is None:
        return jsonify({"ok": False, "error": "invalid frame"}), 400
    m = current_app.extensions["camera_manager"]
    ok = m.ingest_frame(sess["camera_id"], jpeg, sess.get("device_label") or "")
    if ok:
        from datetime import datetime, timezone
        db.execute("UPDATE device_sessions SET last_frame_at=?, frames_received=frames_received+1 "
                   "WHERE id=?",
                   (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), sess["id"]))
    return jsonify({"ok": bool(ok)})


@bp.route("/api/camera/command", methods=["GET"])
def api_camera_command():
    """Phone polls this: pause/resume instructions for its camera."""
    token = request.headers.get("X-Device-Token") or request.args.get("token") or ""
    sess = _valid_session(token)
    if not sess:
        return jsonify({"ok": False, "error": "invalid device token"}), 401
    m = current_app.extensions["camera_manager"]
    w = m.worker(sess["camera_id"])
    return jsonify({"ok": True, "paused": bool(w and w.paused()),
                    "camera_active": bool(w and w.is_alive())})


# ---------------------------------------------------------------- APIs
@bp.route("/api/status")
@login_required
def api_status():
    m = current_app.extensions["camera_manager"]
    from modules.camera_manager import _ai_status_safe
    return jsonify({"cameras": m.all_status(), "ai": _ai_status_safe()})
