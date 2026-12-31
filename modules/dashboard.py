"""Dashboard: real-database summary cards, chart data, recent activity."""
import os
import tempfile
import threading
import urllib.request
from urllib.parse import urlparse

from flask import Blueprint, current_app, jsonify, render_template, request

from database import db
from modules.auth import login_required, role_required
from modules.utils import log_activity

bp = Blueprint("dashboard", __name__)

_MODEL_CONFIG_KEYS = {"yolo": "YOLO_WEIGHTS", "dino": "DINO_WEIGHTS"}
_MODEL_DOWNLOADS = {
    "yolo": {
        "url": "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt",
        "min_bytes": 1_000_000,
        "max_bytes": 20 * 1024 * 1024,
    },
    "dino": {
        "url": "https://dl.fbaipublicfiles.com/dinov2/dinov2_vits14/dinov2_vits14_pretrain.pth",
        "min_bytes": 40 * 1024 * 1024,
        "max_bytes": 160 * 1024 * 1024,
    },
}
_MODEL_DOWNLOAD_HOSTS = {
    "github.com", "release-assets.githubusercontent.com",
    "dl.fbaipublicfiles.com",
}


@bp.route("/dashboard")
@login_required
def index():
    cards = {
        "total_missing": _one("SELECT COUNT(*) AS n FROM missing_persons"),
        "active_cases": _one("SELECT COUNT(*) AS n FROM missing_persons WHERE status IN "
                             "('approved','under_investigation','possible_match')"),
        "approved_cases": _one("SELECT COUNT(*) AS n FROM missing_persons WHERE status='approved'"),
        "total_cameras": _one("SELECT COUNT(*) AS n FROM cameras"),
        "online_cameras": 0,
        "offline_cameras": 0,
        "total_detections": _one("SELECT COUNT(*) AS n FROM detections"),
        "pending_verification": _one("SELECT COUNT(*) AS n FROM detections "
                                     "WHERE status IN ('new_candidate','under_review')"),
        "verified_matches": _one("SELECT COUNT(*) AS n FROM detections WHERE status='verified'"),
        "public_sightings": _one("SELECT COUNT(*) AS n FROM sightings"),
        "pending_sightings": _one("SELECT COUNT(*) AS n FROM sightings WHERE status='new'"),
    }
    mgr = None
    try:
        from flask import current_app
        mgr = current_app.extensions.get("camera_manager")
    except RuntimeError:
        pass
    if mgr:
        stats = mgr.all_status()
        online = [s for s in stats if s["status"] in ("online", "connecting", "waiting_frames")
                  and s["running"]]
        cards["online_cameras"] = len(online)
        cards["offline_cameras"] = len(stats) - len(online)

    daily = db.query(
        "SELECT substr(created_at,1,10) AS day, COUNT(*) AS n FROM detections "
        "WHERE created_at >= datetime('now','-14 days') GROUP BY day ORDER BY day")
    per_cam = db.query(
        "SELECT c.name, COUNT(d.id) AS n FROM cameras c LEFT JOIN detections d ON d.camera_id=c.id "
        "GROUP BY c.id ORDER BY n DESC LIMIT 8")
    status_dist = db.query(
        "SELECT status, COUNT(*) AS n FROM missing_persons GROUP BY status")
    monthly = db.query(
        "SELECT substr(created_at,1,7) AS month, COUNT(*) AS n FROM sightings "
        "GROUP BY month ORDER BY month DESC LIMIT 6")

    recent_cases = db.query(
        "SELECT id, case_code, full_name, status, created_at FROM missing_persons "
        "ORDER BY created_at DESC LIMIT 6")
    recent_sightings = db.query(
        "SELECT id, ticket_code, location, status, created_at FROM sightings "
        "ORDER BY created_at DESC LIMIT 6")
    recent_candidates = db.query(
        "SELECT d.id, d.similarity_score, d.status, d.created_at, mp.case_code, mp.full_name "
        "FROM detections d JOIN missing_persons mp ON mp.id=d.missing_person_id "
        "ORDER BY d.created_at DESC LIMIT 6")
    recent_events = db.query(
        "SELECT l.event_type, l.message, l.created_at, c.name AS camera_name "
        "FROM camera_status_logs l JOIN cameras c ON c.id=l.camera_id "
        "ORDER BY l.id DESC LIMIT 8")
    ai = {"yolo_state": "unknown", "dino_state": "unknown", "device": "cpu",
          "matching_ready": False, "reference_embeddings": 0}
    try:
        from ai import pipeline
        ai = pipeline.ai_status()
    except Exception:
        pass
    ai_assets = {}
    for model, config_key in _MODEL_CONFIG_KEYS.items():
        path = current_app.config.get(config_key, "")
        ai_assets[model] = {
            "filename": os.path.basename(path) if path else "model weights",
            "available": bool(path and os.path.isfile(path)),
        }
    return render_template("dashboard.html", cards=cards,
                           daily=daily, per_cam=per_cam, status_dist=status_dist,
                           monthly=list(reversed(monthly)),
                           recent_cases=recent_cases, recent_sightings=recent_sightings,
                           recent_candidates=recent_candidates, recent_events=recent_events,
                           ai_assets=ai_assets,
                           ai=ai)


@bp.route("/connection")
@login_required
def connection():
    from ai import pipeline

    is_render = bool(current_app.config.get("RENDER_EXTERNAL_URL"))
    return render_template(
        "connection.html",
        is_render=is_render,
        render_demo_url=current_app.config["RENDER_DEMO_URL"],
        ai=pipeline.ai_status(),
    )


