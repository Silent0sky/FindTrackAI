"""Auth, RBAC, security tests."""
from tests.conftest import _login


# ---------------------------------------------------------- login/logout
def test_login_page_has_full_layout_and_preserves_auth_fields(client):
    response = client.get("/login")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'class="login-page"' in page
    assert 'class="login-story"' in page
    assert 'id="login-username" name="username"' in page
    assert 'id="login-password" name="password"' in page
    assert 'name="csrf_token"' in page


def test_login_page_links_to_configured_telegram_channel(client, app):
    from database import db
    db.set_setting("telegram_channel_username", "@FindTrackAI_Updates")

    response = client.get("/login")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'href="https://t.me/FindTrackAI_Updates"' in page
    assert "Join public Telegram channel" in page

    db.set_setting("telegram_channel_username", "")


def test_login_page_hides_invalid_telegram_channel_link(client, app):
    from database import db
    db.set_setting("telegram_channel_username", "https://example.com")

    response = client.get("/login")

    assert b"Join public Telegram channel" not in response.data
    db.set_setting("telegram_channel_username", "")


def test_login_success_logout(client):
    r = _login(client, "admin", "Admin@12345")
    assert b"Dashboard" in r.data or r.status_code == 200
    r = client.post("/logout", follow_redirects=True)
    assert r.status_code == 200
    r = client.get("/dashboard", follow_redirects=False)
    assert r.status_code == 302            # back to login


def test_login_wrong_password(client):
    client.get("/login")            # obtain session + CSRF token like a browser
    r = client.post("/login", data={"username": "admin", "password": "wrong"},
                    follow_redirects=True)
    assert r.status_code == 401


def test_password_hashed_in_db(app):
    from database import db
    row = db.query("SELECT password_hash FROM users WHERE username='admin'", one=True)
    assert row["password_hash"].startswith(("scrypt", "pbkdf2"))
    assert "Admin@12345" not in row["password_hash"]


def test_login_rate_limiting(app):
    with app.app_context():
        from modules.auth import _rate_limited, _record_attempt
        ip = "10.9.9.9"
        for _ in range(app.config["LOGIN_RATE_LIMIT"]):
            assert not _rate_limited(ip)
            _record_attempt(ip)
        assert _rate_limited(ip)


# ---------------------------------------------------------- role permissions
def test_family_cannot_access_admin_users(family_client):
    assert family_client.get("/admin/users").status_code == 403


def test_family_cannot_approve_cases(family_client):
    r = family_client.post("/missing-persons/1/approve", data={"action": "approve"})
    assert r.status_code == 403


def test_family_cannot_manage_cameras(family_client):
    r = family_client.post("/cameras/new", data={"name": "x", "camera_type": "usb"})
    assert r.status_code == 403


def test_investigator_cannot_create_users(investigator_client):
    r = investigator_client.post("/admin/users/create",
                                 data={"username": "h4x", "email": "h@x.io", "role": "super_admin"})
    assert r.status_code == 403


def test_unauthenticated_api_rejected(client):
    assert client.get("/cameras/api/status").status_code == 401
    assert client.get("/monitoring/api/status").status_code == 401


def test_role_required_api_json(client):
    r = client.post("/cameras/api/test", json={"camera_type": "usb"})
    assert r.status_code == 401
    assert r.get_json()["error"] == "authentication required"


# ---------------------------------------------------------- CSRF
def test_csrf_required_on_post(app):
    c = app.test_client()
    c.get("/login")
    r = c.post("/register", data={"username": "csrx", "email": "c@x.io",
                                  "password": "12345678", "confirm": "12345678"})
    assert r.status_code == 400        # missing token


def test_csrf_exempt_frame_api(app):
    r = app.test_client().post("/monitoring/api/camera/frame", data={"frame": "x"})
    assert r.status_code == 401        # auth error, NOT csrf error


# ---------------------------------------------------------- registration
def test_family_self_registration(app):
    c = app.test_client()
    c.get("/register")
    with c.session_transaction() as s:
        s["_csrf_token"] = "test-token-123"
    r = c.post("/register", data={"username": "newfam", "email": "nf@test.io",
                                  "full_name": "New Fam", "password": "Passw0rd1",
                                  "confirm": "Passw0rd1", "csrf_token": "test-token-123"},
               follow_redirects=True)
    assert r.status_code == 200
    from database import db
    with app.app_context():
        row = db.query("SELECT role FROM users WHERE username='newfam'", one=True)
    assert row["role"] == "family"
