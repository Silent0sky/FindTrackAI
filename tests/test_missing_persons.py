"""Missing-person registration, image upload, approval workflow tests."""
import io
import os

from PIL import Image


def _jpg(color=(120, 40, 40), size=(320, 480)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    buf.seek(0)
    return buf


def test_register_requires_fields(admin_client):
    r = admin_client.post("/missing-persons/new", data={"full_name": ""},
                          follow_redirects=True)
    assert r.status_code == 200
    from database import db
    assert not db.query("SELECT 1 FROM missing_persons WHERE full_name=''", one=True)


def test_register_with_images_and_approve(admin_client, approved_case):
    from database import db
    assert approved_case["status"] == "approved"
    imgs = db.query("SELECT * FROM missing_person_images WHERE missing_person_id=?",
                    (approved_case["id"],))
    assert len(imgs) >= 1 and imgs[0]["is_primary"] == 1
    assert imgs[0]["is_approved"] == 1
    import os
    from flask import current_app
    full = os.path.join(current_app.config["UPLOAD_ROOT"], imgs[0]["file_path"])
    assert os.path.isfile(full), "image file stored on disk"


def test_approval_notifies_channel_for_consented_public_case(
        admin_client, approved_case, monkeypatch):
    from ai import pipeline
    from database import db
    from modules import telegram_bot

    pid = approved_case["id"]
    db.execute("UPDATE missing_persons SET status='pending_approval', is_public=0 WHERE id=?",
               (pid,))
    published = []
    monkeypatch.setattr(telegram_bot, "notify_channel_publish",
                        lambda case_id: published.append(case_id) or "sent")
    monkeypatch.setattr(pipeline, "embed_missing_person", lambda _case_id: 0)

    response = admin_client.post(f"/missing-persons/{pid}/approve",
                                 data={"action": "approve"}, follow_redirects=False)

    assert response.status_code == 302
    assert published == [pid]


def test_case_code_sequence(app, admin_client):
    from database import db
    data = {"full_name": "Code Seq", "last_seen_date": "2026-12-02",
            "last_seen_location": "Bus stand"}
    admin_client.post("/missing-persons/new", data=data, follow_redirects=True)
    row = db.query("SELECT case_code FROM missing_persons WHERE full_name='Code Seq'", one=True)
    assert row["case_code"].startswith("MP-2026-")


def test_family_sees_only_own_cases(app, admin_client, family_client, sample_jpeg):
    from database import db
    data = {"full_name": "Family Owned Case", "last_seen_date": "2026-12-03",
            "last_seen_location": "Market"}
    r = family_client.post("/missing-persons/new",
                           data={**data, "images": (sample_jpeg, "f.jpg")},
                           content_type="multipart/form-data", follow_redirects=True)
    assert r.status_code == 200
    row = db.query("SELECT * FROM missing_persons WHERE full_name='Family Owned Case'", one=True)
    assert row is not None
    # family cannot open someone else's case
    other = db.query("SELECT id FROM missing_persons WHERE full_name != 'Family Owned Case' "
                     "LIMIT 1", one=True)
    if other and other["id"] != row["id"]:
        assert family_client.get(f"/missing-persons/{other['id']}").status_code == 403


def test_family_case_starts_pending(family_client):
    from database import db
    family_client.post("/missing-persons/new",
                       data={"full_name": "Pending Case", "last_seen_date": "2026-12-04",
                             "last_seen_location": "Station"}, follow_redirects=True)
    row = db.query("SELECT status FROM missing_persons WHERE full_name='Pending Case'", one=True)
    assert row["status"] == "pending_approval"


def test_reject_non_image_upload(admin_client):
    fake = io.BytesIO(b"%PDF-1.4 not an image at all " + b"A" * 2048)
    r = admin_client.post("/missing-persons/new",
                          data={"full_name": "Bad Img", "last_seen_date": "2026-12-05",
                                "last_seen_location": "X", "images": (fake, "evil.pdf")},
                          content_type="multipart/form-data", follow_redirects=True)
    assert b"rejected" in r.data.lower()
    from database import db
    imgs = db.query("SELECT i.id FROM missing_person_images i JOIN missing_persons mp "
                    "ON mp.id=i.missing_person_id WHERE mp.full_name='Bad Img'")
    assert imgs == []


def test_public_directory_exposes_only_approved_consented(app, admin_client):
    from database import db
    # case without consent must not appear
    db.execute("UPDATE missing_persons SET is_public=0 WHERE consent_public_directory=0")
    client = app.test_client()
    page = client.get("/missing").data.decode()
    rows = db.query("SELECT case_code FROM missing_persons WHERE is_public=1")
    for r in rows:
        assert r["case_code"] in page
    hidden = db.query("SELECT case_code FROM missing_persons WHERE is_public=0")
    for r in hidden:
        assert r["case_code"] not in page


def test_public_case_page_hides_family_contact(app, approved_case):
    client = app.test_client()
    page = client.get(f"/missing/{approved_case['case_code']}").data.decode()
    assert "family_contact" not in page
    assert approved_case["case_code"] in page


def test_super_admin_can_delete_person(app, admin_client, approved_case):
    from database import db
    pid = approved_case["id"]
    r = admin_client.post(f"/missing-persons/{pid}/delete", follow_redirects=True)
    assert r.status_code == 200
    assert db.query("SELECT 1 FROM missing_persons WHERE id=?", (pid,), one=True) is None
    assert db.query("SELECT 1 FROM missing_person_images WHERE missing_person_id=?", (pid,), one=True) is None
    assert db.query("SELECT 1 FROM ai_embeddings WHERE image_id IN "
                    "(SELECT id FROM missing_person_images WHERE missing_person_id=?)",
                    (pid,), one=True) is None


def test_archive_flow(app, admin_client, approved_case):
    from database import db
    admin_client.post(f"/missing-persons/{approved_case['id']}/edit",
                      data={"full_name": approved_case["full_name"],
                            "last_seen_date": approved_case["last_seen_date"],
                            "last_seen_location": approved_case["last_seen_location"],
                            "status": "archived"}, follow_redirects=True)
    row = db.query("SELECT status FROM missing_persons WHERE id=?", (approved_case["id"],), one=True)
    assert row["status"] == "archived"
