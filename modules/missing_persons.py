"""Missing-person management: registration, images, approval workflow, search."""
import json

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, url_for)

from database import db
from modules.auth import login_required, role_required, current_user
from modules.utils import (delete_upload, gen_code, log_activity, save_pil_image,
                           save_uploaded_image, utcnow_iso)

bp = Blueprint("missing_persons", __name__, url_prefix="/missing-persons")

STATUSES = ["pending_approval", "approved", "under_investigation",
            "possible_match", "found", "closed", "archived"]
STATUS_LABELS = {
    "pending_approval": "Pending Approval", "approved": "Approved",
    "under_investigation": "Under Investigation", "possible_match": "Possible Match",
    "found": "Found", "closed": "Closed", "archived": "Archived",
}


def can_edit(user, row):
    return user["role"] == "super_admin" or (
        user["role"] == "investigator" and
        (row["assigned_officer"] == user["id"] or row["registered_by"] == user["id"]))


def can_view_full(user, row):
    return user and user["role"] in ("super_admin", "investigator")


def _publicly_approved(status, is_public, consent_public_directory):
    return status == "approved" and bool(is_public) and bool(consent_public_directory)


def _publish_public_channel_notice(pid):
    from modules.telegram_bot import notify_channel_publish
    result = notify_channel_publish(pid)
    outcomes = result.split("; ")
    if outcomes and all(outcome == "sent" for outcome in outcomes):
        flash("Public Telegram channel notified.", "success")
    elif any(outcome.startswith("failed:") for outcome in outcomes):
        flash("Case approved, but Telegram notification failed. Check Telegram Alerts logs.",
              "warning")
    else:
        flash(f"Telegram public-channel notice not sent: {result}.", "info")


# ------------------------------------------------------------------ list
@bp.route("/")
@login_required
def index():
    u = current_user()
    q = (request.args.get("q") or "").strip()
    status = request.args.get("status") or ""
    sql = ("SELECT mp.*, "
           "(SELECT COUNT(*) FROM missing_person_images i WHERE i.missing_person_id=mp.id) AS image_count, "
           "(SELECT file_path FROM missing_person_images i WHERE i.missing_person_id=mp.id "
           " AND i.is_primary=1 ORDER BY i.is_primary DESC, i.id LIMIT 1) AS primary_image "
           "FROM missing_persons mp WHERE 1=1")
    params = []
    if u["role"] == "family":
        sql += " AND mp.registered_by=?"
        params.append(u["id"])
    elif u["role"] == "investigator":
        sql += " AND (mp.assigned_officer=? OR mp.registered_by=? OR mp.status!='pending_approval')"
        params += [u["id"], u["id"]]
    if q:
        sql += " AND (mp.full_name LIKE ? OR mp.case_code LIKE ? OR mp.last_seen_location LIKE ?)"
        params += [f"%{q}%"] * 3
    if status == "active":
        sql += " AND mp.status IN ('approved','under_investigation','possible_match')"
    elif status:
        sql += " AND mp.status=?"
        params.append(status)
    sql += " ORDER BY mp.created_at DESC"
    rows = db.query(sql, params)
    return render_template("missing_persons/index.html", rows=rows, statuses=STATUSES,
                           status_labels=STATUS_LABELS, q=q, status_sel=status)


