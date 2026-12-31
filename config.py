"""FindTrack AI - configuration.

Secrets come from environment variables / .env file (see .env.example).
Defaults are safe for local development only.
"""
import os
from datetime import timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")


def _load_dotenv():
    """Minimal .env loader (no external dependency)."""
    env_file = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(env_file):
        return
    with open(env_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


_load_dotenv()


class Config:
    SECRET_KEY = os.environ.get("FINDTRACK_SECRET_KEY",
                                "dev-only-change-me-" + BASE_DIR[-8:])
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024          # 16 MB upload cap
    JSON_SORT_KEYS = False

    DATABASE_PATH = os.environ.get(
        "FINDTRACK_DB", os.path.join(BASE_DIR, "database", "findtrack.db"))

    # Session hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_COOKIE_SECURE = os.environ.get("FINDTRACK_HTTPS", "0") == "1"

    # Uploads
    UPLOAD_ROOT = os.path.join(BASE_DIR, "uploads")
    UPLOAD_MISSING = os.path.join(UPLOAD_ROOT, "missing_persons")
    UPLOAD_DETECTIONS = os.path.join(UPLOAD_ROOT, "detections")
    UPLOAD_SIGHTINGS = os.path.join(UPLOAD_ROOT, "sightings")
    ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    MAX_IMAGE_MB = 10

    # AI
    YOLO_WEIGHTS = os.environ.get("FINDTRACK_YOLO_WEIGHTS",
                                  os.path.join(BASE_DIR, "models", "yolov8n.pt"))
    DINO_WEIGHTS = os.environ.get("FINDTRACK_DINO_WEIGHTS",
                                  os.path.join(BASE_DIR, "models", "dinov2_vits14_pretrain.pth"))
    DINO_MODEL_NAME = os.environ.get("FINDTRACK_DINO_MODEL", "dinov2_vits14")
    AI_DEVICE = os.environ.get("FINDTRACK_AI_DEVICE", "auto")   # auto|cpu|cuda
    MIN_PERSON_BOX_AREA = float(os.environ.get("FINDTRACK_MIN_BOX_AREA", "2500"))
    RENDER_EXTERNAL_URL = os.environ.get("RENDER_EXTERNAL_URL", "")
    RENDER_DEMO_URL = os.environ.get(
        "FINDTRACK_RENDER_DEMO_URL", "https://findtrack-ai.onrender.com")

    # Matching / dedupe
    MATCH_THRESHOLD = float(os.environ.get("FINDTRACK_MATCH_THRESHOLD", "0.55"))
    MATCH_ALERT_THRESHOLD = float(os.environ.get("FINDTRACK_ALERT_THRESHOLD", "0.62"))
    DEDUPE_WINDOW_MIN = int(os.environ.get("FINDTRACK_DEDUPE_WINDOW_MIN", "30"))
    AI_SAMPLE_INTERVAL = float(os.environ.get("FINDTRACK_AI_SAMPLE_INTERVAL", "1.5"))  # seconds between AI frames
    MJPEG_FPS_TARGET = int(os.environ.get("FINDTRACK_MJPEG_FPS", "12"))
    MAX_CONCURRENT_CAMERAS = int(os.environ.get("FINDTRACK_MAX_CAMERAS", "9"))

    # Telegram
    TELEGRAM_BOT_TOKEN = os.environ.get("FINDTRACK_TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_INVESTIGATOR_CHAT_ID = os.environ.get("FINDTRACK_TELEGRAM_INVESTIGATOR_CHAT_ID", "")
    TELEGRAM_CHANNEL_ID = os.environ.get("FINDTRACK_TELEGRAM_CHANNEL_ID", "")
    TELEGRAM_CHANNEL_USERNAME = os.environ.get("FINDTRACK_TELEGRAM_CHANNEL_USERNAME", "")
    TELEGRAM_PUBLIC_APP_URL = os.environ.get("FINDTRACK_TELEGRAM_PUBLIC_APP_URL", "")
    TELEGRAM_BASE_URL = os.environ.get("FINDTRACK_TELEGRAM_BASE_URL", "")
    TELEGRAM_CHANNEL_PUBLISH_ENABLED = os.environ.get(
        "FINDTRACK_TELEGRAM_CHANNEL_PUBLISH_ENABLED", "")
    TELEGRAM_NOTIFY_CANDIDATE = os.environ.get("FINDTRACK_TELEGRAM_NOTIFY_CANDIDATE", "")
    TELEGRAM_NOTIFY_SIGHTING = os.environ.get("FINDTRACK_TELEGRAM_NOTIFY_SIGHTING", "")
    TELEGRAM_NOTIFY_FAMILY_CASE = os.environ.get("FINDTRACK_TELEGRAM_NOTIFY_FAMILY_CASE", "")
    TELEGRAM_NOTIFY_STATUS = os.environ.get("FINDTRACK_TELEGRAM_NOTIFY_STATUS", "")
    TELEGRAM_NOTIFY_STATUS_FAMILY = os.environ.get("FINDTRACK_TELEGRAM_NOTIFY_STATUS_FAMILY", "")
    TELEGRAM_NOTIFY_CAMERA_FAILURE = os.environ.get(
        "FINDTRACK_TELEGRAM_NOTIFY_CAMERA_FAILURE", "")

    # Security
    CAMERA_CRED_KEY = os.environ.get("FINDTRACK_CRED_KEY", "")  # Fernet key; generated if empty
    LOGIN_RATE_LIMIT = int(os.environ.get("FINDTRACK_LOGIN_RATE_LIMIT", "5"))      # attempts
    LOGIN_RATE_WINDOW_MIN = int(os.environ.get("FINDTRACK_LOGIN_RATE_WINDOW_MIN", "10"))
    LOGIN_LOCKOUT_MIN = int(os.environ.get("FINDTRACK_LOGIN_LOCKOUT_MIN", "15"))
    DEVICE_SESSION_HOURS = int(os.environ.get("FINDTRACK_DEVICE_SESSION_HOURS", "24"))

    # Detection evidence retention (days, 0 = keep forever)
    DETECTION_RETENTION_DAYS = int(os.environ.get("FINDTRACK_RETENTION_DAYS", "30"))

    @staticmethod
    def ensure_dirs():
        c = Config
        for d in (INSTANCE_DIR, c.UPLOAD_MISSING, c.UPLOAD_DETECTIONS,
                  c.UPLOAD_SIGHTINGS, os.path.join(BASE_DIR, "logs"),
                  os.path.join(BASE_DIR, "models")):
            os.makedirs(d, exist_ok=True)
