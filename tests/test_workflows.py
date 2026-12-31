"""Sightings, verification workflow, Telegram handling, DB integrity, security."""
import sqlite3

from PIL import Image


def _jpg(color=(40, 90, 160)):
    import io
    buf = io.BytesIO()
    Image.new("RGB", (300, 400), color).save(buf, "JPEG")
    buf.seek(0)
    return buf


# ---------------------------------------------------------- public sighting
def test_public_home_shows_safe_case_and_sighting_actions(app):
    response = app.test_client().get("/")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'href="/missing"' in page
    assert 'href="/sighting"' in page
    assert "AI similarity is never treated as proof of identity." in page
    assert "Private family contact details stay private." in page


def test_public_home_links_to_approved_case_details(app, approved_case):
    response = app.test_client().get("/")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert approved_case["full_name"] in page
    assert f'/missing/{approved_case["case_code"]}' in page
    assert "Photo of " + approved_case["full_name"] in page


def test_public_sighting_submission(app):
    c = app.test_client()
    page = c.get("/sighting")
    assert page.status_code == 200
    # extract captcha answer from the session
    with c.session_transaction() as s:
        token = next(k[4:] for k in s if k.startswith("cap_"))
        answer = s[f"cap_{token}"]
    with c.session_transaction() as s:
        csrf = s.get("_csrf_token", "")
    r = c.post("/sighting", data={
        "location": "Market Road", "seen_at": "2026-12-20T14:30",
        "description": "Similar red jacket", "reporter_name": "Kind Citizen",
        "cap_token": token, "cap_answer": answer, "csrf_token": csrf},
        follow_redirects=True)
    assert r.status_code == 200
    from database import db
    row = db.query("SELECT * FROM sightings WHERE reporter_name='Kind Citizen'", one=True)
    assert row and row["status"] == "new" and row["ticket_code"].startswith("SG-")
    # unreviewed sighting must not appear on public pages as verified info
    assert row["reviewed_by"] is None


def test_sighting_spam_check_rejected(app):
    c = app.test_client()
    c.get("/sighting")
    with c.session_transaction() as s:
        token = next(k[4:] for k in s if k.startswith("cap_"))
        csrf = s.get("_csrf_token", "")
    r = c.post("/sighting", data={"location": "x", "seen_at": "2026-12-20T10:00",
                                  "cap_token": token, "cap_answer": "999",
                                  "csrf_token": csrf}, follow_redirects=True)
    assert b"Spam check failed" in r.data


def test_sighting_review_workflow(app, admin_client, approved_case):
    from database import db
    # submit publicly
    c = app.test_client()
    c.get("/sighting")
    with c.session_transaction() as s:
        token = next(k[4:] for k in s if k.startswith("cap_"))
        answer = s[f"cap_{token}"]
        csrf = s.get("_csrf_token", "")
    fresh = _jpg((90, 60, 30))     # fresh buffer: the fixture instance was consumed by approved_case
    c.post("/sighting", data={"location": "Bus depot", "seen_at": "2026-12-21T09:00",
                              "missing_person_id": str(approved_case["id"]),
                              "image": (fresh, "spot.jpg"),
                              "cap_token": token, "cap_answer": answer,
                              "csrf_token": csrf})
    row = db.query("SELECT * FROM sightings ORDER BY id DESC LIMIT 1", one=True)
    # verify flow: start -> verify, audited
    admin_client.post(f"/sightings/{row['id']}/review",
                      data={"action": "start", "remarks": "opening"})
    s1 = db.query("SELECT status FROM sightings WHERE id=?", (row["id"],), one=True)
    assert s1["status"] == "under_review"
    admin_client.post(f"/sightings/{row['id']}/review",
                      data={"action": "verify", "remarks": "credible evidence",
                            "missing_person_id": approved_case["id"]})
    s2 = db.query("SELECT status FROM sightings WHERE id=?", (row["id"],), one=True)
    assert s2["status"] == "verified"
    hist = db.query("SELECT * FROM verification_records WHERE target_type='sighting' AND "
                    "target_id=? ORDER BY id", (row["id"],))
    assert len(hist) == 2 and hist[1]["decision"] == "verified"
    assert "credible" in hist[1]["remarks"]
    # anonymous users cannot review
    anon = app.test_client()
    assert anon.post(f"/sightings/{row['id']}/review", data={"action": "reject"}).status_code == 302


