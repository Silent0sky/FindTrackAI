"""Verification hub: AI candidate detections + human decisions.

IMPORTANT POLICY ENFORCED HERE:
AI similarity is NOT identity. Nothing is ever auto-confirmed. Every decision
is a human action recorded in verification_records.
"""
from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, url_for)

from database import db
from modules.auth import login_required, role_required, current_user
from modules.utils import log_activity, utcnow_iso

bp = Blueprint("verification", __name__, url_prefix="/verification")

DET_LABELS = {"new_candidate": "New Candidate", "under_review": "Under Review",
              "verified": "Verified", "rejected": "Rejected", "escalated": "Escalated"}


@bp.route("/")
@login_required
def queue():
    status = request.args.get("status") or "new_candidate"
    sql = ("SELECT d.*, c.name AS camera_name, c.location AS camera_location, "
           "mp.case_code, mp.full_name, u.full_name AS reviewer_name "
           "FROM detections d "
           "JOIN cameras c ON c.id=d.camera_id "
           "JOIN missing_persons mp ON mp.id=d.missing_person_id "
           "LEFT JOIN users u ON u.id=(SELECT decided_by FROM verification_records v "
           "  WHERE v.target_type='detection' AND v.target_id=d.id ORDER BY v.id DESC LIMIT 1) "
           "WHERE 1=1")
    params = []
    if status != "all":
        sql += " AND d.status=?"
        params.append(status)
    sql += " ORDER BY d.created_at DESC LIMIT 200"
    rows = db.query(sql, params)
    counts = {r["status"]: r["n"] for r in db.query(
        "SELECT status, COUNT(*) AS n FROM detections GROUP BY status")}
    return render_template("verification/queue.html", rows=rows, counts=counts,
                           status_sel=status, det_labels=DET_LABELS)


@bp.route("/api/list")
@login_required
def api_list():
    rows = db.query(
        "SELECT d.id, d.status, d.similarity_score, d.detection_confidence, d.created_at, "
        " c.name AS camera_name, mp.full_name, mp.case_code "
        "FROM detections d JOIN cameras c ON c.id=d.camera_id "
        "JOIN missing_persons mp ON mp.id=d.missing_person_id "
        "ORDER BY d.created_at DESC LIMIT 100")
    return jsonify({"items": rows})


def _decide(detection_id, decision, remarks, user):
    row = db.query("SELECT * FROM detections WHERE id=?", (detection_id,), one=True)
    if not row:
        return None
    if decision not in ("under_review", "verified", "rejected", "escalated"):
        return None
    db.execute("UPDATE detections SET status=?, updated_at=? WHERE id=?",
               (decision, utcnow_iso(), detection_id))
    db.execute("INSERT INTO verification_records (target_type, target_id, decided_by, "
               "decision, previous_status, remarks) VALUES ('detection',?,?,?,? ,?)",
               (detection_id, user["id"], decision, row["status"], remarks))
    # cascade: verified candidate puts case into possible_match; rejected may
    # revert nothing automatically (investigator decides case status manually)
    if decision == "verified":
        db.execute("UPDATE missing_persons SET status='possible_match', updated_at=? "
                   "WHERE id=? AND status IN ('approved','under_investigation')",
                   (utcnow_iso(), row["missing_person_id"]))
        from modules.telegram_bot import notify_status_change
        notify_status_change(row["missing_person_id"], "candidate_verified")
    log_activity(f"detection_{decision}", "detection", detection_id, remarks)
    return decision


@bp.route("/<int:det_id>/decide", methods=["POST"])
@role_required("investigator")
def decide(det_id):
    decision = request.form.get("decision") or ""
    remarks = (request.form.get("remarks") or "").strip()
    res = _decide(det_id, decision, remarks, current_user())
    if res is None:
        abort(400)
    flash(f"Candidate #{det_id} → {DET_LABELS.get(res, res)}. "
          "Remember: AI similarity is not identity - field verification required.", "success")
    return redirect(request.form.get("next") or url_for("verification.queue"))


@bp.route("/<int:det_id>/decide-api", methods=["POST"])
@role_required("investigator")
def decide_api(det_id):
    data = request.get_json(silent=True) or {}
    res = _decide(det_id, data.get("decision") or "", data.get("remarks") or "",
                  current_user())
    if res is None:
        return jsonify({"error": "invalid decision"}), 400
    return jsonify({"ok": True, "status": res})


@bp.route("/history")
@login_required
def history():
    rows = db.query(
        "SELECT v.*, us.full_name AS by_name FROM verification_records v "
        "LEFT JOIN users us ON us.id=v.decided_by ORDER BY v.created_at DESC LIMIT 300")
    return render_template("verification/history.html", rows=rows)
