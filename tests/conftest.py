"""Pytest fixtures: isolated app + db + session client."""
import os
import sys
import tempfile

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

os.environ["FINDTRACK_DB"] = os.path.join(tempfile.mkdtemp(prefix="ft_test_"), "test.db")
os.environ["FINDTRACK_SECRET_KEY"] = "test-secret-key-for-pytest-only"
os.environ["FINDTRACK_ADMIN_PASSWORD"] = "Admin@12345"


@pytest.fixture(scope="session")
def app():
    from app import create_app
    application = create_app()
    application.config["TESTING"] = True
    application.config["WTF_CSRF_ENABLED"] = False
    return application


@pytest.fixture(autouse=True)
def _app_ctx(request):
    """Give every test that uses the app an active application context so
    module-level db helpers work like they do inside requests."""
    if "app" not in request.fixturenames:
        yield
        return
    app = request.getfixturevalue("app")
    with app.app_context():
        yield


@pytest.fixture()
def ctx(app):
    with app.app_context() as c:
        yield c


class CsrfClient:
    """Wraps a Flask test client to behave like a real browser: every POST
    automatically carries the session's CSRF token (unless already set)."""

    def __init__(self, client):
        self._c = client

    def post(self, url, data=None, **kw):
        if kw.get("json") is not None:
            with self._c.session_transaction() as s:
                tok = s.get("_csrf_token", "")
            headers = dict(kw.get("headers") or {})
            headers.setdefault("X-CSRF-Token", tok)
            kw["headers"] = headers
        else:
            data = dict(data or {})
            if "csrf_token" not in data:
                with self._c.session_transaction() as s:
                    data["csrf_token"] = s.get("_csrf_token", "")
        return self._c.post(url, data=data, **kw)

    def __getattr__(self, name):
        return getattr(self._c, name)


@pytest.fixture()
def client(app):
    return CsrfClient(app.test_client())


@pytest.fixture()
def admin_client(app):
    c = CsrfClient(app.test_client())
    _login(c, "admin", "Admin@12345")
    return c


@pytest.fixture()
def raw_client(app):
    """Un-wrapped client for tests that deliberately omit CSRF tokens."""
    return app.test_client()


def _login(client, username, password):
    client.get("/login")
    with client.session_transaction() as s:
        token = s.get("_csrf_token", "")
    r = client.post("/login", data={"username": username, "password": password,
                                    "csrf_token": token}, follow_redirects=True)
    assert r.status_code == 200
    return r


@pytest.fixture()
def investigator_client(app, ctx):
    """Second investigator account."""
    from werkzeug.security import generate_password_hash
    from database import db
    db.execute("INSERT OR IGNORE INTO users (username, email, password_hash, full_name, role) "
               "VALUES (?,?,?,?,?)",
               ("inv2", "inv2@test.local", generate_password_hash("Inv@12345"),
                "Investigator Two", "investigator"))
    c = CsrfClient(app.test_client())
    _login(c, "inv2", "Inv@12345")
    return c


@pytest.fixture()
def family_client(app):
    c = CsrfClient(app.test_client())
    _login(c, "family1", "Fam@12345")
    return c


@pytest.fixture(scope="session", autouse=True)
def seed_users(app):
    """Seed non-admin users once."""
    from werkzeug.security import generate_password_hash
    from database import db
    with app.app_context():
        if not db.query("SELECT 1 FROM users WHERE username='family1'", one=True):
            db.execute("INSERT INTO users (username, email, password_hash, full_name, phone, role) "
                       "VALUES ('family1','fam@test.local',?,'Family One','+910000000000','family')",
                       (generate_password_hash("Fam@12345"),))
        db.set_setting("notify_candidate", "0")     # never hit network during tests
        db.set_setting("notify_sighting", "0")
        db.set_setting("notify_family_case", "0")
        db.set_setting("notify_status", "0")
        db.set_setting("notify_status_family", "0")
        db.set_setting("notify_camera_failure", "0")


@pytest.fixture()
def sample_jpeg(tmp_path):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (320, 480), (110, 130, 170)).save(buf, "JPEG")
    buf.seek(0)
    return buf


@pytest.fixture()
def approved_case(app, admin_client, sample_jpeg):
    """Approved missing-person case with an image, owned by admin. Unique per test."""
    import uuid
    from database import db
    name = f"Test Person {uuid.uuid4().hex[:8]}"
    data = {
        "full_name": name, "age": "30", "gender": "male",
        "last_seen_date": "2026-12-01", "last_seen_location": "Central Park",
        "clothing_description": "Red jacket", "family_contact_name": "Rel",
        "family_contact_phone": "+9100000000", "consent_public": "1",
    }
    r = admin_client.post("/missing-persons/new", data={**data, "images": (sample_jpeg, "ref.jpg")},
                          content_type="multipart/form-data", follow_redirects=True)
    assert r.status_code == 200
    row = db.query("SELECT * FROM missing_persons WHERE full_name=?", (name,), one=True)
    assert row, "case creation failed"
    admin_client.post(f"/missing-persons/{row['id']}/approve", data={"action": "approve"})
    row = db.query("SELECT * FROM missing_persons WHERE id=?", (row["id"],), one=True)
    assert row["status"] == "approved", "approval failed"
    return row
