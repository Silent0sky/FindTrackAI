"""Authentication & authorization: sessions, RBAC, CSRF, login rate limiting.

Roles: super_admin > investigator > family > public (public = not logged in).
"""
import time
from functools import wraps

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, session, url_for)

from database import db
from modules.utils import log_activity, utcnow_iso

bp = Blueprint("auth", __name__)

ROLE_LEVEL = {"super_admin": 4, "investigator": 3, "family": 2, "public": 1}

# in-memory login rate limiter: ip -> [timestamps]
_login_attempts = {}
_login_lock = __import__("threading").Lock()


# ---------------------------------------------------------------- helpers
def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    u = db.query("SELECT id, username, email, full_name, role, is_active, phone "
                 "FROM users WHERE id=?", (uid,), one=True)
    if not u or not u["is_active"]:
        session.clear()
        return None
    return u


def _wants_json():
    """True for API endpoints (401/403 JSON instead of redirects/HTML)."""
    return "/api/" in request.path


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            if _wants_json():
                return jsonify({"error": "authentication required"}), 401
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    """Allow only the listed roles (super_admin always allowed)."""
    def deco(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            u = current_user()
            if not u:
                if _wants_json():
                    return jsonify({"error": "authentication required"}), 401
                return redirect(url_for("auth.login", next=request.path))
            if u["role"] != "super_admin" and u["role"] not in roles:
                if _wants_json():
                    return jsonify({"error": "forbidden for your role"}), 403
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return deco


def min_role_required(level_name):
    def deco(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            u = current_user()
            if not u:
                return redirect(url_for("auth.login", next=request.path))
            if ROLE_LEVEL.get(u["role"], 0) < ROLE_LEVEL.get(level_name, 99):
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return deco


# ------------------------------------------------------------------- CSRF
def csrf_token():
    import secrets
    tok = session.get("_csrf_token")
    if not tok:
        tok = secrets.token_urlsafe(24)
        session["_csrf_token"] = tok
    return tok


EXEMPT_PREFIXES = ("/monitoring/api/camera/frame",)


def csrf_protect():
    if request.method not in ("POST", "PUT", "DELETE", "PATCH"):
        return
    path = request.path
    if any(path.startswith(p) for p in EXEMPT_PREFIXES):
        return
    # the phone frame upload authenticates via X-Device-Token instead of CSRF
    sess_tok = session.get("_csrf_token")
    if sess_tok is None:
        # no established session at all -> let the auth layer answer (401/302).
        # CSRF attacks cannot forge our cookie, so an empty session is not
        # a CSRF-relevant request.
        return
    tok = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not tok or tok != sess_tok:
        if request.path.startswith("/api/"):
            return jsonify({"error": "CSRF validation failed"}), 400
        abort(400, description="CSRF validation failed. Reload the page and try again.")


# ------------------------------------------------------------ rate limit
def _rate_limited(ip):
    limit = current_app.config["LOGIN_RATE_LIMIT"]
    window = current_app.config["LOGIN_RATE_WINDOW_MIN"] * 60
    now = time.time()
    with _login_lock:
        stamps = [t for t in _login_attempts.get(ip, []) if now - t < window]
        _login_attempts[ip] = stamps
        return len(stamps) >= limit


def _record_attempt(ip):
    with _login_lock:
        _login_attempts.setdefault(ip, []).append(time.time())


def _clear_attempts(ip):
    with _login_lock:
        _login_attempts.pop(ip, None)


def _render_login(status=200):
    from modules.telegram_bot import public_channel_url
    page = render_template("auth/login.html",
                           telegram_channel_url=public_channel_url())
    return page if status == 200 else (page, status)


# ------------------------------------------------------------------ views
@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        ip = request.remote_addr or "?"
        if not username or not password:
            flash("Enter both username and password.", "warning")
            return _render_login()
        if _rate_limited(ip):
            log_activity("login_rate_limited", detail=f"user={username}")
            flash("Too many failed attempts. Wait a few minutes and retry.", "danger")
            return _render_login(429)
        user = db.query("SELECT * FROM users WHERE username=? OR email=?",
                        (username, username), one=True)
        from werkzeug.security import check_password_hash
        if user and user["is_active"]:
            locked_until = user["locked_until"]
            if locked_until:
                from datetime import datetime, timezone
                lu = datetime.fromisoformat(locked_until.replace("Z", "+00:00"))
                if datetime.now(timezone.utc) < lu:
                    flash("Account temporarily locked. Try again later.", "danger")
                    return _render_login(423)
            if check_password_hash(user["password_hash"], password):
                session.clear()
                session.permanent = True
                session["user_id"] = user["id"]
                session["role"] = user["role"]
                session["username"] = user["username"]
                db.execute("UPDATE users SET failed_logins=0, locked_until=NULL WHERE id=?",
                           (user["id"],))
                _clear_attempts(ip)
                log_activity("login", "user", user["id"], f"role={user['role']}")
                nxt = request.args.get("next") or request.form.get("next") or "/dashboard"
                if not nxt.startswith("/") or nxt.startswith("//"):
                    nxt = "/dashboard"
                return redirect(nxt)
        _record_attempt(ip)
        if user:
            fails = (user["failed_logins"] or 0) + 1
            lock_until = None
            if fails >= current_app.config["LOGIN_RATE_LIMIT"]:
                lock_min = current_app.config["LOGIN_LOCKOUT_MIN"]
                from datetime import datetime, timedelta, timezone
                lock_until = (datetime.now(timezone.utc) +
                              timedelta(minutes=lock_min)).strftime("%Y-%m-%dT%H:%M:%SZ")
                fails = 0
            db.execute("UPDATE users SET failed_logins=?, locked_until=? WHERE id=?",
                       (fails, lock_until, user["id"]))
        log_activity("login_failed", detail=f"user={username}")
        flash("Invalid credentials.", "danger")
        return _render_login(401)
    return _render_login()


@bp.route("/register", methods=["GET", "POST"])
def register():
    """Public self-registration only creates family accounts."""
    if request.method == "POST":
        from werkzeug.security import generate_password_hash
        username = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        full_name = (request.form.get("full_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        if len(username) < 3 or not email or "@" not in email:
            flash("Provide a valid username and email.", "warning")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "warning")
        elif password != confirm:
            flash("Passwords do not match.", "warning")
        elif db.query("SELECT 1 FROM users WHERE username=? OR email=?", (username, email), one=True):
            flash("Username or email already registered.", "warning")
        else:
            uid = db.execute(
                "INSERT INTO users (username, email, password_hash, full_name, phone, role) "
                "VALUES (?,?,?,?,?,'family')",
                (username, email, generate_password_hash(password), full_name, phone))
            log_activity("register", "user", uid)
            flash("Account created. Please log in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/register.html")


@bp.route("/logout", methods=["POST"])
def logout():
    log_activity("logout")
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    u = current_user()
    if request.method == "POST":
        from werkzeug.security import check_password_hash, generate_password_hash
        cur_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm = request.form.get("confirm") or ""
        row = db.query("SELECT password_hash FROM users WHERE id=?", (u["id"],), one=True)
        if not check_password_hash(row["password_hash"], cur_pw):
            flash("Current password is incorrect.", "danger")
        elif len(new_pw) < 8:
            flash("New password must be at least 8 characters.", "warning")
        elif new_pw != confirm:
            flash("Passwords do not match.", "warning")
        else:
            db.execute("UPDATE users SET password_hash=?, updated_at=? WHERE id=?",
                       (generate_password_hash(new_pw), utcnow_iso(), u["id"]))
            log_activity("password_change", "user", u["id"])
            flash("Password updated.", "success")
    return render_template("auth/profile.html", user=u)
