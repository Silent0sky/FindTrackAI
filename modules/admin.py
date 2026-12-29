"""Admin module: user management, system settings, activity logs, dashboard data."""
from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, url_for)

from database import db, get_setting, set_setting
from modules.auth import login_required, role_required, current_user
from modules.utils import log_activity, pass_gen, utcnow_iso

bp = Blueprint("admin", __name__, url_prefix="/admin")

ROLE_LEVEL = {"super_admin": 4, "investigator": 3, "family": 2, "public": 1}


@bp.route("/users")
@role_required("investigator")
def users():
    rows = db.query(
        "SELECT u.*, "
        "(SELECT COUNT(*) FROM missing_persons mp WHERE mp.registered_by=u.id) AS cases "
        "FROM users u ORDER BY u.id")
    if current_user()["role"] != "super_admin":
        rows = [r for r in rows if r["role"] in ("family", "public")]
    return render_template("admin/users.html", rows=rows)


@bp.route("/users/create", methods=["POST"])
@role_required("super_admin")
def users_create():
    from werkzeug.security import generate_password_hash
    f = request.form
    username = (f.get("username") or "").strip()
    email = (f.get("email") or "").strip().lower()
    role = f.get("role") or "family"
    password = f.get("password") or pass_gen()
    if role not in ROLE_LEVEL:
        role = "family"
    if len(username) < 3 or "@" not in email:
        flash("Valid username and email required.", "danger")
        return redirect(url_for("admin.users"))
    if db.query("SELECT 1 FROM users WHERE username=? OR email=?", (username, email), one=True):
        flash("Username or email already exists.", "danger")
        return redirect(url_for("admin.users"))
    db.execute("INSERT INTO users (username, email, password_hash, full_name, phone, role) "
               "VALUES (?,?,?,?,?,?)",
               (username, email, generate_password_hash(password),
                (f.get("full_name") or "").strip(), (f.get("phone") or "").strip(), role))
    log_activity("user_create", "user", None, f"{username} role={role}")
    flash(f"User {username} created. Password: {password} (share securely, change on first login).",
          "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/toggle", methods=["POST"])
@role_required("super_admin")
def users_toggle(uid):
    row = db.query("SELECT id, is_active, role FROM users WHERE id=?", (uid,), one=True)
    if not row:
        abort(404)
    if row["role"] == "super_admin":
        admins = db.query("SELECT COUNT(*) AS n FROM users WHERE role='super_admin' AND is_active=1",
                          one=True)
        if row["is_active"] and admins["n"] <= 1:
            flash("Cannot suspend the last active super admin.", "danger")
            return redirect(url_for("admin.users"))
    db.execute("UPDATE users SET is_active=1-is_active, updated_at=? WHERE id=?",
               (utcnow_iso(), uid))
    log_activity("user_toggle", "user", uid, f"new_active={1 - row['is_active']}")
    flash("Account updated.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/reset", methods=["POST"])
