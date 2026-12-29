"""AI detections browsing + re-embedding utility routes."""
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from database import db
from modules.auth import login_required, role_required

bp = Blueprint("ai_detection", __name__, url_prefix="/detections")


@bp.route("/")
@login_required
def index():
    status = request.args.get("status") or ""
    q = (request.args.get("q") or "").strip()
    sql = ("SELECT d.*, c.name AS camera_name, c.location AS camera_location, "
           "mp.case_code, mp.full_name "
           "FROM detections d JOIN cameras c ON c.id=d.camera_id "
           "JOIN missing_persons mp ON mp.id=d.missing_person_id WHERE 1=1")
    params = []
    if status:
        sql += " AND d.status=?"
        params.append(status)
    if q:
        sql += " AND (mp.full_name LIKE ? OR mp.case_code LIKE ? OR c.name LIKE ?)"
        params += [f"%{q}%"] * 3
    sql += " ORDER BY d.created_at DESC LIMIT 250"
    rows = db.query(sql, params)
    counts = {r["status"]: r["n"] for r in db.query(
        "SELECT status, COUNT(*) AS n FROM detections GROUP BY status")}
    return render_template("detections/index.html", rows=rows, q=q, status_sel=status,
                           counts=counts)


@bp.route("/api/status")
@login_required
def api_ai_status():
    from ai import pipeline
    return jsonify(pipeline.ai_status())


@bp.route("/api/latest-candidate")
@login_required
def api_latest_candidate():
    """Latest camera candidate for the global in-app notification."""
    row = db.query(
        "SELECT d.id AS detection_id, d.similarity_score, d.created_at, "
        "       c.name AS camera_name, mp.case_code, mp.full_name "
        "FROM detections d "
        "JOIN cameras c ON c.id=d.camera_id "
        "JOIN missing_persons mp ON mp.id=d.missing_person_id "
        "WHERE d.source='camera' "
        "ORDER BY d.id DESC LIMIT 1",
        one=True)
    if not row:
        return jsonify({"candidate": None})
    return jsonify({"candidate": row})


@bp.route("/reembed/<int:pid>", methods=["POST"])
@role_required("investigator")
def reembed(pid):
    """Recompute DINOv2 embeddings for one case (e.g. after model setup)."""
    from ai import pipeline
    n = pipeline.embed_missing_person(pid)
    flash(f"Recomputed {n} embedding(s) for case #{pid}. "
          + ("" if n or pipeline.ai_status()["dino_state"] == "loaded"
             else "DINOv2 is unavailable - see AI setup guide."), "info")
    return redirect(url_for("missing_persons.detail", pid=pid))