# ------------------------------------------------------------------ create
@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    u = current_user()
    if u["role"] not in ("super_admin", "investigator", "family"):
        abort(403)
    if request.method == "POST":
        form = request.form
        full_name = (form.get("full_name") or "").strip()
        last_seen_date = (form.get("last_seen_date") or "").strip()
        last_seen_location = (form.get("last_seen_location") or "").strip()
        if not full_name or not last_seen_date or not last_seen_location:
            flash("Name, last-seen date and last-seen location are required.", "warning")
            return render_template("missing_persons/form.html", row=None, statuses=STATUSES,
                                   status_labels=STATUS_LABELS)
        age = form.get("age") or None
        try:
            age = int(age) if age not in (None, "") else None
        except ValueError:
            age = None
        is_family = u["role"] == "family"
        status = "pending_approval"
        # admins/officers may set status directly; family always pending
        if u["role"] in ("super_admin", "investigator") and form.get("status") in STATUSES:
            status = form.get("status")
        consent_public = bool(form.get("consent_public"))
        is_public = 1 if (consent_public or
                          (u["role"] in ("super_admin", "investigator") and status == "approved")) else 0
        case_code = gen_code("MP")
        pid = db.execute(
            "INSERT INTO missing_persons (case_code, registered_by, full_name, age, gender, "
            " height_cm, last_seen_date, last_seen_location, clothing_description, "
            " identifying_description, additional_notes, family_contact_name, "
            " family_contact_phone, family_contact_email, family_telegram_chat_id, consent_public_directory, "
            " consent_family_notifications, status, is_public, assigned_officer) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (case_code, u["id"], full_name, age, form.get("gender") or "unknown",
             form.get("height_cm") or None, last_seen_date, last_seen_location,
             form.get("clothing_description") or "", form.get("identifying_description") or "",
             form.get("additional_notes") or "", form.get("family_contact_name") or "",
             form.get("family_contact_phone") or "", form.get("family_contact_email") or "",
             (form.get("family_telegram_chat_id") or "").strip(),
             1 if consent_public else 0,
             1 if form.get("consent_notifications") else 0,
             status, is_public,
             u["id"] if u["role"] == "investigator" else None))
        saved = _save_images(pid, u)
        _embed_after_save(pid, saved)
        log_activity("missing_person_create", "missing_person", pid, case_code)
        if u["role"] == "family":
            from modules.telegram_bot import notify_new_family_case
            notify_new_family_case(pid)
        if _publicly_approved(status, is_public, consent_public):
            _publish_public_channel_notice(pid)
        flash(f"Case {case_code} registered ({len(saved)} image(s)).", "success")
        return redirect(url_for("missing_persons.detail", pid=pid))
    return render_template("missing_persons/form.html", row=None, statuses=STATUSES,
                           status_labels=STATUS_LABELS)


def _save_images(pid, u, make_primary=True):
    saved = []
    files = request.files.getlist("images")
    for f in files:
        if not f or not f.filename:
            continue
        try:
            rel, pil = save_uploaded_image(f, current_app.config["UPLOAD_MISSING"])
            approved = 1 if current_user()["role"] in ("super_admin", "investigator") else 0
            img_id = db.execute(
                "INSERT INTO missing_person_images (missing_person_id, file_path, is_primary, "
                " is_approved, uploaded_by) VALUES (?,?,?,?,?)",
                (pid, rel, 1 if (make_primary and not saved) else 0, approved, u["id"]))
            saved.append((img_id, pil))
        except ValueError as exc:
            from flask import flash
            flash(f"Image rejected: {exc}", "danger")
    if saved:
        db.execute("UPDATE missing_person_images SET is_primary=0 WHERE missing_person_id=?",
                   (pid,))
        db.execute("UPDATE missing_person_images SET is_primary=1 WHERE id=?",
                   (saved[0][0],))
    return saved


def _embed_after_save(pid, saved):
    """Compute DINOv2 embeddings for new reference images (best effort)."""
    try:
        from ai import pipeline
        for img_id, pil in saved:
            pipeline.embed_reference_image(img_id, pil)
    except Exception:
        current_app.logger.warning("embedding failed", exc_info=True)


# ------------------------------------------------------------------ detail
@bp.route("/<int:pid>")
@login_required
def detail(pid):
    u = current_user()
    row = db.query("SELECT mp.*, reg.full_name AS registered_by_name, "
                   "off.full_name AS officer_name "
                   "FROM missing_persons mp "
                   "LEFT JOIN users reg ON reg.id = mp.registered_by "
                   "LEFT JOIN users off ON off.id = mp.assigned_officer "
                   "WHERE mp.id=?", (pid,), one=True)
    if not row:
        abort(404)
    if u["role"] == "family" and row["registered_by"] != u["id"]:
        abort(403)
    images = db.query("SELECT * FROM missing_person_images WHERE missing_person_id=? "
                      "ORDER BY is_primary DESC, id", (pid,))
    detections = db.query(
        "SELECT d.*, c.name AS camera_name, c.location AS camera_location "
        "FROM detections d LEFT JOIN cameras c ON c.id=d.camera_id "
        "WHERE d.missing_person_id=? ORDER BY d.created_at DESC LIMIT 30", (pid,))
    sightings = db.query("SELECT * FROM sightings WHERE missing_person_id=? "
                         "ORDER BY created_at DESC LIMIT 20", (pid,))
    verifs = db.query("SELECT v.*, us.full_name AS by_name FROM verification_records v "
                      "LEFT JOIN users us ON us.id=v.decided_by "
                      "WHERE v.target_type='missing_person' AND v.target_id=? "
                      "ORDER BY v.created_at DESC LIMIT 20", (pid,))
    ai = {"dino_state": "not_loaded"}
    try:
        from ai import pipeline
        ai = pipeline.ai_status()
    except Exception:
        pass
    return render_template("missing_persons/detail.html", row=row, images=images,
                           detections=detections, sightings=sightings, verifs=verifs,
                           status_labels=STATUS_LABELS, can_edit=can_edit(u, row),
                           ai=ai)


