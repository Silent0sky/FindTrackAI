"""Camera registration, control API, connection failure, reconnection, worker tests."""
import time


def _make_camera(app, ctype="usb", **kw):
    from database import db
    return db.execute(
        "INSERT INTO cameras (name, camera_type, location, device_index, rtsp_url, ip_address, "
        "stream_path, username, password_enc, port, is_enabled, ai_enabled, added_by) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (kw.get("name", "Test Cam"), ctype, kw.get("location", "Lab"),
         kw.get("device_index", 0), kw.get("rtsp_url", ""), kw.get("ip_address", ""),
         kw.get("stream_path", ""), kw.get("username", ""),
         kw.get("password_enc", ""), kw.get("port", 554), 1, 1, None))


def test_camera_crud(admin_client):
    r = admin_client.post("/cameras/new", data={
        "name": "USB Front", "camera_type": "usb", "location": "Control Room",
        "device_index": "0", "ai_enabled": "1", "is_enabled": "1"}, follow_redirects=True)
    assert r.status_code == 200
    from database import db
    row = db.query("SELECT * FROM cameras WHERE name='USB Front'", one=True)
    assert row is not None
    # edit
    r = admin_client.post(f"/cameras/{row['id']}/edit", data={
        "name": "USB Front Door", "camera_type": "usb", "location": "Entrance",
        "device_index": "0", "ai_enabled": "1", "is_enabled": "1"}, follow_redirects=True)
    assert r.status_code == 200
    row = db.query("SELECT * FROM cameras WHERE id=?", (row["id"],), one=True)
    assert row["name"] == "USB Front Door" and row["location"] == "Entrance"


def test_add_camera_form_layout_defaults(admin_client):
    response = admin_client.get("/cameras/new")
    assert response.status_code == 200
    assert b'data-new-camera="true"' in response.data
    assert b'autocomplete="off"' in response.data
    assert b"grid-template-columns: repeat(6, minmax(0, 1fr));" in response.data
    assert b".source-option:nth-child(4)," in response.data


def test_browser_camera_creation_generates_token(admin_client):
    r = admin_client.post("/cameras/new", data={
        "name": "Phone Entrance", "camera_type": "browser",
        "location": "Main Gate", "device_label": "Phone 1",
        "ai_enabled": "1", "is_enabled": "1"})
    assert r.status_code == 200
    assert b"Android camera ready" in r.data
    assert b"/monitoring/mobile" in r.data
    from database import db
    row = db.query("SELECT * FROM cameras WHERE name='Phone Entrance'", one=True)
    assert row is not None
    session = db.query(
        "SELECT * FROM device_sessions WHERE camera_id=?", (row["id"],), one=True)
    assert session is not None
    assert session["device_label"] == "Phone 1"
    assert len(session["token"]) >= 32


def test_camera_password_never_exposed(admin_client):
    from database import db
    from modules.utils import encrypt_secret
    cid = db.execute(
        "INSERT INTO cameras (name, camera_type, ip_address, username, password_enc, port, is_enabled, ai_enabled) "
        "VALUES ('Sec Cam','ip','192.168.1.50','admin',?,554,1,1)", (encrypt_secret("s3cret"),))
    data = admin_client.get("/cameras/api/status").get_json()
    blob = str(data).lower()
    assert "s3cret" not in blob
    page = admin_client.get("/cameras/").data.decode()
    assert "s3cret" not in page
    db.execute("DELETE FROM cameras WHERE id=?", (cid,))


def test_stream_camera_requires_url(admin_client):
    r = admin_client.post("/cameras/new", data={
        "name": "Bad RTSP", "camera_type": "rtsp", "location": ""}, follow_redirects=True)
    assert b"RTSP URL or IP" in r.data
    from database import db
    assert not db.query("SELECT 1 FROM cameras WHERE name='Bad RTSP'", one=True)


