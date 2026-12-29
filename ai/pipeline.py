"""AI pipeline: frame -> YOLO persons -> DINOv2 embeddings -> cosine match
against approved missing-person references -> persist candidate detections ->
trigger Telegram alerts (with dedupe window).

Rules enforced here:
- Only APPROVED missing-person records participate in matching.
- Detection confidence and similarity are stored separately.
- When DINOv2 is unavailable, no matching happens and the status surfaces as
  "unavailable" - results are never fabricated.
- Duplicate alerts for the same camera+person inside the dedupe window are
  suppressed.
"""
import logging
import threading
import time

import numpy as np

from ai import feature_extractor, similarity, yolo_detector
from ai.model_loader import REGISTRY
from modules.utils import save_pil_image, utcnow_iso

logger = logging.getLogger("findtrack.ai")

_LOCK = threading.RLock()
_REF_CACHE = {"loaded_at": 0.0, "refs": []}          # person-level merged refs


# ------------------------------------------------------------------ refs
def load_references(force=False):
    """Load embeddings of approved missing persons from ai_embeddings table.
    Multiple reference images per person are merged by keeping all vectors."""
    with _LOCK:
        now = time.time()
        if not force and now - _REF_CACHE["loaded_at"] < 10:
            return _REF_CACHE["refs"]
        from database import db
        rows = db.query(
            "SELECT e.id AS emb_id, e.image_id, e.vector, e.dim, "
            "       i.missing_person_id "
            "FROM ai_embeddings e "
            "JOIN missing_person_images i ON i.id = e.image_id "
            "JOIN missing_persons mp ON mp.id = i.missing_person_id "
            "WHERE e.ref_type='reference' AND mp.status IN ('approved','under_investigation','possible_match')")
        refs = []
        for r in rows:
            try:
                from modules.utils import un_b64_embed
                vec = un_b64_embed(r["vector"])
                if vec.shape[0] == r["dim"] and abs(float(np.linalg.norm(vec)) - 1.0) < 0.05:
                    refs.append({"emb_id": r["emb_id"], "image_id": r["image_id"],
                                 "missing_person_id": r["missing_person_id"],
                                 "vector": vec})
            except Exception:
                continue
        _REF_CACHE["refs"] = refs
        _REF_CACHE["loaded_at"] = now
        return refs


def invalidate_reference_cache():
    with _LOCK:
        _REF_CACHE["loaded_at"] = 0.0


# ------------------------------------------------------------------ dedupe
def _recent_duplicate(conn, camera_id, person_id, window_min):
    row = conn.execute(
        "SELECT 1 FROM detections WHERE camera_id=? AND missing_person_id=? "
        "AND created_at >= datetime('now', ?) LIMIT 1",
        (camera_id, person_id, f'-{int(window_min)} minutes')).fetchone()
    return row is not None


# ------------------------------------------------------------------ core
def process_frame(camera_id, frame_bgr, draw_candidates=False):
    """Run the full pipeline on one frame.

    Returns dict with live info for the monitor overlay:
      {detections: [{box, conf}], candidates: {idx: {...}}, timestamp, ai_active}
    """
    ts = utcnow_iso()
    result = {"detections": [], "candidates": {}, "timestamp": ts,
              "ai_active": False, "note": ""}
    dets = yolo_detector.detect_persons(frame_bgr)
    result["ai_active"] = True
    dets = yolo_detector.filter_boxes(dets)
    result["detections"] = [{"box": d["box"], "conf": round(d["conf"], 3)} for d in dets]
    if not dets:
        return result

    if not feature_extractor.is_available():
        result["note"] = "dino_unavailable"
        return result

    refs = load_references()
    if not refs:
        return result

    def _num(config_key, setting_key, default, cast=float):
        try:
            from flask import current_app
            from database.db import get_setting
            raw = get_setting(setting_key, "")
            if raw not in ("", None):
                return cast(raw)
            return cast(current_app.config[config_key])
        except RuntimeError:
            from config import Config
            return cast(getattr(Config, config_key))

    threshold = _num("MATCH_THRESHOLD", "match_threshold", 0.55)
    alert_threshold = _num("MATCH_ALERT_THRESHOLD", "alert_threshold", 0.62)
    window = int(_num("DEDUPE_WINDOW_MIN", "dedupe_window_min", 30, int))

    matches = []   # (det_index, ref, score)
    for idx, d in enumerate(dets):
        crop = yolo_detector.crop_person(frame_bgr, d["box"])
        if crop is None:
            continue
        vec = feature_extractor.extract_embedding(crop)
        if vec is None:
            continue
        ref, score = similarity.best_match(vec, refs, threshold)
        if ref is not None:
            matches.append((idx, ref, score, crop, vec))

    if not matches:
        return result

    # Group by person, keep best score per person for this frame
    best_per_person = {}
    for idx, ref, score, crop, vec in matches:
        pid = ref["missing_person_id"]
        if pid not in best_per_person or score > best_per_person[pid][2]:
            best_per_person[pid] = (idx, ref, score, crop, vec)

    for pid, (idx, ref, score, crop, vec) in best_per_person.items():
        if score >= alert_threshold:
            created = _persist_candidate(camera_id, ref, score, crop, dets[idx],
                                         vec, ts, window)
            if created:
                result["candidates"][idx] = {
                    "missing_person_id": pid,
                    "similarity": round(score, 4),
                    "detection_id": created,
                }
    return result


