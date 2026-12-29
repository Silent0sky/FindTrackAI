"""
FindTrack AI - central configuration for the Python AI backend.
Reads C:\\FindTrackAI\\config\\.env (same file used by PHP and the Telegram bot).
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

# Project root = python-ai/..  (i.e. C:\FindTrackAI)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / "config" / ".env"

if load_dotenv is not None and ENV_FILE.exists():
    load_dotenv(ENV_FILE, override=False)


def _env(key: str, default: str) -> str:
    value = os.environ.get(key)
    return value if value not in (None, "") else default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key) or default)
    except (TypeError, ValueError):
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key) or default)
    except (TypeError, ValueError):
        return default


class Settings:
    """All tunable values in one place. Nothing is hard-coded in the pipeline."""

    def __init__(self) -> None:
        # --- Service ---
        self.api_key = _env("AI_API_KEY", "")
        self.host = _env("AI_HOST", "127.0.0.1")
        self.port = _env_int("AI_PORT", 8001)
        self.log_level = _env("LOG_LEVEL", "INFO")

        # --- Paths ---
        self.project_root = PROJECT_ROOT
        self.models_dir = PROJECT_ROOT / "models"
        self.storage_dir = PROJECT_ROOT / "storage"
        self.private_dir = self.storage_dir / "private"
        self.crops_dir = self.private_dir / "ai_crops"
        self.index_dir = self.private_dir / "ai_index"
        self.jobs_tmp_dir = self.storage_dir / "temporary" / "jobs"
        self.uploads_tmp_dir = self.storage_dir / "temporary" / "uploads"

        # --- AI device / models ---
        self.device = _env("AI_DEVICE", "auto")          # auto | cuda | cpu
        self.yolo_weights = _env("YOLO_WEIGHTS", "models/yolo/yolov8n.pt")
        self.yolo_conf = _env_float("YOLO_CONF", 0.35)
        self.yolo_imgsz = _env_int("YOLO_IMGSZ", 640)
        self.dino_model = _env("DINO_MODEL", "dinov2_vits14")
        self.dino_enable = _env("DINO_ENABLE", "auto")   # auto | on | off
        self.similarity_threshold = _env_float("SIMILARITY_THRESHOLD", 0.55)

        # --- Limits (prevent runaway resource usage) ---
        self.max_image_mb = _env_int("MAX_IMAGE_MB", 15)
        self.max_video_mb = _env_int("MAX_VIDEO_MB", 200)
        self.max_video_seconds = _env_int("MAX_VIDEO_SECONDS", 120)
        self.frame_interval_seconds = _env_float("FRAME_INTERVAL_SECONDS", 2.0)
        self.max_frames = _env_int("MAX_FRAMES", 150)
        self.max_workers = _env_int("MAX_WORKERS", 1)

        # --- Optional torch-hub cache for DINOv2 ---
        os.environ.setdefault("TORCH_HOME", str(self.models_dir / "dinov2" / "torch_hub"))
        # Keep ultralytics config out of the project source tree
        os.environ.setdefault(
            "YOLO_CONFIG_DIR", str(self.storage_dir / "temporary" / "ultralytics_config")
        )

    def resolve_yolo_weights(self) -> Path:
        p = Path(self.yolo_weights)
        if not p.is_absolute():
            p = self.project_root / p
        return p

    def ensure_directories(self) -> None:
        for d in (
            self.private_dir, self.crops_dir, self.index_dir,
            self.jobs_tmp_dir, self.uploads_tmp_dir,
            self.storage_dir / "logs",
            Path(os.environ.get("YOLO_CONFIG_DIR", self.jobs_tmp_dir)),
        ):
            d.mkdir(parents=True, exist_ok=True)

    def storage_writable(self) -> bool:
        try:
            probe = self.jobs_tmp_dir / ".write_probe"
            probe.write_text("ok")
            probe.unlink()
            return True
        except OSError:
            return False


settings = Settings()
