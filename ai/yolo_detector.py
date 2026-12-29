"""Stage 1 - YOLO person detection.

Detects all persons in a BGR frame, returns boxes + confidence, filters
tiny/invalid detections. Detection confidence is reported separately from
visual similarity and is never mixed with it.
"""
import logging

import numpy as np

from ai.model_loader import REGISTRY

logger = logging.getLogger("findtrack.ai")

PERSON_CLASS_ID = 0
MIN_CONF = 0.35


def detect_persons(frame_bgr, conf=MIN_CONF):
    """Return list of dicts: {box:(x1,y1,x2,y2), conf:float} or [] if model unavailable."""
    model = REGISTRY.get_yolo()
    if model is None or frame_bgr is None or frame_bgr.size == 0:
        return []
    try:
        results = model.predict(
            frame_bgr[:, :, ::-1],           # BGR->RGB
            conf=conf,
            classes=[PERSON_CLASS_ID],
            verbose=False,
            device=REGISTRY.get_torch_device(),
            imgsz=480,
        )
    except Exception:
        logger.exception("YOLO inference failed")
        return []
    out = []
    h, w = frame_bgr.shape[:2]
    for r in results:
        if r.boxes is None:
            continue
        for xyxy, cf in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()):
            x1, y1, x2, y2 = [float(v) for v in xyxy]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w - 1, x2), min(h - 1, y2)
            if x2 - x1 < 8 or y2 - y1 < 8:
                continue
            out.append({"box": (x1, y1, x2, y2), "conf": float(cf)})
    return out


def filter_boxes(dets, min_area=None):
    """Drop extremely small detections (likely false positives far away)."""
    if min_area is None:
        try:
            from flask import current_app
            min_area = current_app.config["MIN_PERSON_BOX_AREA"]
        except RuntimeError:
            min_area = 2500.0
    keep = []
    for d in dets:
        x1, y1, x2, y2 = d["box"]
        if (x2 - x1) * (y2 - y1) >= min_area:
            keep.append(d)
    return keep


def crop_person(frame_bgr, box, min_size=96):
    """Extract a person crop as BGR ndarray, upscaled if small."""
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    h, w = frame_bgr.shape[:2]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)
    if x2 - x1 < 10 or y2 - y1 < 10:
        return None
    crop = frame_bgr[y1:y2, x1:x2].copy()
    ch, cw = crop.shape[:2]
    scale = max(1.0, min_size / max(ch, cw))
    if scale > 1.0:
        crop = cv2_resize(crop, factor=scale)
    return crop


def cv2_resize(img, factor):
    import cv2
    return cv2.resize(img, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)


def annotate_frame(frame_bgr, detections, candidates=None):
    """Draw real YOLO boxes on the frame. Candidates get a highlighted box.
    Never draws boxes that were not produced by actual detection."""
    import cv2
    out = frame_bgr.copy()
    candidates = candidates or {}
    for i, d in enumerate(detections):
        x1, y1, x2, y2 = [int(v) for v in d["box"]]
        cand = candidates.get(i)
        if cand:
            color, label = (0, 90, 255), f"POSSIBLE MATCH {cand['similarity']:.2f}"
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        else:
            color, label = (60, 180, 75), f"person {d['conf']:.0%}"
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 1)
        cv2.putText(out, label, (x1, max(14, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)
    return out
