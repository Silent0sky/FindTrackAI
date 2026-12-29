"""Test suite: MODEL LOADING (YOLO + DINOv2)

Attempts to load the real YOLO and DINOv2 models exactly like the shipped
detection.py / feature_extraction.py do. Requires on the machine running the
test:
    - torch + ultralytics installed
    - YOLO weights at models/yolo/yolov8n.pt (downloaded by install.bat)
    - DINOv2 via torch.hub (needs internet on first load)

When those prerequisites are absent the suite reports BLOCKED with the exact
missing prerequisite - it never fabricates a "loaded" state.

Usage:  python tests\\python\\model_loading_test.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python-ai"))
from result import TestRecorder, module_available, project_root  # noqa: E402


def main() -> int:
    t = TestRecorder("python-model-loading")
    root = project_root()

    if not module_available("torch"):
        t.blocked("YOLO model loading", "torch not installed here (weights + venv live on the deployment PC)")
        t.blocked("DINOv2 model loading", "torch not installed here")
        return t.finish()

    # YOLO
    weights = root / "models" / "yolo" / "yolov8n.pt"
    if not weights.is_file():
        # allow the standard ultralytics cache location too
        t.blocked("YOLO model loading", f"weights not found at {weights.relative_to(root).as_posix()} "
                                        "(run scripts\\install.bat, which downloads yolov8n.pt)")
    else:
        try:
            from detection import get_detector  # shipped module

            det = get_detector()
            ok = det.load()
            if ok and det.ready:
                t.passed(f"YOLO loads on device={det.device_name}")
                import numpy as np

                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                boxes = det.detect_persons(frame)
                t.passed(f"YOLO inference runs ({len(boxes)} persons on a blank frame)")
            else:
                t.failed("YOLO model loading", "detector.load() returned False (see storage/logs/ai.log)")
        except Exception as exc:
            t.failed("YOLO model loading", f"{type(exc).__name__}: {exc}")

    # DINOv2
    try:
        from feature_extraction import get_extractor  # shipped module

        ex = get_extractor()
        ok = ex.load()
        if ok and ex.ready:
            t.passed(f"feature extractor loads ({ex.method}, dim={ex.dim})")
            if ex.method == "dinov2_vits14":
                t.passed("DINOv2 ViT-S/14 loaded via torch.hub")
            else:
                t.not_tested("DINOv2 loading", f"extractor fell back to {ex.method} (torch.hub unavailable/offline)")
        else:
            t.failed("feature extractor loading", "extractor.load() returned False")
    except Exception as exc:
        t.failed("feature extractor loading", f"{type(exc).__name__}: {exc}")
    return t.finish()


if __name__ == "__main__":
    sys.exit(main())
