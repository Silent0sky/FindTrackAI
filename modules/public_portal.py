"""Public portal: directory of approved cases, sighting submission, info pages.

Only approved records with family consent appear publicly; family contact
details are never exposed.
"""
import secrets

from flask import (Blueprint, abort, current_app, flash, redirect,
                   render_template, request, url_for)

from database import db
from modules.utils import gen_code, log_activity, save_uploaded_image, utcnow_iso

bp = Blueprint("public_portal", __name__)

# very simple in-memory flood guard for anonymous submissions: ip -> [ts]
_recent = {}
_guard_lock = __import__("threading").Lock()


def _flood_limited(ip, per_hour=8):
    import time
    now = time.time()
    with _guard_lock:
        stamps = [t for t in _recent.get(ip, []) if now - t < 3600]
        _recent[ip] = stamps
        return len(stamps) >= per_hour


def _mark(ip):
    import time
    with _guard_lock:
        _recent.setdefault(ip, []).append(time.time())


def public_cases(q="", location=""):
    sql = ("SELECT mp.id, mp.case_code, mp.full_name, mp.age, mp.gender, "
           "mp.last_seen_date, mp.last_seen_location, mp.clothing_description, mp.status, "
           "i.file_path AS primary_image "
           "FROM missing_persons mp "
           "LEFT JOIN missing_person_images i ON i.missing_person_id=mp.id AND i.is_primary=1 "
           "WHERE mp.status IN ('approved','under_investigation','possible_match') "
           "AND mp.is_public=1")
    params = []
    if q:
        sql += " AND mp.full_name LIKE ?"
        params.append(f"%{q}%")
    if location:
        sql += " AND mp.last_seen_location LIKE ?"
        params.append(f"%{location}%")
    sql += " ORDER BY mp.last_seen_date DESC"
    return db.query(sql, params)


# ------------------------------------------------------------------ pages
@bp.route("/")
def home():
    cases = public_cases()[:6]
    return render_template("public/home.html", cases=cases)


@bp.route("/missing")
def directory():
    q = (request.args.get("q") or "").strip()
    location = (request.args.get("location") or "").strip()
    return render_template("public/directory.html", rows=public_cases(q, location),
                           q=q, location=location)


@bp.route("/missing/<case_code>")
def case_detail(case_code):
    row = db.query(
        "SELECT * FROM missing_persons WHERE case_code=? AND is_public=1 AND status IN "
        "('approved','under_investigation','possible_match')", (case_code,), one=True)
    if not row:
        abort(404)
    images = db.query("SELECT file_path FROM missing_person_images WHERE missing_person_id=? "
                      "AND is_approved=1 ORDER BY is_primary DESC, id", (row["id"],))
    return render_template("public/case_detail.html", row=row, images=images)


# ---------------------------------------------------------- sight submission
def _captcha_pair():
    import random
    a, b = random.randint(2, 9), random.randint(2, 9)
    cap_a, cap_b = str(a), str(b)
    cap_sum = str(a + b)
    cap_token = secrets.token_hex(8)
    from flask import session
    session[f"cap_{cap_token}"] = cap_sum
    return cap_token, cap_a, cap_b


@bp.route("/sighting", methods=["GET", "POST"])
def submit_sighting():
    if request.method == "POST":
        ip = request.remote_addr or "?"
        from flask import session
        token = request.form.get("cap_token") or ""
        answer = (request.form.get("cap_answer") or "").strip()
        expected = session.pop(f"cap_{token}", None)
        if expected is None or answer != expected:
            flash("Spam check failed. Please answer the question correctly.", "danger")
            return redirect(url_for("public_portal.submit_sighting"))
        if _flood_limited(ip):
            flash("Too many submissions from this network. Try again later.", "danger")
            return redirect(url_for("public_portal.submit_sighting"))
        location = (request.form.get("location") or "").strip()
        seen_at = (request.form.get("seen_at") or "").strip()
        if not location or not seen_at:
            flash("Location and approximate date/time are required.", "warning")
            return redirect(url_for("public_portal.submit_sighting"))
        mp_id = request.form.get("missing_person_id") or None
        if mp_id:
            ok = db.query("SELECT 1 FROM missing_persons WHERE id=? AND is_public=1",
                          (mp_id,), one=True)
            mp_id = int(mp_id) if ok else None
        image_rel = ""
        image = request.files.get("image")
        if image and image.filename:
            try:
                image_rel, _pil = save_uploaded_image(
                    image, current_app.config["UPLOAD_SIGHTINGS"])
            except ValueError as exc:
                flash(f"Image rejected: {exc}", "danger")
                return redirect(url_for("public_portal.submit_sighting"))
        ticket = gen_code("SG")
        sid = db.execute(
            "INSERT INTO sightings (ticket_code, missing_person_id, reporter_name, "
            " reporter_phone, reporter_email, location, seen_at, description, image_path, "
            " source, ip_address, status) VALUES (?,?,?,?,?,?,?,?,?,'public',?,'new')",
            (ticket, mp_id, (request.form.get("reporter_name") or "").strip()[:120],
             (request.form.get("reporter_phone") or "").strip()[:60],
             (request.form.get("reporter_email") or "").strip()[:120],
             location, seen_at,
             (request.form.get("description") or "").strip()[:2000],
             image_rel, ip))
        _mark(ip)
        log_activity("public_sighting", "sighting", sid, ticket)
        from modules.telegram_bot import notify_new_sighting
        notify_new_sighting(sid)
        return render_template("public/sighting_thanks.html", ticket=ticket)
    # GET: captcha + optional public case list for linking
    cap_token, a, b = _captcha_pair()
    cases = db.query("SELECT id, case_code, full_name FROM missing_persons "
                     "WHERE is_public=1 AND status IN ('approved','under_investigation','possible_match') "
                     "ORDER BY full_name")
    return render_template("public/submit_sighting.html", cap_token=cap_token,
                           cap_a=a, cap_b=b, cases=cases)


# ------------------------------------------------------------------ static
@bp.route("/about")
def about():
    return render_template("public/about.html")


@bp.route("/contact")
def contact():
    return render_template("public/contact.html")


@bp.route("/privacy")
def privacy():
    return render_template("public/privacy.html")


# ------------------------------------------------- restricted media access
@bp.route("/media/<path:rel>")
def media(rel):
    """Serve uploads. Detection crops and case images require authorization;
    public directory images are served to everyone."""
    from flask import send_from_directory, session
    u = None
    from modules.auth import current_user
    u = current_user()
    rel = rel.replace("\\", "/")
    if rel.startswith("detections/"):
        if not u:
            abort(403)
    elif rel.startswith(("missing_persons/", "sightings/")):
        if not u:
            # allow public access only to primary/approved images of public cases
            if rel.startswith("missing_persons/"):
                ok = db.query(
                    "SELECT 1 FROM missing_person_images i JOIN missing_persons mp "
                    "ON mp.id=i.missing_person_id WHERE i.file_path=? AND mp.is_public=1 "
                    "AND mp.status IN ('approved','under_investigation','possible_match')",
                    (rel,), one=True)
                if not ok:
                    abort(403)
            else:
                ok = db.query("SELECT 1 FROM sightings WHERE image_path=?", (rel,), one=True)
                # sighting images are review evidence: staff only
                abort(403)
    else:
        abort(404)
    from werkzeug.utils import safe_join
    root = current_app.config["UPLOAD_ROOT"]
    full = safe_join(root, rel)
    if not full:
        abort(404)
    import os
    if not os.path.isfile(full):
        abort(404)
    return send_from_directory(root, rel)
