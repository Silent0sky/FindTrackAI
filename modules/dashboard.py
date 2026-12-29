"""Dashboard: real-database summary cards, chart data, recent activity."""
from flask import Blueprint, jsonify, render_template, request

from database import db
from modules.auth import login_required, role_required
from modules.utils import log_activity

bp = Blueprint("dashboard", __name__)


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
    return render_template("dashboard.html", cards=cards,
                           daily=daily, per_cam=per_cam, status_dist=status_dist,
                           monthly=list(reversed(monthly)),
                           recent_cases=recent_cases, recent_sightings=recent_sightings,
                           recent_candidates=recent_candidates, recent_events=recent_events,
                           ai=ai)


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


def _one(sql):
    row = db.query(sql, one=True)
    return row["n"] if row else 0
