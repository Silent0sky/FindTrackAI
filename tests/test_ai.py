"""AI modules: model loading, person detection, similarity, pipeline, uploads."""
import numpy as np
import pytest


# --------------------------------------------------------- similarity core
def test_cosine_similarity_identical():
    from ai.similarity import cosine_similarity
    v = np.array([0.6, 0.8], dtype=np.float32)
    assert abs(cosine_similarity(v, v) - 1.0) < 1e-5


def test_cosine_similarity_orthogonal():
    from ai.similarity import cosine_similarity
    a, b = np.array([1.0, 0.0]), np.array([0.0, 1.0])
    assert cosine_similarity(a, b) == 0.0


def test_best_match_threshold():
    from ai.similarity import best_match
    q = np.array([1.0, 0.0], dtype=np.float32)
    refs = [{"image_id": 1, "missing_person_id": 10, "vector": np.array([0.0, 1.0], dtype=np.float32)},
            {"image_id": 2, "missing_person_id": 11, "vector": np.array([0.95, 0.31], dtype=np.float32)}]
    best, score = best_match(q, refs, threshold=0.8)
    assert best["missing_person_id"] == 11 and score > 0.9
    best2, score2 = best_match(q, refs[:1], threshold=0.8)
    assert best2 is None


def test_model_registry_explicit_unavailable(app):
    """With an unreachable weights path the registry must report 'failed'
    with the reason - never pretend the model is operational."""
    from ai.model_loader import REGISTRY
    saved_model, saved_state = REGISTRY._yolo, dict(REGISTRY._status["yolo"])
    app.config["YOLO_WEIGHTS"] = "/nonexistent/path/yolov8n.pt"
    REGISTRY._yolo = None
    REGISTRY._status["yolo"] = {"state": "not_loaded", "detail": "", "weights": ""}
    try:
        assert REGISTRY.get_yolo() is None
        st = REGISTRY.status()
        assert st["yolo_state"] == "failed"
        assert "not found" in st["yolo_detail"]
    finally:
        REGISTRY._yolo = saved_model
        REGISTRY._status["yolo"] = saved_state


def test_model_registry_manual_toggle(app):
    from ai.model_loader import REGISTRY
    saved_enabled = REGISTRY._enabled["yolo"]
    saved_state = REGISTRY._status["yolo"]["state"]
    try:
        REGISTRY.set_enabled("yolo", False)
        assert REGISTRY.get_yolo() is None
        assert REGISTRY.status()["yolo_state"] == "disabled"
        assert REGISTRY.status()["yolo_enabled"] is False

        REGISTRY.set_enabled("yolo", True)
        assert REGISTRY.status()["yolo_state"] == saved_state
        assert REGISTRY.status()["yolo_enabled"] is True
    finally:
        REGISTRY.set_enabled("yolo", saved_enabled)


def test_model_registry_reload_retries_failed_model(app, monkeypatch):
    from ai.model_loader import REGISTRY
    saved_model = REGISTRY._yolo
    saved_state = dict(REGISTRY._status["yolo"])
    saved_enabled = REGISTRY._enabled["yolo"]
    try:
        REGISTRY._yolo = None
        REGISTRY._enabled["yolo"] = True
        REGISTRY._status["yolo"] = {
            "state": "failed", "detail": "previous error", "weights": "configured.pt"}

        def load_yolo():
            REGISTRY._yolo = object()
            REGISTRY._status["yolo"].update(state="loaded", detail="ready")

        monkeypatch.setattr(REGISTRY, "_load_yolo", load_yolo)
        status = REGISTRY.reload_model("yolo")
        assert status["yolo_state"] == "loaded"
        assert status["yolo_detail"] == "ready"
    finally:
        REGISTRY._yolo = saved_model
        REGISTRY._status["yolo"] = saved_state
        REGISTRY._enabled["yolo"] = saved_enabled


def test_detector_returns_empty_without_model(app):
    from ai import yolo_detector
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    assert yolo_detector.detect_persons(frame) == []


def test_filter_boxes_small():
    from ai.yolo_detector import filter_boxes
    dets = [{"box": (0, 0, 10, 10), "conf": 0.9}, {"box": (0, 0, 100, 90), "conf": 0.8}]
    assert len(filter_boxes(dets, min_area=1000)) == 1


def test_crop_person():
    from ai.yolo_detector import crop_person
    frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
    crop = crop_person(frame, (100, 100, 220, 380))
    assert crop is not None and crop.shape[0] > 0


def test_annotate_only_real_detections():
    from ai.yolo_detector import annotate_frame
    frame = np.zeros((200, 200, 3), dtype=np.uint8)
    out = annotate_frame(frame, [{"box": (10, 10, 60, 90), "conf": 0.7}])
    assert out.shape == frame.shape


@pytest.mark.parametrize("vec1,vec2,expected_high", [
    (True, True, True), (True, False, False),
])
def test_reference_cache_loads(app, approved_case, vec1, vec2, expected_high):
    """approved_case fixture stores an image; embeddings only exist if DINOv2 loaded."""
    from ai import pipeline
    refs = pipeline.load_references(force=True)
    from ai.feature_extractor import is_available
    if is_available():
        assert len(refs) >= 1
    else:
        st = pipeline.ai_status()
        assert st["dino_state"] == "failed"
        assert st["matching_ready"] is False