def _persist_candidate(camera_id, ref, score, crop_bgr, det, vec, ts, window_min):
    """Store detection row + crop image + alert if not duplicate. Returns id or None."""
    from PIL import Image
    from database import db

    import cv2
    with _LOCK:
        conn = db._connect(db.db_path())
        try:
            if _recent_duplicate(conn, camera_id, ref["missing_person_id"], window_min):
                return None
            crop_pil = Image.fromarray(cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB))
            crop_rel = None
            try:
                from flask import current_app
                folder = current_app.config["UPLOAD_DETECTIONS"]
            except RuntimeError:
                from config import Config
                folder = Config.UPLOAD_DETECTIONS
            crop_rel = save_pil_image(crop_pil, folder, prefix=f"cam{camera_id}")
            x1, y1, x2, y2 = det["box"]
            cur = conn.execute(
                "INSERT INTO detections (camera_id, missing_person_id, matched_image_id, "
                " crop_path, box_x1, box_y1, box_x2, box_y2, detection_confidence, "
                " similarity_score, embedding_available, source, dedupe_key, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (camera_id, ref["missing_person_id"], ref["image_id"], crop_rel,
                 x1, y1, x2, y2, float(det["conf"]), float(score), 1,
                 "camera", f"cam{camera_id}:mp{ref['missing_person_id']}", ts, ts))
            conn.commit()
            det_id = cur.lastrowid
            # alert asynchronously so the camera worker is never blocked long
            threading.Thread(target=_notify_candidate, args=(det_id,), daemon=True).start()
            return det_id
        except Exception:
            logger.exception("persist candidate failed")
            return None
        finally:
            conn.close()


def _notify_candidate(detection_id):
    try:
        from modules.telegram_bot import notify_new_candidate
        notify_new_candidate(detection_id)
    except Exception:
        logger.warning("candidate notification failed", exc_info=True)


# ------------------------------------------------------- image embeddings
def embed_reference_image(image_id, pil_image):
    """Compute + persist embedding for a missing-person reference image.
    Returns True when stored."""
    if not feature_extractor.is_available():
        return False
    vec = feature_extractor.extract_embedding_from_pil(pil_image)
    if vec is None:
        return False
    from database import db
    from modules.utils import b64_embed
    model_name = "dinov2"
    db.execute(
        "INSERT INTO ai_embeddings (image_id, ref_type, model_name, vector, dim) "
        "VALUES (?,?,?,?,?)",
        (image_id, "reference", model_name, b64_embed(vec), int(vec.shape[0])))
    invalidate_reference_cache()
    return True


def embed_missing_person(person_id):
    """(Re)compute embeddings for all reference images of one case.
    Returns number stored."""
    from database import db
    from PIL import Image
    from modules.utils import abs_upload_path
    n = 0
    imgs = db.query("SELECT id, file_path FROM missing_person_images WHERE missing_person_id=?",
                    (person_id,))
    db.execute("DELETE FROM ai_embeddings WHERE image_id IN "
               "(SELECT id FROM missing_person_images WHERE missing_person_id=?)", (person_id,))
    for im in imgs:
        try:
            pil = Image.open(abs_upload_path(im["file_path"]))
            if embed_reference_image(im["id"], pil):
                n += 1
        except Exception:
            logger.exception("embed image %s failed", im["id"])
    invalidate_reference_cache()
    return n


# ------------------------------------------------------- AI status for UI
def ai_status():
    st = REGISTRY.status()
    st["reference_embeddings"] = len(load_references())
    st["matching_ready"] = (st["yolo_enabled"] and st["dino_enabled"]
                            and st["yolo_state"] == "loaded" and st["dino_state"] == "loaded"
                            and st["reference_embeddings"] > 0)
    return st


def match_uploaded_image(pil_image, top_k=5):
    """Match a single uploaded image (sighting triage) against references.
    Returns list of {missing_person_id, similarity, image_id} sorted desc."""
    if not feature_extractor.is_available():
        return []
    vec = feature_extractor.extract_embedding_from_pil(pil_image)
    if vec is None:
        return []
    refs = load_references()
    out = []
    for r, s in similarity.rank_matches(vec, refs, top_k):
        out.append({"missing_person_id": r["missing_person_id"],
                    "image_id": r["image_id"], "similarity": round(s, 4)})
    return out