# ------------------------------------------------------------------ edit
@bp.route("/<int:pid>/edit", methods=["GET", "POST"])
@login_required
def edit(pid):
    u = current_user()
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row:
        abort(404)
    if not can_edit(u, row):
        abort(403)
    if request.method == "POST":
        form = request.form
        status = row["status"]
        if u["role"] in ("super_admin", "investigator") and form.get("status") in STATUSES:
            status = form.get("status")
        was_publicly_approved = _publicly_approved(
            row["status"], row["is_public"], row["consent_public_directory"])
        consent_public = bool(form.get("consent_public"))
        is_public = 1 if consent_public else row["is_public"]
        db.execute(
            "UPDATE missing_persons SET full_name=?, age=?, gender=?, height_cm=?, "
            " last_seen_date=?, last_seen_location=?, clothing_description=?, "
            " identifying_description=?, additional_notes=?, family_contact_name=?, "
            " family_contact_phone=?, family_contact_email=?, family_telegram_chat_id=?, consent_public_directory=?, "
            " consent_family_notifications=?, status=?, is_public=?, assigned_officer=?, "
            " updated_at=? WHERE id=?",
            ((form.get("full_name") or row["full_name"]).strip(),
             int(form["age"]) if (form.get("age") or "").strip().isdigit() else row["age"],
             form.get("gender") or row["gender"],
             form.get("height_cm") or row["height_cm"],
             (form.get("last_seen_date") or row["last_seen_date"]),
             (form.get("last_seen_location") or row["last_seen_location"]).strip(),
             form.get("clothing_description", row["clothing_description"]),
             form.get("identifying_description", row["identifying_description"]),
             form.get("additional_notes", row["additional_notes"]),
             form.get("family_contact_name", row["family_contact_name"]),
             form.get("family_contact_phone", row["family_contact_phone"]),
             form.get("family_contact_email", row["family_contact_email"]),
             (form.get("family_telegram_chat_id") or row["family_telegram_chat_id"]).strip(),
             1 if consent_public else 0,
             1 if form.get("consent_notifications") else 0,
             status,
             is_public,
             form.get("assigned_officer") or row["assigned_officer"],
             utcnow_iso(), pid))
        saved = _save_images(pid, u, make_primary=False)
        _embed_after_save(pid, saved)
        if status != row["status"]:
            _record_status_change(pid, row["status"], status, u, "case status updated")
            if status in ("found", "closed"):
                from modules.telegram_bot import notify_status_change
                notify_status_change(pid, status)
        if (not was_publicly_approved and
                _publicly_approved(status, is_public, consent_public)):
            _publish_public_channel_notice(pid)
        log_activity("missing_person_edit", "missing_person", pid)
        flash("Case updated.", "success")
        return redirect(url_for("missing_persons.detail", pid=pid))
    officers = db.query("SELECT id, full_name, username FROM users WHERE role IN "
                        "('super_admin','investigator') AND is_active=1")
    return render_template("missing_persons/form.html", row=row, statuses=STATUSES,
                           status_labels=STATUS_LABELS, officers=officers)


def _record_status_change(pid, prev, new, user, remarks=""):
    db.execute("INSERT INTO verification_records (target_type, target_id, decided_by, "
               "decision, previous_status, remarks) VALUES ('missing_person',?,?,?,?,?)",
               (pid, user["id"], new, prev or "", remarks))


# ------------------------------------------------------- image management
@bp.route("/<int:pid>/images/<int:img_id>/primary", methods=["POST"])
@login_required
def set_primary(pid, img_id):
    u = current_user()
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row or not can_edit(u, row):
        abort(403)
    db.execute("UPDATE missing_person_images SET is_primary=0 WHERE missing_person_id=?", (pid,))
    db.execute("UPDATE missing_person_images SET is_primary=1 WHERE id=? AND missing_person_id=?",
               (img_id, pid))
    log_activity("mp_image_primary", "missing_person_image", img_id)
    return redirect(url_for("missing_persons.detail", pid=pid))