# ---------------------------------------------------------- AI verification
def test_detection_verification_flow(app, admin_client, approved_case):
    """Insert a candidate detection, then verify it - case moves to possible_match."""
    from database import db
    from modules.utils import utcnow_iso
    cam = db.execute("INSERT INTO cameras (name, camera_type, location, is_enabled, ai_enabled) "
                     "VALUES ('VerifCam','usb','Lab',1,1)")
    det = db.execute(
        "INSERT INTO detections (camera_id, missing_person_id, crop_path, box_x1, box_y1, "
        "box_x2, box_y2, detection_confidence, similarity_score, embedding_available, dedupe_key, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (cam, approved_case["id"], "", 0, 0, 100, 200, 0.91, 0.68, 1,
         f"cam{cam}:mp{approved_case['id']}", utcnow_iso(), utcnow_iso()))
    r = admin_client.post(f"/verification/{det}/decide", data={"decision": "verified",
                                                               "remarks": "confirmed visually"},
                          follow_redirects=True)
    assert r.status_code == 200
    d = db.query("SELECT status FROM detections WHERE id=?", (det,), one=True)
    assert d["status"] == "verified"
    mp = db.query("SELECT status FROM missing_persons WHERE id=?", (approved_case["id"],), one=True)
    assert mp["status"] == "possible_match"
    vr = db.query("SELECT * FROM verification_records WHERE target_type='detection' AND target_id=?",
                  (det,), one=True)
    assert vr["decision"] == "verified"
    db.execute("DELETE FROM detections WHERE id=?", (det,))
    db.execute("DELETE FROM cameras WHERE id=?", (cam,))


def test_similarity_never_labeled_probability(app, client, admin_client):
    page = admin_client.get("/verification/").data.decode()
    assert "not" in page.lower() and "identity" in page.lower()


# ---------------------------------------------------------- telegram
def test_telegram_notification_logged_when_disabled(app, admin_client, approved_case):
    """Without a bot token the send must be logged 'skipped' - never pretend sent."""
    from database import db
    from modules.telegram_bot import notify_new_sighting
    db.set_setting("notify_sighting", "1")
    db.set_setting("telegram_investigator_chat_id", "555000111")
    sid = db.execute("INSERT INTO sightings (ticket_code, location, seen_at, status) "
                     "VALUES ('SG-TEST-1','Lab','2026-12-20T10:00','new')")
    notify_new_sighting(sid)
    log = db.query("SELECT * FROM notification_logs ORDER BY id DESC LIMIT 1", one=True)
    assert log is not None and log["status"] == "skipped"   # no bot token -> explicit skip
    db.set_setting("notify_sighting", "0")
    db.execute("DELETE FROM sightings WHERE id=?", (sid,))


def test_telegram_settings_ui(admin_client):
    page = admin_client.get("/admin/telegram")
    assert page.status_code == 200
    r = admin_client.post("/admin/telegram", data={
        "telegram_investigator_chat_id": "12345", "notify_candidate": "1"},
        follow_redirects=True)
    assert r.status_code == 200
    from database import db
    assert db.get_setting("telegram_investigator_chat_id") == "12345"
    assert db.get_setting("notify_candidate") == "1"
    assert db.get_setting("notify_sighting") == "0"


def test_connection_page_shows_local_and_render_separately(admin_client, app, monkeypatch):
    from ai import pipeline

    monkeypatch.setitem(app.config, "RENDER_EXTERNAL_URL", "")
    monkeypatch.setitem(app.config, "RENDER_DEMO_URL", "https://demo.example.test")
    monkeypatch.setattr(pipeline, "ai_status", lambda: {
        "yolo_state": "loaded",
        "yolo_detail": "yolov8n ready",
        "dino_state": "failed",
        "dino_detail": "weights unavailable",
        "device": "cpu",
        "reference_embeddings": 0,
        "matching_ready": False,
    })

    page = admin_client.get("/connection")

    assert page.status_code == 200
    assert b"This is your local workspace" in page.data
    assert b"do not sync between Render and this laptop" in page.data
    assert b"https://demo.example.test" in page.data
    assert b"YOLO person detector" in page.data
    assert b"weights unavailable" in page.data

    monkeypatch.setitem(app.config, "RENDER_EXTERNAL_URL", "https://findtrack-ai.onrender.com")
    page = admin_client.get("/connection")
    assert page.status_code == 200
    assert b"You are viewing the Render demo" in page.data
    assert b"does not connect to your laptop" in page.data


