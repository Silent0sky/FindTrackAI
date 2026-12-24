"""
FindTrack AI - person detection using YOLO (ultralytics).

- Model is loaded ONCE (singleton) on first use, then reused for every job.
- Device selection: CUDA if available, otherwise CPU (configurable via AI_DEVICE).
- If GPU inference fails at runtime the detector automatically retries on CPU.
"""
import logging
import threading
from typing import List, Tuple

import numpy as np

from settings import settings

logger = logging.getLogger("findtrack.detection")

# COCO class id for "person"
PERSON_CLASS_ID = 0


class PersonDetector:
    """Thin wrapper around ultralytics YOLO with device fallback."""

    def __init__(self) -> None:
        self.model = None
        self.device_name = "not-loaded"
        self.backend = "none"
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def load(self) -> bool:
        """Load the YOLO model once. Returns True on success."""
        with self._lock:
            if self.model is not None:
                return True
            try:
                from ultralytics import YOLO  # heavy import, done lazily
                import torch

                weights = str(settings.resolve_yolo_weights())
                logger.info("Loading YOLO weights from %s", weights)
                self.model = YOLO(weights)

                wanted = settings.device
                if wanted == "cuda" and not torch.cuda.is_available():
                    logger.warning("AI_DEVICE=cuda requested but CUDA is unavailable; using CPU")
                    wanted = "cpu"
                if wanted == "auto":
                    wanted = "cuda" if torch.cuda.is_available() else "cpu"

                try:
                    self.model.to(wanted)
                    self.device_name = wanted
                except Exception as exc:  # GPU placement failed -> CPU fallback
                    logger.warning("Could not place YOLO on %s (%s); falling back to CPU", wanted, exc)
                    self.model.to("cpu")
                    self.device_name = "cpu"
                self.backend = "ultralytics-yolo"
                logger.info("YOLO loaded on device=%s", self.device_name)
                return True
            except Exception as exc:
                logger.exception("YOLO load failed: %s", exc)
                self.model = None
                self.device_name = "load-failed"
                return False

    # ------------------------------------------------------------------
    @property
    def ready(self) -> bool:
        return self.model is not None

    # ------------------------------------------------------------------
    def detect_persons(self, frame_bgr: np.ndarray) -> List[Tuple[int, int, int, int, float]]:
        """
        Run person detection on one BGR image.
        Returns a list of (x1, y1, x2, y2, confidence) tuples.
        Raises RuntimeError when inference fails on both devices.
        """
        if not self.ready and not self.load():
            raise RuntimeError("YOLO model is not available (load failed earlier)")

        results = None
        try:
            results = self.model.predict(
                source=frame_bgr,
                conf=settings.yolo_conf,
                imgsz=settings.yolo_imgsz,
                classes=[PERSON_CLASS_ID],
                verbose=False,
                device=self.device_name if self.device_name in ("cpu", "cuda", "cuda:0") else None,
            )
        except Exception as exc:
            if self.device_name != "cpu":
                logger.warning("GPU inference failed (%s); retrying on CPU", exc)
                self.model.to("cpu")
                self.device_name = "cpu"
                results = self.model.predict(
                    source=frame_bgr,
                    conf=settings.yolo_conf,
                    imgsz=settings.yolo_imgsz,
                    classes=[PERSON_CLASS_ID],
                    verbose=False,
                )
            else:
                raise RuntimeError(f"CPU inference failed: {exc}") from exc

        boxes_out: List[Tuple[int, int, int, int, float]] = []
        if results:
            r = results[0]
            names = r.names if hasattr(r, "names") else {}
            for box in r.boxes:
                cls_id = int(box.cls[0]) if box.cls is not None else -1
                label = names.get(cls_id, "")
                if label != "person" and cls_id != PERSON_CLASS_ID:
                    continue
                x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
                conf = float(box.conf[0]) if box.conf is not None else 0.0
                h, w = frame_bgr.shape[:2]
                x1 = max(0, min(int(x1), w - 1))
                x2 = max(x1 + 1, min(int(x2), w))
                y1 = max(0, min(int(y1), h - 1))
                y2 = max(y1 + 1, min(int(y2), h))
                boxes_out.append((x1, y1, x2, y2, conf))

        # Free GPU memory after every frame so long videos cannot exhaust VRAM
        try:
            import torch

            if torch.cuda.is_available() and self.device_name != "cpu":
                torch.cuda.empty_cache()
        except Exception:
            pass

        return boxes_out


_detector: PersonDetector | None = None
_detector_lock = threading.Lock()


def get_detector() -> PersonDetector:
    global _detector
    with _detector_lock:
        if _detector is None:
            _detector = PersonDetector()
        return _detector