@bp.route("/<int:pid>/images/<int:img_id>/delete", methods=["POST"])
@login_required
def delete_image(pid, img_id):
    u = current_user()
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row or not can_edit(u, row):
        abort(403)
    img = db.query("SELECT * FROM missing_person_images WHERE id=? AND missing_person_id=?",
                   (img_id, pid), one=True)
    if img:
        delete_upload(img["file_path"])
        db.execute("DELETE FROM ai_embeddings WHERE image_id=?", (img_id,))
        db.execute("DELETE FROM missing_person_images WHERE id=?", (img_id,))
        log_activity("mp_image_delete", "missing_person_image", img_id)
        flash("Image removed.", "success")
    return redirect(url_for("missing_persons.detail", pid=pid))


@bp.route("/<int:pid>/approve", methods=["POST"])
@role_required("investigator")
def approve(pid):
    """Approval workflow: pending_approval -> approved (makes case public-eligible)."""
    u = current_user()
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row:
        abort(404)
    was_publicly_approved = _publicly_approved(
        row["status"], row["is_public"], row["consent_public_directory"])
    action = request.form.get("action") or "approve"
    new = {"approve": "approved", "investigate": "under_investigation",
           "reject_public": row["status"]}.get(action, "approved")
    if action == "approve":
        new = "approved"
    is_public = 1 if action == "approve" and row["consent_public_directory"] else row["is_public"]
    db.execute("UPDATE missing_persons SET status=?, is_public=?, assigned_officer=?, "
               "updated_at=? WHERE id=?",
               (new, is_public, row["assigned_officer"] or u["id"], utcnow_iso(), pid))
    db.execute("UPDATE missing_person_images SET is_approved=1 WHERE missing_person_id=?",
               (pid,))
    _record_status_change(pid, row["status"], new, u, f"approval action: {action}")
    if action == "approve":
        from ai import pipeline
        n = pipeline.embed_missing_person(pid)
        from modules.telegram_bot import notify_status_change
        notify_status_change(pid, "approved")
        if (not was_publicly_approved and
                _publicly_approved(new, is_public, row["consent_public_directory"])):
            _publish_public_channel_notice(pid)
        flash(f"Case approved and published to authorized views ({n} image embedding(s) computed).",
              "success")
    else:
        flash("Case marked under investigation.", "success")
    log_activity("mp_approval", "missing_person", pid, f"{row['status']} -> {new}")
    return redirect(url_for("missing_persons.detail", pid=pid))


@bp.route("/<int:pid>/delete", methods=["POST"])
@role_required("super_admin")
def delete_person(pid):
    row = db.query("SELECT id, case_code, full_name FROM missing_persons WHERE id=?", (pid,), one=True)
    if not row:
        abort(404)

    images = db.query("SELECT file_path FROM missing_person_images WHERE missing_person_id=?", (pid,))
    detections = db.query("SELECT crop_path, frame_path FROM detections WHERE missing_person_id=?", (pid,))
    for image in images:
        delete_upload(image["file_path"])
    for detection in detections:
        if detection["crop_path"]:
            delete_upload(detection["crop_path"])
        if detection["frame_path"]:
            delete_upload(detection["frame_path"])

    db.execute("DELETE FROM ai_embeddings WHERE image_id IN "
               "(SELECT id FROM missing_person_images WHERE missing_person_id=?)", (pid,))
    db.execute("DELETE FROM missing_person_images WHERE missing_person_id=?", (pid,))
    db.execute("DELETE FROM verification_records WHERE target_type='missing_person' AND target_id=?", (pid,))
    db.execute("DELETE FROM detections WHERE missing_person_id=?", (pid,))
    db.execute("UPDATE sightings SET missing_person_id=NULL WHERE missing_person_id=?", (pid,))
    db.execute("DELETE FROM missing_persons WHERE id=?", (pid,))

    from ai import pipeline
    pipeline.invalidate_reference_cache()
    log_activity("missing_person_delete", "missing_person", pid,
                 f"{row['case_code']} - {row['full_name']}")
    flash(f"Deleted {row['case_code']} - {row['full_name']}.", "success")
    return redirect(url_for("missing_persons.index"))


# ------------------------------------------------------------------ API
@bp.route("/api/list")
@login_required
def api_list():
    rows = db.query(
        "SELECT id, case_code, full_name, age, gender, status, last_seen_date, "
        "last_seen_location FROM missing_persons "
        "WHERE status IN ('approved','under_investigation','possible_match') "
        "ORDER BY full_name")
    return jsonify({"items": rows})