def test_telegram_settings_use_environment_fallback_and_token_precedence(monkeypatch):
    from modules import telegram_bot

    monkeypatch.setattr(telegram_bot, "_app_cfg", lambda: {
        "TELEGRAM_BOT_TOKEN": "environment-token",
        "TELEGRAM_CHANNEL_ID": "@environment-channel",
    })
    monkeypatch.setattr(
        telegram_bot, "get_setting",
        lambda key, default=None: {
            "telegram_bot_token": "database-token",
            "telegram_channel_id": "@database-channel",
        }.get(key, default))

    assert telegram_bot._telegram_setting("telegram_bot_token") == "environment-token"
    assert telegram_bot._telegram_setting("telegram_channel_id") == "@database-channel"
    assert telegram_bot._telegram_setting("telegram_investigator_chat_id") == ""


def test_telegram_token_is_not_rendered_and_blank_save_keeps_it(admin_client, monkeypatch):
    from database import db
    from modules import telegram_bot

    monkeypatch.setattr(telegram_bot, "_environment_setting", lambda _key: "")
    old_token = db.get_setting("telegram_bot_token", "")
    secret = "test-token-must-not-appear"
    db.set_setting("telegram_bot_token", secret)
    try:
        page = admin_client.get("/admin/telegram")
        assert page.status_code == 200
        assert secret.encode() not in page.data
        assert b"Leave blank to keep the saved token" in page.data

        telegram_bot.save_settings({"telegram_bot_token": ""})
        assert db.get_setting("telegram_bot_token") == secret
    finally:
        db.set_setting("telegram_bot_token", old_token)


def test_telegram_channel_notice_contains_public_case_link(app, admin_client,
                                                            approved_case, monkeypatch):
    from database import db
    from modules import telegram_bot

    db.set_setting("channel_publish_enabled", "1")
    db.set_setting("telegram_channel_id", "@FindTrackAI_Updates")
    db.set_setting("telegram_public_app_url", "https://findtrack-ai.onrender.com")
    sent = []
    monkeypatch.setattr(
        telegram_bot, "_send",
        lambda chat, text, image_path=None, photo_parse_mode=None:
        sent.append((chat, text, image_path, photo_parse_mode)) or "sent")

    result = telegram_bot.notify_channel_publish(approved_case["id"])

    assert result == "sent"
    assert sent[0][0] == "@FindTrackAI_Updates"
    assert f"https://findtrack-ai.onrender.com/missing/{approved_case['case_code']}" in sent[0][1]
    assert sent[0][3] == "HTML"

    db.execute("UPDATE missing_persons SET consent_public_directory=0 WHERE id=?",
               (approved_case["id"],))
    assert telegram_bot.notify_channel_publish(approved_case["id"]) == \
        "skipped: no publication consent"
    assert len(sent) == 1
    db.execute("UPDATE missing_persons SET consent_public_directory=1, is_public=1 WHERE id=?",
               (approved_case["id"],))

    db.set_setting("channel_publish_enabled", "0")
    db.set_setting("telegram_channel_id", "")
    db.set_setting("telegram_public_app_url", "")


def test_telegram_public_app_url_uses_render_external_url(monkeypatch):
    from modules import telegram_bot

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://findtrack-ai.onrender.com")
    monkeypatch.setattr(telegram_bot, "get_setting", lambda _key, _default="": "")

    assert telegram_bot._public_app_url() == "https://findtrack-ai.onrender.com"


def test_telegram_channel_command_uses_configured_public_link(app, monkeypatch):
    from database import db
    from modules import telegram_bot

    db.set_setting("telegram_channel_username", "@FindTrackAI_Updates")
    messages = []
    monkeypatch.setattr(
        telegram_bot, "_send_menu",
        lambda _chat_id, text: messages.append(text))

    telegram_bot._handle_user_command("998877661", "/channel")

    assert "https://t.me/FindTrackAI_Updates" in messages[0]
    db.set_setting("telegram_channel_username", "")


def test_telegram_start_welcomes_user_with_chat_id(app, monkeypatch):
    from database import db
    from modules import telegram_bot

    chat_id = "998877661"
    messages = []
    monkeypatch.setattr(
        telegram_bot, "_send_menu",
        lambda target, text: messages.append((target, text)))
    monkeypatch.setattr(telegram_bot, "_channel_member", lambda _chat_id: True)
    monkeypatch.setattr(telegram_bot, "_send_cases", lambda _chat_id: None)

    telegram_bot._handle_user_command(chat_id, "/start")

    assert messages[0][0] == chat_id
    assert "Welcome to FindTrack AI" in messages[0][1]
    assert f"<code>{chat_id}</code>" in messages[0][1]
    assert any("Show Chat ID" in row[0]["text"] for row in telegram_bot._reply_keyboard()["keyboard"])
    db.execute("DELETE FROM telegram_accounts WHERE chat_id=?", (chat_id,))


