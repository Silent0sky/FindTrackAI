"""
FindTrack AI - FastAPI service entry point.

Run (from C:\\FindTrackAI\\python-ai, with the project venv active):
    python -m uvicorn main:app --host 127.0.0.1 --port 8001

Exposed only on loopback. The PHP portal reaches it either directly
(server-side cURL, keeps the API key off the browser) or through the
same-origin Apache reverse proxy at /ai/.

Endpoints:
    GET  /health                     service + model + device status (no key)
    POST /detect-person              YOLO person detection on one image
    POST /process-image              queued image pipeline -> job_id
    POST /process-video              queued video pipeline -> job_id
    POST /compare-candidate          synchronous similarity comparison
    GET  /job-status/{job_id}        poll a queued job
    POST /index-reference            register a case reference embedding
    POST /camera-heartbeat           browser capture session heartbeat
    GET  /camera-status              capture session registry

Auth: every endpoint except /health requires header  X-API-Key: <AI_API_KEY>
"""
import hmac
import logging
import shutil
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

import matching
from camera_manager import get_registry
from detection import get_detector
from feature_extraction import get_extractor
from job_manager import index_reference_image, manager, run_process_image, run_process_video
from settings import settings

# ---------------------------------------------------------------------------
# Logging to console + storage/logs/ai.log
# ---------------------------------------------------------------------------
settings.ensure_directories()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler(settings.storage_dir / "logs" / "ai.log", encoding="utf-8")],
)
logger = logging.getLogger("findtrack.main")

STARTED_AT = time.time()
APP_VERSION = "1.0.0"

app = FastAPI(title="FindTrack AI Service", version=APP_VERSION, docs_url=None, redoc_url=None)

# ---------------------------------------------------------------------------
# API key auth + simple rate limiting
# ---------------------------------------------------------------------------
MAX_REQUESTS_PER_MINUTE = 90
_rate_lock = threading.Lock()
_rate_buckets: dict = defaultdict(deque)


def _rate_limit(request: Request) -> None:
    ip = request.client.host if request.client else "?"
    now = time.time()
    with _rate_lock:
        bucket = _rate_buckets[ip]
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= MAX_REQUESTS_PER_MINUTE:
            raise HTTPException(status_code=429, detail="Rate limit exceeded; slow down and retry shortly")
        bucket.append(now)