def test_ai_status_shape(app):
    from ai import pipeline
    st = pipeline.ai_status()
    for key in ("yolo_state", "dino_state", "device", "reference_embeddings", "matching_ready"):
        assert key in st
    for key in ("yolo_enabled", "dino_enabled"):
        assert key in st


def test_ai_model_toggle_endpoint(app, admin_client):
    from ai.model_loader import REGISTRY
    from database import get_setting, set_setting
    saved_enabled = REGISTRY._enabled["yolo"]
    saved_setting = get_setting("ai_yolo_enabled", "1")
    try:
        response = admin_client.post(
            "/dashboard/api/models/yolo", json={"enabled": False})
        assert response.status_code == 200
        assert response.get_json()["yolo_state"] == "disabled"
        assert response.get_json()["yolo_enabled"] is False
        assert get_setting("ai_yolo_enabled", "1") == "0"
    finally:
        REGISTRY.set_enabled("yolo", saved_enabled)
        set_setting("ai_yolo_enabled", saved_setting)


def test_latest_candidate_api(app, admin_client):
    from database import db
    camera_id = db.execute(
        "INSERT INTO cameras (name,camera_type,location,is_enabled,ai_enabled) "
        "VALUES (?,?,?,?,?)",
        ("Notification Camera", "usb", "Test", 1, 1))
    person_id = db.execute(
        "INSERT INTO missing_persons "
        "(case_code,registered_by,full_name,last_seen_date,last_seen_location,status) "
        "VALUES (?,?,?,?,?,?)",
        ("MP-NOTIFY-001", 1, "Notification Person", "2026-12-01",
         "Test", "approved"))
    detection_id = db.execute(
        "INSERT INTO detections "
        "(camera_id,missing_person_id,similarity_score,source,dedupe_key,status) "
        "VALUES (?,?,?,?,?,?)",
        (camera_id, person_id, 0.83, "camera", "notify:test", "new_candidate"))

    response = admin_client.get("/detections/api/latest-candidate")
    assert response.status_code == 200
    candidate = response.get_json()["candidate"]
    assert candidate["detection_id"] == detection_id
    assert candidate["full_name"] == "Notification Person"
    assert candidate["camera_name"] == "Notification Camera"


def test_dashboard_model_controls_render(app, admin_client, tmp_path):
    original_yolo = app.config["YOLO_WEIGHTS"]
    original_dino = app.config["DINO_WEIGHTS"]
    app.config["YOLO_WEIGHTS"] = str(tmp_path / "missing-yolo.pt")
    app.config["DINO_WEIGHTS"] = str(tmp_path / "missing-dino.pth")
    try:
        response = admin_client.get("/dashboard")
        assert response.status_code == 200
        assert b"id=\"aiModelModal\"" in response.data
        assert b"data-ai-model=\"yolo\"" in response.data
        assert b"data-ai-model=\"dino\"" in response.data
        assert b"data-model-download=\"yolo\"" in response.data
        assert b"data-model-download=\"dino\"" in response.data
    finally:
        app.config["YOLO_WEIGHTS"] = original_yolo
        app.config["DINO_WEIGHTS"] = original_dino


def test_model_weights_download_uses_configured_path(app, admin_client, monkeypatch, tmp_path):
    import os
    import time

    from ai.model_loader import REGISTRY
    from modules import dashboard

    original_path = app.config["YOLO_WEIGHTS"]
    configured_path = tmp_path / "custom_models" / "custom-yolo.pt"
    app.config["YOLO_WEIGHTS"] = str(configured_path)
    state = dashboard._model_download_state()
    with state["lock"]:
        state["jobs"].pop("yolo", None)

    def fake_download(model, path, progress):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as downloaded:
            downloaded.write(b"model weights")
        progress(100)
        return len(b"model weights")

    monkeypatch.setattr(dashboard, "_download_model_file", fake_download)
    monkeypatch.setattr(REGISTRY, "reload_model", lambda model: {
        "yolo_state": "disabled", "yolo_detail": ""})
    try:
        response = admin_client.post("/dashboard/api/models/yolo/download", json={})
        assert response.status_code == 202

        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status_response = admin_client.get("/dashboard/api/models/yolo/download")
            job = status_response.get_json()
            if job["status"] not in ("downloading", "loading"):
                break
            time.sleep(.01)

        assert status_response.status_code == 200
        assert job["status"] == "complete"
        assert job["model_state"] == "disabled"
        assert configured_path.read_bytes() == b"model weights"
    finally:
        app.config["YOLO_WEIGHTS"] = original_path


def test_dashboard_stat_icons_are_clickable(admin_client):
    response = admin_client.get("/dashboard")
    assert response.status_code == 200
    for href in (
        "/missing-persons/",
        "/missing-persons/?status=active",
        "/missing-persons/?status=approved",
        "/cameras/",
        "/monitoring/",
        "/detections/",
        "/verification/?status=new_candidate",
        "/verification/?status=verified",
        "/sightings/",
    ):
        assert f'href="{href}"'.encode() in response.data


def test_process_frame_smoke(app, ctx):
    """Pipeline must never raise on a synthetic frame; without YOLO weights it
    returns empty detections (explicitly unavailable, not fabricated)."""
    from ai import pipeline
    frame = np.random.randint(0, 255, (360, 640, 3), dtype=np.uint8)
    res = pipeline.process_frame(1, frame)
    assert "detections" in res and "candidates" in res