@role_required("super_admin")
def users_reset(uid):
    from werkzeug.security import generate_password_hash
    row = db.query("SELECT username FROM users WHERE id=?", (uid,), one=True)
    if not row:
        abort(404)
    new_pw = pass_gen()
    db.execute("UPDATE users SET password_hash=?, must_change_pw=1, failed_logins=0, "
               "locked_until=NULL, updated_at=? WHERE id=?",
               (generate_password_hash(new_pw), utcnow_iso(), uid))
    log_activity("user_password_reset", "user", uid)
    flash(f"Password for {row['username']} reset to: {new_pw} (change on first login).", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/role", methods=["POST"])
@role_required("super_admin")
def users_role(uid):
    role = request.form.get("role") or ""
    if role not in ROLE_LEVEL:
        abort(400)
    row = db.query("SELECT role FROM users WHERE id=?", (uid,), one=True)
    if not row:
        abort(404)
    if row["role"] == "super_admin" and role != "super_admin":
        admins = db.query("SELECT COUNT(*) AS n FROM users WHERE role='super_admin' AND is_active=1",
                          one=True)
        if admins["n"] <= 1:
            flash("Cannot demote the last super admin.", "danger")
            return redirect(url_for("admin.users"))
    db.execute("UPDATE users SET role=?, updated_at=? WHERE id=?", (role, utcnow_iso(), uid))
    log_activity("user_role_change", "user", uid, role)
    flash("Role updated.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/activity")
@role_required("investigator")
def activity():
    page = max(0, int(request.args.get("page") or 0))
    rows = db.query(
        "SELECT a.*, u.username FROM activity_logs a LEFT JOIN users u ON u.id=a.user_id "
        "ORDER BY a.id DESC LIMIT 100 OFFSET ?", (page * 100,))
    return render_template("admin/activity.html", rows=rows, page=page)


@bp.route("/settings")
@role_required("super_admin")
def settings():
    keys = ["match_threshold", "alert_threshold", "dedupe_window_min",
            "ai_sample_interval", "mjpeg_fps_target", "max_concurrent_cameras",
            "detection_retention_days"]
    return render_template("admin/settings.html", settings={k: get_setting(k, "") for k in keys})


@bp.route("/telegram", methods=["GET"])
@role_required("super_admin")
def telegram():
    from modules.telegram_bot import telegram_settings_context
    return render_template("admin/telegram.html", **telegram_settings_context())


@bp.route("/telegram", methods=["POST"])
@role_required("super_admin")
def telegram_save():
    from modules.telegram_bot import save_settings
    save_settings(request.form)
    from modules.telegram_bot import configure_bot_menu
    configure_bot_menu()
    log_activity("telegram_settings_update")
    flash("Telegram settings saved.", "success")
    return redirect(url_for("admin.telegram"))


@bp.route("/telegram/test", methods=["POST"])
@role_required("super_admin")
def telegram_test():
    from modules.telegram_bot import test_bot
    result = test_bot(request.form.get("test_chat_id") or None)
    if result == "sent":
        flash("Test message sent.", "success")
    else:
        flash(f"Test failed/skipped: {result}", "danger")
    return redirect(url_for("admin.telegram"))


@bp.route("/telegram/accounts", methods=["POST"])
@role_required("super_admin")
def telegram_account_add():
    f = request.form
    label = (f.get("label") or "").strip()
    chat_id = (f.get("chat_id") or "").strip()
    atype = f.get("account_type") or "investigator"
    if label and chat_id:
        db.execute("INSERT INTO telegram_accounts (label, chat_id, account_type, user_id, "
                   "is_verified) VALUES (?,?,?,?,1)",
                   (label, chat_id, atype, f.get("user_id") or None))
        log_activity("telegram_account_add", detail=f"{atype}:{chat_id}")
        flash("Recipient added.", "success")
    return redirect(url_for("admin.telegram"))


@bp.route("/telegram/accounts/<int:aid>/toggle", methods=["POST"])
@role_required("super_admin")
def telegram_account_toggle(aid):
    db.execute("UPDATE telegram_accounts SET is_enabled=1-is_enabled WHERE id=?", (aid,))
    return redirect(url_for("admin.telegram"))


@bp.route("/telegram/accounts/<int:aid>/delete", methods=["POST"])
@role_required("super_admin")
def telegram_account_delete(aid):
    db.execute("DELETE FROM telegram_accounts WHERE id=?", (aid,))
    return redirect(url_for("admin.telegram"))


@bp.route("/settings", methods=["POST"])
@role_required("super_admin")
def settings_save():
    numeric = {"match_threshold": (0.1, 0.95), "alert_threshold": (0.1, 0.99),
               "dedupe_window_min": (1, 1440), "ai_sample_interval": (0.2, 60),
               "mjpeg_fps_target": (1, 30), "max_concurrent_cameras": (1, 25),
               "detection_retention_days": (0, 365)}
    for key, (lo, hi) in numeric.items():
        raw = (request.form.get(key) or "").strip()
        if raw:
            try:
                v = float(raw) if "." in raw else int(raw)
                if lo <= v <= hi:
                    set_setting(key, raw)
            except ValueError:
                continue
    log_activity("settings_update")
    flash("System settings updated.", "success")
    return redirect(url_for("admin.settings"))