@bp.route("/dashboard/api/models/<model>", methods=["POST"])
@role_required("super_admin")
def model_toggle(model):
    """Manually enable or disable one loaded AI model."""
    if model not in ("yolo", "dino"):
        return jsonify({"error": "unknown AI model"}), 404

    data = request.get_json(silent=True) or {}
    raw_enabled = data.get("enabled")
    if raw_enabled is None:
        raw_enabled = request.form.get("enabled")
    if raw_enabled is None:
        from ai.model_loader import REGISTRY
        raw_enabled = not REGISTRY.is_enabled(model)
    elif isinstance(raw_enabled, str):
        raw_enabled = raw_enabled.strip().lower() in ("1", "true", "on", "yes")
    else:
        raw_enabled = bool(raw_enabled)

    from ai.model_loader import REGISTRY
    from database import set_setting
    REGISTRY.set_enabled(model, raw_enabled)
    set_setting(f"ai_{model}_enabled", "1" if raw_enabled else "0")
    log_activity("ai_model_toggle", "ai_model", None,
                 f"{model} enabled={1 if raw_enabled else 0}")

    from ai import pipeline
    return jsonify(pipeline.ai_status())


@bp.route("/dashboard/api/models/<model>/reload", methods=["POST"])
@role_required("super_admin")
def model_reload(model):
    if model not in _MODEL_CONFIG_KEYS:
        return jsonify({"error": "unknown AI model"}), 404

    from ai.model_loader import REGISTRY
    status = REGISTRY.reload_model(model)
    log_activity("ai_model_reload", "ai_model", None,
                 f"{model} state={status[f'{model}_state']}")
    from ai import pipeline
    return jsonify(pipeline.ai_status())


@bp.route("/dashboard/api/models/<model>/download", methods=["GET", "POST"])
@role_required("super_admin")
def model_download(model):
    if model not in _MODEL_DOWNLOADS:
        return jsonify({"error": "unknown AI model"}), 404

    state = _model_download_state()
    if request.method == "GET":
        with state["lock"]:
            job = dict(state["jobs"].get(model, {"model": model, "status": "idle",
                                                  "progress": 0}))
        return jsonify(job)

    path = current_app.config.get(_MODEL_CONFIG_KEYS[model])
    if not path:
        return jsonify({"error": "model weights path is not configured"}), 500
    with state["lock"]:
        job = state["jobs"].get(model, {})
        if job.get("status") in ("downloading", "loading"):
            return jsonify(dict(job)), 202
        if os.path.isfile(path):
            return jsonify({"error": f"{os.path.basename(path)} already exists. Retry loading instead."}), 409
        state["jobs"][model] = {
            "model": model, "status": "downloading", "progress": 0,
            "filename": os.path.basename(path), "error": "",
        }

    app = current_app._get_current_object()
    worker = threading.Thread(
        target=_download_model_worker, args=(app, model, path, state),
        daemon=True, name=f"model-download-{model}")
    try:
        worker.start()
    except Exception as exc:
        current_app.logger.exception("Could not start %s model download", model)
        _update_download_job(state, model, status="failed", error=str(exc))
        return jsonify({"error": "could not start model download"}), 500
    log_activity("ai_model_download", "ai_model", None, f"{model} download started")
    return jsonify({"model": model, "status": "downloading", "progress": 0}), 202


def _model_download_state():
    return current_app.extensions.setdefault(
        "ai_model_downloads", {"lock": threading.Lock(), "jobs": {}})


def _update_download_job(state, model, **updates):
    with state["lock"]:
        state["jobs"].setdefault(model, {"model": model}).update(updates)


def _download_model_file(model, path, progress):
    source = _MODEL_DOWNLOADS[model]
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".findtrack-", suffix=".part", dir=directory)
    try:
        req = urllib.request.Request(
            source["url"], headers={"User-Agent": "FindTrackAI model downloader"})
        with urllib.request.urlopen(req, timeout=45) as response:
            final_url = urlparse(response.geturl())
            if final_url.scheme != "https" or final_url.hostname not in _MODEL_DOWNLOAD_HOSTS:
                raise ValueError("model download redirected to an untrusted host")
            raw_size = response.headers.get("Content-Length")
            total = int(raw_size) if raw_size else 0
            if total > source["max_bytes"]:
                raise ValueError("model download exceeds the allowed size")
            downloaded = 0
            with os.fdopen(fd, "wb") as output:
                fd = -1
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > source["max_bytes"]:
                        raise ValueError("model download exceeds the allowed size")
                    output.write(chunk)
                    if total:
                        progress(min(99, int(downloaded * 100 / total)))
        if downloaded < source["min_bytes"]:
            raise ValueError("downloaded file is incomplete or invalid")
        if os.path.isfile(path):
            raise FileExistsError("model weights appeared before download completed")
        os.replace(temp_path, path)
        return downloaded
    except Exception:
        if fd >= 0:
            os.close(fd)
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise


def _download_model_worker(app, model, path, state):
    with app.app_context():
        try:
            size = _download_model_file(
                model, path,
                lambda value: _update_download_job(state, model, progress=value))
            _update_download_job(state, model, status="loading", progress=100)
            from ai.model_loader import REGISTRY
            status = REGISTRY.reload_model(model)
            _update_download_job(
                state, model, status="complete", progress=100, bytes=size,
                model_state=status[f"{model}_state"],
                detail=status[f"{model}_detail"])
        except Exception as exc:
            current_app.logger.exception("%s model download failed", model)
            _update_download_job(state, model, status="failed", error=str(exc))


def _one(sql):
    row = db.query(sql, one=True)
    return row["n"] if row else 0
