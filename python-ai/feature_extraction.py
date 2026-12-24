"""
FindTrack AI - visual feature extraction.

Primary extractor : DINOv2 (ViT-S/14 via torch.hub)  - accurate 384-d embeddings
Fallback extractor: OpenCV HOG on a resized grayscale patch - always available,
                    lower accuracy, used when DINOv2/torch is missing or fails.

The chosen method name is stored with every embedding so comparisons are only
made between vectors produced by the SAME method.
"""
import logging
import threading
from typing import List, Optional

import cv2
import numpy as np

from settings import settings

logger = logging.getLogger("findtrack.features")

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class FeatureExtractor:
    def __init__(self) -> None:
        self.method = "not-loaded"
        self.model = None
        self.device = "cpu"
        self.dim = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def load(self) -> bool:
        """Try DINOv2 first (if enabled), fall back to HOG."""
        with self._lock:
            if self.model is not None:
                return True
            if settings.dino_enable in ("auto", "on"):
                if self._try_load_dinov2():
                    return True
            return self._load_hog()

    def _try_load_dinov2(self) -> bool:
        try:
            import torch

            device = "cuda" if (settings.device in ("auto", "cuda") and torch.cuda.is_available()) else "cpu"
            if settings.dino_enable == "on" and device == "cpu":
                logger.warning("DINO_ENABLE=on but CUDA unavailable; DINOv2 will run on CPU (slower)")
            logger.info("Loading DINOv2 model '%s' via torch.hub on %s ...", settings.dino_model, device)
            model = torch.hub.load(
                "facebookresearch/dinov2", settings.dino_model, verbose=False
            )
            model.eval()
            model.to(device)
            self.model = model
            self.device = device
            self.method = settings.dino_model
            self.dim = int(getattr(model, "num_features", 384))
            logger.info("DINOv2 loaded (dim=%d, device=%s)", self.dim, device)
            return True
        except Exception as exc:
            logger.warning("DINOv2 unavailable (%s); falling back to HOG features", exc)
            self.model = None
            return False

    def _load_hog(self) -> bool:
        try:
            hog = cv2.HOGDescriptor(
                _winSize=(96, 96), _blockSize=(16, 16), _blockStride=(8, 8),
                _cellSize=(8, 8), _nbins=9,
            )
            self.model = hog
            self.device = "cpu"
            self.method = "hog_fallback"
            self.dim = len(hog.compute(np.zeros((96, 96, 3), dtype=np.uint8)))
            logger.info("HOG fallback feature extractor loaded (dim=%d)", self.dim)
            return True
        except Exception as exc:
            # OpenCV 5.x removed HOGDescriptor; use the pixel fallback so the
            # pipeline still works (clearly labelled, lower accuracy)
            logger.warning("HOG extractor unavailable (%s); using pixel fallback features", exc)
            self.model = "pixel"
            self.device = "cpu"
            self.method = "pixel_fallback"
            self.dim = 32 * 32
            logger.info("Pixel fallback feature extractor loaded (dim=%d)", self.dim)
            return True

    # ------------------------------------------------------------------
    @property
    def ready(self) -> bool:
        return self.model is not None

    # ------------------------------------------------------------------
    def _square_crop(self, img_bgr: np.ndarray, size: int = 224) -> np.ndarray:
        h, w = img_bgr.shape[:2]
        side = min(h, w)
        y0 = (h - side) // 2
        x0 = (w - side) // 2
        img = img_bgr[y0:y0 + side, x0:x0 + side]
        return cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)

    def extract(self, crop_bgr: np.ndarray) -> Optional[np.ndarray]:
        """Return one L2-normalised feature vector for a person crop, or None."""
        if not self.ready and not self.load():
            return None
        if crop_bgr is None or crop_bgr.size == 0:
            return None
        try:
            if self.method == "pixel_fallback":
                patch = cv2.resize(crop_bgr, (32, 32), interpolation=cv2.INTER_AREA)
                gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
                v = gray.flatten()
                v -= v.mean()
                norm = float(np.linalg.norm(v))
                return (v / norm) if norm > 0 else None
            if self.method == "hog_fallback":
                patch = cv2.resize(crop_bgr, (96, 96), interpolation=cv2.INTER_AREA)
                patch = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
                v = self.model.compute(patch).flatten().astype(np.float32)
                norm = float(np.linalg.norm(v))
                return (v / norm) if norm > 0 else None

            import torch

            rgb = cv2.cvtColor(self._square_crop(crop_bgr), cv2.COLOR_BGR2RGB)
            arr = (rgb.astype(np.float32) / 255.0 - IMAGENET_MEAN) / IMAGENET_STD
            tensor = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0).to(self.device)
            with torch.no_grad():
                out = self.model(tensor)
                if isinstance(out, tuple):
                    out = out[0]
                vec = out.mean(dim=1) if out.ndim == 3 else out  # mean over patch tokens
            vec = vec.squeeze(0).float().cpu().numpy()
            norm = float(np.linalg.norm(vec))
            return (vec / norm) if norm > 0 else None
        except Exception as exc:
            logger.error("Feature extraction failed (%s)", exc)
            return None

    def extract_batch(self, crops: List[np.ndarray]) -> List[Optional[np.ndarray]]:
        return [self.extract(c) for c in crops]


_extractor: FeatureExtractor | None = None
_extractor_lock = threading.Lock()


def get_extractor() -> FeatureExtractor:
    global _extractor
    with _extractor_lock:
        if _extractor is None:
            _extractor = FeatureExtractor()
        return _extractor


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two L2-normalised vectors, clamped to [0, 1]."""
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 0:
        return 0.0
    sim = float(np.dot(a, b) / denom)
    return max(0.0, min(1.0, sim))
