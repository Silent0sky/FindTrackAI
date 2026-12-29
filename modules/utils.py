"""Shared helpers: image validation/saving, credential encryption, codes, audit log."""
import base64
import hashlib
import io
import os
import secrets
import string
from datetime import datetime, timezone

from flask import current_app, request, session
from werkzeug.utils import secure_filename

from PIL import Image, ImageOps

from database import db


# --------------------------------------------------------------------- time
def utcnow_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def fmt_dt(value):
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%d %b %Y, %H:%M")
    except (ValueError, TypeError):
        return str(value)


# --------------------------------------------------------------------- images
def _pil_verify(raw_bytes):
    """Deep-validate an image and return normalized PIL image or None."""
    try:
        im = Image.open(io.BytesIO(raw_bytes))
        im = ImageOps.exif_transpose(im)
        im.load()
        if im.width < 60 or im.height < 60:
            return None
        if im.width * im.height > 30_000_000:   # 30 MP guard
            return None
        return im.convert("RGB")
    except Exception:
        return None


def save_uploaded_image(file_storage, folder, max_mb=10):
    """Validate + save an uploaded image. Returns relative path or raises ValueError."""
    if file_storage is None or not file_storage.filename:
        raise ValueError("No file provided.")
    filename = secure_filename(file_storage.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in current_app.config["ALLOWED_IMAGE_EXT"]:
        raise ValueError("Unsupported file type. Allowed: jpg, jpeg, png, webp, bmp.")
    raw = file_storage.read()
    if len(raw) > max_mb * 1024 * 1024:
        raise ValueError(f"File larger than {max_mb} MB.")
    if len(raw) < 512:
        raise ValueError("File is not a valid image.")
    im = _pil_verify(raw)
    if im is None:
        raise ValueError("File content is not a valid/decodable image.")
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    os.makedirs(folder, exist_ok=True)
    token = secrets.token_hex(8)
    out_name = f"{day}_{token}.jpg"
    full = os.path.join(folder, out_name)
    im.save(full, "JPEG", quality=88)
    rel = os.path.relpath(full, current_app.config["UPLOAD_ROOT"]).replace("\\", "/")
    return rel, im


def save_pil_image(im, folder, prefix="img"):
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    os.makedirs(folder, exist_ok=True)
    name = f"{day}_{prefix}_{secrets.token_hex(6)}.jpg"
    full = os.path.join(folder, name)
    im.save(full, "JPEG", quality=85)
    return os.path.relpath(full, current_app.config["UPLOAD_ROOT"]).replace("\\", "/")


def abs_upload_path(rel_path):
    return os.path.join(current_app.config["UPLOAD_ROOT"], rel_path)


def delete_upload(rel_path):
    if not rel_path:
        return
    full = abs_upload_path(rel_path)
    try:
        if os.path.isfile(full):
            os.remove(full)
    except OSError:
        pass


# --------------------------------------------------------------------- crypto
def _cred_key():
    from cryptography.fernet import Fernet
    key = current_app.config.get("CAMERA_CRED_KEY")
    key_file = os.path.join(BASE_DIR_KNOWN, "instance", "cred.key")
    if not key:
        os.makedirs(os.path.dirname(key_file), exist_ok=True)
        if os.path.exists(key_file):
            with open(key_file, "rb") as f:
                key = f.read().decode()
        else:
            key = Fernet.generate_key().decode()
            with open(key_file, "w", encoding="utf-8") as f:
                f.write(key)
        current_app.config["CAMERA_CRED_KEY"] = key
    return key.encode()


BASE_DIR_KNOWN = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def encrypt_secret(plain):
    if not plain:
        return ""
    from cryptography.fernet import Fernet
    return Fernet(_cred_key()).encrypt(plain.encode()).decode()


def decrypt_secret(cipher):
    if not cipher:
        return ""
    try:
        from cryptography.fernet import Fernet
        return Fernet(_cred_key()).decrypt(cipher.encode()).decode()
    except Exception:
        return ""


# --------------------------------------------------------------------- codes
def gen_code(prefix):
    year = datetime.now(timezone.utc).year
    tbl = "missing_persons" if prefix == "MP" else "sightings"
    col = "case_code" if prefix == "MP" else "ticket_code"
    row = db.query(f"SELECT COUNT(*) AS n FROM {tbl} WHERE {col} LIKE ?", (f"{prefix}-{year}-%",), one=True)
    return f"{prefix}-{year}-{(row['n'] or 0) + 1:04d}"


def gen_token(nbytes=24):
    return secrets.token_urlsafe(nbytes)


# --------------------------------------------------------------------- audit
def log_activity(action, entity_type="", entity_id=None, detail=""):
    try:
        user_id = session.get("user_id")
        db.execute(
            "INSERT INTO activity_logs (user_id, action, entity_type, entity_id, detail, ip_address) "
            "VALUES (?,?,?,?,?,?)",
            (user_id, action, entity_type, entity_id, detail[:400],
             request.remote_addr if request else ""))
    except Exception:
        current_app.logger.warning("activity log failed", exc_info=True)


def camera_status_log(camera_id, event_type, message=""):
    try:
        db.execute(
            "INSERT INTO camera_status_logs (camera_id, event_type, message) VALUES (?,?,?)",
            (camera_id, event_type, message[:400]))
    except Exception:
        pass


# --------------------------------------------------------------------- misc
def hash_frame_pixels(jpeg_bytes):
    """Cheap perceptual-ish hash of a JPEG frame for dedupe heuristics."""
    return hashlib.sha1(jpeg_bytes[:64 * 1024]).hexdigest()[:16]


def pass_gen():
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(12))


def b64_embed(vec):
    import numpy as np
    return base64.b64encode(np.asarray(vec, dtype=np.float32).tobytes()).decode()


def un_b64_embed(text):
    import numpy as np
    return np.frombuffer(base64.b64decode(text), dtype=np.float32)
