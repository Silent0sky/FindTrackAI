"""Investigator-side sighting management: review queue, evidence comparison,
verify/reject with audit trail and notifications."""
from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, url_for)

from database import db
from modules.auth import login_required, role_required, current_user
from modules.utils import log_activity, utcnow_iso

bp = Blueprint("sightings", __name__, url_prefix="/sightings")

STATUS_LABELS = {"new": "New", "under_review": "Under Review",
                 "verified": "Verified", "rejected": "Rejected"}


@bp.route("/")
@login_required
def index():
    status = request.args.get("status") or ""
    sql = ("SELECT s.*, mp.case_code, mp.full_name, u.full_name AS reviewer_name "
           "FROM sightings s LEFT JOIN missing_persons mp ON mp.id=s.missing_person_id "
           "LEFT JOIN users u ON u.id=s.reviewed_by WHERE 1=1")
    params = []
    u = current_user()
    if u["role"] == "family":
        sql += " AND s.missing_person_id IN (SELECT id FROM missing_persons WHERE registered_by=?)"
        params.append(u["id"])
    if status:
        sql += " AND s.status=?"
        params.append(status)
    sql += " ORDER BY s.created_at DESC LIMIT 300"
    rows = db.query(sql, params)
    counts = {r["status"]: r["n"] for r in db.query(
        "SELECT status, COUNT(*) AS n FROM sightings GROUP BY status")}
    return render_template("sightings/index.html", rows=rows, status_sel=status,
                           status_labels=STATUS_LABELS, counts=counts)


@bp.route("/<int:sid>")
@login_required
def detail(sid):
    u = current_user()
    row = db.query("SELECT s.*, mp.case_code, mp.full_name, rev.full_name AS reviewer_name "
                   "FROM sightings s LEFT JOIN missing_persons mp ON mp.id=s.missing_person_id "
                   "LEFT JOIN users rev ON rev.id=s.reviewed_by WHERE s.id=?",
                   (sid,), one=True)
    if not row:
        abort(404)
    if u["role"] == "family":
        ok = db.query("SELECT 1 FROM missing_persons WHERE id=? AND registered_by=?",
                      (row["missing_person_id"], u["id"]), one=True)
        if not ok:
            abort(403)
    sim = []
    if row["image_path"]:
        try:
            from ai import pipeline
            from PIL import Image
            from modules.utils import abs_upload_path
            pil = Image.open(abs_upload_path(row["image_path"]))
            sim = pipeline.match_uploaded_image(pil, top_k=5)
            for s in sim:
                s["person"] = db.query(
                    "SELECT case_code, full_name FROM missing_persons WHERE id=?",
                    (s["missing_person_id"],), one=True)
        except Exception:
            current_app.logger.warning("sighting triage match failed", exc_info=True)
    history = db.query("SELECT v.*, us.full_name AS by_name FROM verification_records v "
                       "LEFT JOIN users us ON us.id=v.decided_by "
                       "WHERE v.target_type='sighting' AND v.target_id=? "
                       "ORDER BY v.created_at DESC", (sid,))
    cases = db.query("SELECT id, case_code, full_name FROM missing_persons ORDER BY case_code")
    return render_template("sightings/detail.html", row=row, sim=sim, history=history,
                           cases=cases, status_labels=STATUS_LABELS,
                           can_review=u["role"] in ("super_admin", "investigator"))


@bp.route("/<int:sid>/review", methods=["POST"])
@role_required("investigator")
def review(sid):
    """Human verification decision on a sighting. Always audited."""
    u = current_user()
    row = db.query("SELECT * FROM sightings WHERE id=?", (sid,), one=True)
    if not row:
        abort(404)
    action = request.form.get("action") or ""
    remarks = (request.form.get("remarks") or "").strip()
    link_mp = request.form.get("missing_person_id") or None
    if link_mp:
        link_mp = int(link_mp)
    new_status = {"start": "under_review", "verify": "verified",
                  "reject": "rejected"}.get(action)
    if not new_status:
        flash("Unknown action.", "warning")
        return redirect(url_for("sightings.detail", sid=sid))
    db.execute("UPDATE sightings SET status=?, reviewed_by=?, review_remarks=?, "
               "missing_person_id=COALESCE(?, missing_person_id), updated_at=? WHERE id=?",
               (new_status, u["id"], remarks, link_mp, utcnow_iso(), sid))
    db.execute("INSERT INTO verification_records (target_type, target_id, decided_by, "
               "decision, previous_status, remarks) VALUES ('sighting',?,?,?,?,?)",
               (sid, u["id"], new_status, row["status"], remarks))
    if action == "verify" and link_mp:
        db.execute("UPDATE missing_persons SET status='under_investigation', "
                   "updated_at=? WHERE id=? AND status='approved'", (utcnow_iso(), link_mp))
    if action == "verify" and link_mp:
        from modules.telegram_bot import notify_status_change
        notify_status_change(link_mp, "sighting_verified")
    log_activity("sighting_review", "sighting", sid, f"{row['status']} -> {new_status}")
    flash(f"Sighting {row['ticket_code']} → {STATUS_LABELS[new_status]}.", "success")
    return redirect(url_for("sightings.detail", sid=sid))
