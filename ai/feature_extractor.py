"""Stage 2 - DINOv2 visual feature extraction.

Produces L2-normalized embeddings for reference photos and detected person
crops. If DINOv2 is unavailable the extractor reports unavailable and the
pipeline disables matching (never fabricates results).
"""
import logging

import numpy as np

from ai.model_loader import REGISTRY

logger = logging.getLogger("findtrack.ai")

_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def is_available():
    return REGISTRY.get_dino() is not None


def preprocess_bgr(img_bgr, size=224):
    """BGR ndarray -> normalized CHW float32 tensor (numpy)."""
    import cv2
    h, w = img_bgr.shape[:2]
    scale = 256 / min(h, w)
    img = cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    ch, cw = img.shape[:2]
    y0, x0 = max(0, (ch - size) // 2), max(0, (cw - size) // 2)
    img = img[y0:y0 + size, x0:x0 + size]
    if img.shape[0] != size or img.shape[1] != size:   # tiny image fallback
        img = cv2.resize(img_bgr, (size, size))
    rgb = img[:, :, ::-1].astype(np.float32) / 255.0
    rgb = (rgb - _IMAGENET_MEAN) / _IMAGENET_STD
    return np.transpose(rgb, (2, 0, 1))[None]          # 1xCxHxW


def extract_embedding(img_bgr):
    """Return L2-normalized float32 vector, or None if DINOv2 unavailable."""
    model = REGISTRY.get_dino()
    if model is None or img_bgr is None or img_bgr.size == 0:
        return None
    try:
        import torch
        x = torch.from_numpy(preprocess_bgr(img_bgr))
        with torch.no_grad():
            feats = model(x.to(REGISTRY.get_torch_device()))
        if isinstance(feats, dict):
            feats = feats.get("x_norm_clstoken", None)
            if feats is None:
                return None
        vec = feats.squeeze(0).float().cpu().numpy()
        norm = np.linalg.norm(vec)
        if norm < 1e-8:
            return None
        return (vec / norm).astype(np.float32)
    except Exception:
        logger.exception("DINOv2 embedding failed")
        return None


def extract_embedding_from_pil(pil_image):
    import numpy as np
    if pil_image is None:
        return None
    arr = np.array(pil_image.convert("RGB"))[:, :, ::-1]   # RGB->BGR
    return extract_embedding(arr)