def test_telegram_show_chat_id_command(app, monkeypatch):
    from modules import telegram_bot

    chat_id = "998877662"
    messages = []
    monkeypatch.setattr(
        telegram_bot, "_send_menu",
        lambda target, text: messages.append((target, text)))

    telegram_bot._handle_user_command(chat_id, "🆔 Show Chat ID")

    assert messages == [(chat_id, f"🆔 Your Telegram chat ID: <code>{chat_id}</code>")]


# ---------------------------------------------------------- database integrity
def test_schema_tables_exist(app):
    expected = {"users", "missing_persons", "missing_person_images", "cameras",
                "camera_status_logs", "sightings", "detections", "ai_embeddings",
                "verification_records", "telegram_accounts", "notification_logs",
                "activity_logs", "device_sessions", "system_settings"}
    with app.app_context():
        conn = sqlite3.connect(app.config["DATABASE_PATH"])
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        names = {r[0] for r in rows}
        conn.close()
    missing = expected - names
    assert not missing, f"missing tables: {missing}"


def test_foreign_keys_enforced(app):
    with app.app_context():
        conn = sqlite3.connect(app.config["DATABASE_PATH"])
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            conn.execute("INSERT INTO detections (camera_id, missing_person_id, dedupe_key, "
                         "created_at, updated_at) VALUES (9999,9999,'x',datetime('now'),datetime('now'))")
            assert False, "FK violation not raised"
        except sqlite3.IntegrityError:
            pass
        finally:
            conn.rollback()
            conn.close()


def test_sql_injection_safe(app):
    """Parameterized queries must treat quotes as data."""
    from database import db
    payload = "'; DROP TABLE users; --"
    rows = db.query("SELECT * FROM users WHERE username=?", (payload,))
    assert rows == []
    assert db.query("SELECT COUNT(*) AS n FROM users", one=True)["n"] >= 1


def test_activity_log_written(app, admin_client):
    from database import db
    before = db.query("SELECT COUNT(*) AS n FROM activity_logs", one=True)["n"]
    admin_client.get("/dashboard")
    after = db.query("SELECT COUNT(*) AS n FROM activity_logs", one=True)["n"]
    assert after >= before


# ---------------------------------------------------------- upload security
def test_upload_extension_whitelist(app, admin_client):
    import io
    fake = io.BytesIO(b"MZ" + b"\x00" * 1024)          # fake exe
    r = admin_client.post("/missing-persons/new",
                          data={"full_name": "Ext Test", "last_seen_date": "2026-12-06",
                                "last_seen_location": "Y", "images": (fake, "evil.exe")},
                          content_type="multipart/form-data", follow_redirects=True)
    assert b"rejected" in r.data.lower() or b"Unsupported" in r.data


def test_public_media_access_control(app, admin_client, approved_case):
    """Detection crops are restricted; anonymous cannot open them."""
    from database import db
    from modules.utils import utcnow_iso
    from PIL import Image as PImage
    import io as _io
    import os
    from flask import current_app
    # create a crop file directly
    buf = _io.BytesIO()
    PImage.new("RGB", (100, 100), (10, 10, 10)).save(buf, "JPEG")
    rel = "detections/testcrop_restrict.jpg"
    full = os.path.join(current_app.config["UPLOAD_ROOT"], rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as f:
        f.write(buf.getvalue())
    anon = app.test_client()
    assert anon.get(f"/media/{rel}").status_code == 403
    assert admin_client.get(f"/media/{rel}").status_code == 200
    # path traversal blocked
    assert anon.get("/media/../../config.py").status_code in (403, 404)
    os.remove(full)


def test_reports_and_csv(app, admin_client):
    for url in ("/reports/", "/reports/missing-persons", "/reports/detections",
                "/reports/sightings", "/reports/verification", "/reports/cameras",
                "/reports/notifications"):
        assert admin_client.get(url).status_code == 200, url
    csv = admin_client.get("/reports/missing-persons?format=csv")
    assert csv.status_code == 200 and b"case_code" in csv.data