def require_api_key(request: Request) -> None:
    """Compare in constant time; never leak whether the key matched partially."""
    supplied = request.headers.get("X-API-Key", "")
    if not settings.api_key or "CHANGE_ME" in settings.api_key:
        raise HTTPException(status_code=503, detail="AI_API_KEY is not configured in config/.env")
    if not supplied or not hmac.compare_digest(supplied, settings.api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header")


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.method == "POST":
        try:
            _rate_limit(request)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    return await call_next(request)


# ---------------------------------------------------------------------------
# Upload validation helpers
# ---------------------------------------------------------------------------
IMAGE_MIME = {"image/jpeg", "image/png", "image/webp"}
VIDEO_MIME = {"video/mp4", "video/webm", "video/quicktime"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v", ".avi"}


def _validate_upload(file: UploadFile, kind: str) -> int:
    """Check declared size/mime/extension BEFORE reading the body.
    Returns the allowed max size in bytes."""
    if kind == "image":
        max_bytes = settings.max_image_mb * 1024 * 1024
        allowed_mime, allowed_ext = IMAGE_MIME, IMAGE_EXT
    else:
        max_bytes = settings.max_video_mb * 1024 * 1024
        allowed_mime, allowed_ext = VIDEO_MIME, VIDEO_EXT

    declared = file.size if file.size else 0
    if declared and declared > max_bytes:
        raise HTTPException(status_code=413, detail=f"File too large (limit {max_bytes // (1024 * 1024)} MB)")
    ext = Path(file.filename or "").suffix.lower()
    if ext and ext not in allowed_ext:
        raise HTTPException(status_code=415, detail=f"Unsupported file extension '{ext}'")
    if file.content_type and file.content_type.split(";")[0].strip() not in allowed_mime:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported content type '{file.content_type}' (allowed: {', '.join(sorted(allowed_mime))})",
        )
    return max_bytes


def _save_upload_to_temp(file: UploadFile, max_bytes: int, kind: str) -> Path:
    """Stream to storage/temporary/uploads with a hard byte cap (never trust Content-Length)."""
    dest = settings.uploads_tmp_dir / f"{uuid.uuid4().hex}_{Path(file.filename or 'upload').name[:80]}"
    dest = dest.with_suffix(dest.suffix.lower() or (".jpg" if kind == "image" else ".mp4"))
    written = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(status_code=413, detail=f"File exceeds the {max_bytes // (1024 * 1024)} MB limit")
                out.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not store upload: {exc}") from exc
    if written == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Empty upload")
    logger.info("Upload stored: %s (%.2f MB)", dest.name, written / (1024 * 1024))
    return dest


def _require_ready_models() -> None:
    detector = get_detector()
    extractor = get_extractor()
    if not detector.ready or not extractor.ready:
        raise HTTPException(
            status_code=503,
            detail="AI models are still loading or failed to load. See /health and storage/logs/ai.log.",
        )


# ---------------------------------------------------------------------------
# Startup: warm the models in a background thread (loaded once, reused)
# ---------------------------------------------------------------------------
@app.on_event("startup")
def startup() -> None:
    settings.ensure_directories()
    get_registry().load_snapshot()
    manager.start()

    def warm() -> None:
        ok1 = get_detector().load()
        ok2 = get_extractor().load()
        logger.info("Warmup done: yolo=%s features=%s(%s)", ok1, get_extractor().method,
                    "ready" if ok2 else "failed")

    threading.Thread(target=warm, name="findtrack-warmup", daemon=True).start()


# ---------------------------------------------------------------------------
# GET /health  (no API key: harmless status read, needed by PHP health page)
# ---------------------------------------------------------------------------
@app.get("/health")
def health() -> dict:
    detector = get_detector()
    extractor = get_extractor()
    # torch import is resilient: a partial install (e.g. ultralytics missing)
    # must degrade the health report, never crash the status endpoint that
    # the PHP health page and start.bat rely on.
    try:
        import torch

        torch_ok = True
        cuda = torch.cuda.is_available()
        gpu_name = torch.cuda.get_device_name(0) if cuda else None
    except ImportError:
        torch_ok = False
        cuda = False
        gpu_name = None
    return {
        "ok": True,
        "service": "FindTrack AI",
        "version": APP_VERSION,
        "uptime_seconds": int(time.time() - STARTED_AT),
        "device": {
            "configured": settings.device,
            "torch_installed": torch_ok,
            "cuda_available": cuda,
            "gpu_name": gpu_name,
            "detector_device": detector.device_name,
            "feature_device": extractor.device,
        },
        "models": {
            "yolo": {"ready": detector.ready, "device": detector.device_name},
            "features": {"ready": extractor.ready, "method": extractor.method},
        },
        "queue": manager.queue_depth(),
        "storage_writable": settings.storage_writable(),
        "limits": {
            "max_image_mb": settings.max_image_mb,
            "max_video_mb": settings.max_video_mb,
            "max_video_seconds": settings.max_video_seconds,
            "frame_interval_seconds": settings.frame_interval_seconds,
            "max_frames": settings.max_frames,
        },
        "disclaimer": "All candidate matches are PENDING HUMAN VERIFICATION. "
                      "Similarity scores are not identity probabilities.",
    }


# ---------------------------------------------------------------------------
# POST /detect-person  (single image, synchronous, no matching)
# ---------------------------------------------------------------------------
@app.post("/detect-person", dependencies=[Depends(require_api_key)])
async def detect_person(request: Request, file: UploadFile = File(...)) -> dict:
    _require_ready_models()
    max_bytes = _validate_upload(file, "image")
    tmp = _save_upload_to_temp(file, max_bytes, "image")
    try:
        import cv2

        frame = cv2.imread(str(tmp))
        if frame is None:
            raise HTTPException(status_code=400, detail="Could not decode image")
        detector = get_detector()
        boxes = detector.detect_persons(frame)
        return {
            "ok": True,
            "persons_detected": len(boxes),
            "boxes": [{"x1": b[0], "y1": b[1], "x2": b[2], "y2": b[3], "confidence": round(b[4], 3)} for b in boxes],
            "device_used": detector.device_name,
        }
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# POST /process-image  -> queued job
# ---------------------------------------------------------------------------
@app.post("/process-image", dependencies=[Depends(require_api_key)])
async def process_image(
    request: Request,
    file: UploadFile = File(...),
    case_id: str = Form(...),
    sighting_id: Optional[str] = Form(None),
) -> dict:
    _require_ready_models()
    max_bytes = _validate_upload(file, "image")
    tmp = _save_upload_to_temp(file, max_bytes, "image")
    job = manager.create_job("PROCESS_IMAGE", case_id, sighting_id)
    manager.submit(job, lambda j: run_process_image(j, tmp))
    # Clean the temp image after the pipeline has consumed it
    threading.Timer(600.0, lambda: tmp.unlink(missing_ok=True)).start()
    return {"ok": True, "job_id": job.id, "status": job.status, "poll": f"/job-status/{job.id}"}


# ---------------------------------------------------------------------------
# POST /process-video  -> queued job
# ---------------------------------------------------------------------------
@app.post("/process-video", dependencies=[Depends(require_api_key)])
async def process_video(
    request: Request,
    file: UploadFile = File(...),
    case_id: str = Form(...),
    sighting_id: Optional[str] = Form(None),
) -> dict:
    _require_ready_models()
    max_bytes = _validate_upload(file, "video")
    tmp = _save_upload_to_temp(file, max_bytes, "video")
    job = manager.create_job("PROCESS_VIDEO", case_id, sighting_id)
    manager.submit(job, lambda j: run_process_video(j, tmp))
    threading.Timer(1800.0, lambda: tmp.unlink(missing_ok=True)).start()
    return {"ok": True, "job_id": job.id, "status": job.status, "poll": f"/job-status/{job.id}"}


# ---------------------------------------------------------------------------
# POST /compare-candidate  (synchronous similarity comparison)
# ---------------------------------------------------------------------------
@app.post("/compare-candidate", dependencies=[Depends(require_api_key)])
async def compare_candidate(
    request: Request,
    file: UploadFile = File(...),
    case_id: str = Form(...),
) -> dict:
    _require_ready_models()
    max_bytes = _validate_upload(file, "image")
    tmp = _save_upload_to_temp(file, max_bytes, "image")
    try:
        import cv2

        frame = cv2.imread(str(tmp))
        if frame is None:
            raise HTTPException(status_code=400, detail="Could not decode image")
        detector = get_detector()
        extractor = get_extractor()
        boxes = detector.detect_persons(frame)
        best: list = []
        for box in boxes:
            x1, y1, x2, y2, conf = box
            vec = extractor.extract(frame[y1:y2, x1:x2])
            if vec is None:
                continue
            for m in matching.compare(case_id, vec):
                if not best or m["similarity"] > best[0]["similarity"]:
                    best.insert(0, dict(m))
        best = best[:5]
        idx = matching.index_stats(case_id)
        return {
            "ok": True,
            "case_id": case_id,
            "persons_detected": len(boxes),
            "feature_method": extractor.method,
            "device_used": detector.device_name,
            "case_index": idx,
            "top_matches": best,
            "disclaimer": "Similarity is a visual similarity measure, NOT an identity probability.",
        }
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# POST /index-reference
# ---------------------------------------------------------------------------
@app.post("/index-reference", dependencies=[Depends(require_api_key)])
async def index_reference(
    request: Request,
    file: UploadFile = File(...),
    case_id: str = Form(...),
    reference_id: str = Form(...),
) -> dict:
    _require_ready_models()
    max_bytes = _validate_upload(file, "image")
    tmp = _save_upload_to_temp(file, max_bytes, "image")
    try:
        result = index_reference_image(case_id, reference_id, tmp)
        return {"ok": True, **result}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# GET /job-status/{job_id}
# ---------------------------------------------------------------------------
@app.get("/job-status/{job_id}", dependencies=[Depends(require_api_key)])
def job_status(job_id: str) -> dict:
    job = manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job id")
    return job.to_dict()


# ---------------------------------------------------------------------------
# Camera session registry
# ---------------------------------------------------------------------------
@app.post("/camera-heartbeat", dependencies=[Depends(require_api_key)])
async def camera_heartbeat(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="JSON body required")
    session_id = str(body.get("session_id") or "").strip()
    camera_id = str(body.get("camera_id") or "").strip()
    if not session_id or not camera_id:
        raise HTTPException(status_code=400, detail="session_id and camera_id are required")
    entry = get_registry().heartbeat(
        session_id, camera_id,
        camera_name=str(body.get("camera_name") or ""),
        camera_type=str(body.get("camera_type") or ""),
        operator=str(body.get("operator") or ""),
        action=str(body.get("action") or "HEARTBEAT"),
    )
    return {"ok": True, "session": entry}


@app.get("/camera-status", dependencies=[Depends(require_api_key)])
def camera_status() -> dict:
    return get_registry().status()


# ---------------------------------------------------------------------------
# Fallback error formatting (never leak stack traces to clients)
# ---------------------------------------------------------------------------
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": "Internal service error (see ai.log)"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host=settings.host, port=settings.port, log_level=settings.log_level.lower())