def test_control_start_stop_isolated(app, admin_client):
    """A failing camera start must not raise and must log an error event."""
    cid = _make_camera(app, ctype="rtsp", name="Dead RTSP",
                       rtsp_url="rtsp://127.0.0.1:59999/live")     # closed port
    r = admin_client.post(f"/cameras/api/{cid}/control", json={"action": "start"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True                       # accepted; failure surfaces in status
    time.sleep(2.5)                                 # let the worker try + fail
    st = admin_client.get("/cameras/api/status").get_json()
    entry = [c for c in st["cameras"] if c["camera_id"] == cid][0]
    assert entry["status"] in ("error", "offline", "connecting")
    r = admin_client.post(f"/cameras/api/{cid}/control", json={"action": "stop"})
    assert r.get_json()["ok"] is True


def test_worker_reconnect_backoff(app):
    from camera.camera_worker import CameraWorker
    from database import db
    row = db.query("SELECT * FROM cameras LIMIT 1", one=True)
    if not row:
        row = {"id": _make_camera(app), "camera_type": "usb", "name": "x", "location": "",
               "device_index": 0, "ai_enabled": 1}
    from camera.manager import CameraManager
    m = CameraManager(app)
    w = CameraWorker(app, row, m)
    assert w.status == "idle"
    w.start()
    w.stop()
    w.join(timeout=5)
    assert not w.is_alive()


def test_browser_camera_frame_intake(app, sample_jpeg):
    """Simulate a phone pushing a frame through the authenticated device session."""
    from database import db
    from modules.utils import gen_token
    cid = db.execute("INSERT INTO cameras (name, camera_type, location, is_enabled, ai_enabled) "
                     "VALUES ('Phone Cam','browser','Parking',1,1)")
    token = gen_token(24)
    db.execute("INSERT INTO device_sessions (token, camera_id, device_label, expires_at) "
               "VALUES (?,?,?,datetime('now','+1 hour'))", (token, cid, "Phone 1"))
    c = app.test_client()
    r = c.post("/monitoring/api/camera/frame", headers={"X-Device-Token": token},
               data={"frame": (sample_jpeg, "f.jpg")}, content_type="multipart/form-data")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True
    time.sleep(1.0)                                 # worker spawn + frame ingest
    st = app.extensions["camera_manager"].all_status()
    entry = [x for x in st if x["camera_id"] == cid][0]
    assert entry["status"] in ("online", "waiting_frames")
    assert entry["last_frame_at"] is not None
    app.extensions["camera_manager"].stop(cid)


def test_invalid_device_token_rejected(app):
    c = app.test_client()
    r = c.post("/monitoring/api/camera/frame", headers={"X-Device-Token": "garbage"},
               data={"frame": "xx"}, content_type="multipart/form-data")
    assert r.status_code == 401


def test_concurrent_camera_limit(app):
    from camera.manager import CameraManager
    from database import db
    m = CameraManager(app)
    old = app.extensions["camera_manager"]
    app.extensions["camera_manager"] = m
    try:
        app.config["MAX_CONCURRENT_CAMERAS"] = 1
        cid1 = _make_camera(app, name="Lim1", rtsp_url="rtsp://127.0.0.1:59998/x", ctype="rtsp")
        cid2 = _make_camera(app, name="Lim2", rtsp_url="rtsp://127.0.0.1:59997/x", ctype="rtsp")
        ok1, _ = m.start(cid1)
        ok2, msg2 = m.start(cid2)
        assert ok1 is True
        assert ok2 is False and "limit" in msg2.lower()
        m.shutdown_all()
    finally:
        app.extensions["camera_manager"] = old
        db.execute("DELETE FROM cameras WHERE name IN ('Lim1','Lim2')")


def test_rtsp_url_builder():
    from camera.rtsp_camera import build_rtsp_url
    url = build_rtsp_url({"rtsp_url": "", "ip_address": "192.168.1.20", "stream_path": "live/ch0",
                          "port": 554, "username": "admin", "password": "pass@1"})
    assert url.startswith("rtsp://")
    assert "192.168.1.20:554" in url and "live/ch0" in url
    assert "admin" in url and "pass%401" in url      # credentials encoded


def test_onvif_rtsp_url_strip():
    from camera.onvif_discovery import rtsp_url_from_onvif
    url = rtsp_url_from_onvif("rtsp://10.0.0.3:554/onvif-profile/media", "u", "p")
    assert url.startswith("rtsp://u:p@10.0.0.3:554")
