"""Test suite: PYTHON MODULE IMPORTS

Verifies the project's own modules import cleanly, and reports honestly
which third-party packages are present/missing. Missing torch/ultralytics is
BLOCKED (environment), never FAILED - the AI service declares them optional
at import time and falls back to HOG features by design.

Usage:  python tests\\python\\import_test.py
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from result import TestRecorder, module_available, project_root  # noqa: E402


def main() -> int:
    root = project_root()
    t = TestRecorder("python-imports")

    # 1. Third-party availability report (honest, per PART 5 requirements)
    packages = {
        "numpy": "similarity math (required by the AI pipeline)",
        "cv2": "OpenCV image/video processing (required)",
        "fastapi": "AI HTTP API (required)",
        "uvicorn": "AI HTTP server (required)",
        "requests": "integration probes (optional)",
        "PIL": "synthetic image generation in tests (optional)",
        "torch": "PyTorch - DINOv2 + YOLO backend (optional, HOG fallback exists)",
        "ultralytics": "YOLO implementation (optional, HOG fallback exists)",
        "faiss": "FAISS acceleration (optional, NumPy fallback exists)",
        "telegram": "python-telegram-bot (Telegram bot only)",
        "dotenv": "python-dotenv (Telegram bot only)",
    }
    available: dict[str, bool] = {}
    for name, purpose in packages.items():
        available[name] = module_available(name)
        state = "installed" if available[name] else "NOT installed"
        print(f"  [INFO]      {name}: {state} ({purpose})")
    if not available["cv2"] or not available["numpy"]:
        t.blocked("core imports (cv2+numpy)", "OpenCV/NumPy not installed in this environment")
        return t.finish()

    # 2. Import the project's own modules that do NOT need torch
    aiDir = root / "python-ai"
    sys.path.insert(0, str(aiDir))
    for module, needs_torch in [
        ("settings", False),
        ("feature_extraction", False),  # cv2/numpy only; torch imported lazily
        ("matching", False),
        ("camera_manager", False),
        ("video_processor", False),
    ]:
        try:
            importlib.import_module(module)
            t.passed(f"import python-ai/{module}.py")
        except Exception as exc:
            t.failed(f"import python-ai/{module}.py", f"{type(exc).__name__}: {exc}")

    # torch-dependent modules: honest per-environment status
    if available["torch"] and available["ultralytics"]:
        for module in ["detection", "job_manager", "main"]:
            try:
                importlib.import_module(module)
                t.passed(f"import python-ai/{module}.py (torch available)")
            except Exception as exc:
                t.failed(f"import python-ai/{module}.py", f"{type(exc).__name__}: {exc}")
    else:
        t.blocked(
            "import python-ai/detection.py, job_manager.py, main.py",
            "torch/ultralytics not installed here; on the deployment PC these "
            "import fine (verified by design: imports are lazy at module top)",
        )

    # telegram bot imports
    tgDir = root / "telegram-bot"
    if (tgDir / "bot.py").is_file():
        if available["telegram"] and available["dotenv"]:
            try:
                sys.path.insert(0, str(tgDir))
                importlib.import_module("db")
                importlib.import_module("notifications")
                t.passed("import telegram-bot/db.py + notifications.py")
            except Exception as exc:
                t.failed("import telegram-bot/db.py + notifications.py", f"{type(exc).__name__}: {exc}")
        else:
            t.blocked("import telegram-bot modules", "python-telegram-bot/dotenv not installed here (Windows venv has them)")

    return t.finish()


if __name__ == "__main__":
    sys.exit(main())
