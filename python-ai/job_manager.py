"""
FindTrack AI - background job manager and AI pipeline orchestration.

Pipeline (image):
    validate -> detect persons (YOLO) -> crop persons -> extract features
    -> compare with case reference index -> persist candidate results

Pipeline (video):
    validate -> duration probe (reject over-long videos BEFORE decoding)
    -> sample frames at FRAME_INTERVAL_SECONDS -> per-frame person detection
    -> feature extraction + matching -> persist candidate results

Every failure is recorded as job status FAILED with a clear message.
The service NEVER invents similarity scores; candidates only exist when the
models actually produced them, and every candidate is PENDING HUMAN VERIFICATION.
"""
import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict, List, Optional

import cv2
import numpy as np

import matching
from detection import get_detector
from feature_extraction import get_extractor
from settings import settings
from video_processor import VideoOpenError, VideoTooLongError, extract_frames, probe_duration_seconds

logger = logging.getLogger("findtrack.jobs")

MAX_PERSON_CROPS_PER_IMAGE = 8   # keep memory bounded on crowd photos
STATUS_QUEUED = "QUEUED"
STATUS_PROCESSING = "PROCESSING"
STATUS_COMPLETED = "COMPLETED"
STATUS_FAILED = "FAILED"


class Job:
    def __init__(self, job_id: str, job_type: str, case_id: Optional[str], sighting_id: Optional[str]) -> None:
        self.id = job_id
        self.job_type = job_type
        self.case_id = case_id
        self.sighting_id = sighting_id
        self.status = STATUS_QUEUED
        self.progress = "Queued"
        self.error: Optional[str] = None
        self.result: Optional[dict] = None
        self.created_at = time.time()
        self.updated_at = time.time()
        self.completed_at: Optional[float] = None

    def touch(self, status: Optional[str] = None, progress: Optional[str] = None) -> None:
        if status:
            self.status = status
        if progress:
            self.progress = progress
        self.updated_at = time.time()

    def to_dict(self) -> dict:
        return {
            "job_id": self.id,
            "job_type": self.job_type,
            "case_id": self.case_id,
            "sighting_id": self.sighting_id,
            "status": self.status,
            "progress": self.progress,
            "error": self.error,
            "result": self.result,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "completed_at": self.completed_at,
        }


class JobManager:
    def __init__(self) -> None:
        self._jobs: Dict[str, Job] = {}
        self._lock = threading.Lock()
        self._executor: Optional[ThreadPoolExecutor] = None

    def start(self) -> None:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=max(1, settings.max_workers),
                thread_name_prefix="findtrack-job",
            )
        self._load_persisted()

    # ------------------------------------------------------------------
    # Persistence (jobs survive service restarts for status polling)
    # ------------------------------------------------------------------
    def _job_file(self, job_id: str) -> Path:
        return settings.jobs_tmp_dir / f"{job_id}.json"

    def _persist(self, job: Job) -> None:
        try:
            self._job_file(job.id).write_text(json.dumps(job.to_dict()))
        except OSError as exc:
            logger.warning("Could not persist job %s: %s", job.id, exc)

    def _load_persisted(self) -> None:
        for f in settings.jobs_tmp_dir.glob("*.json"):
            try:
                data = json.loads(f.read_text())
                job = Job(data["job_id"], data["job_type"], data.get("case_id"), data.get("sighting_id"))
                job.status = data.get("status", STATUS_FAILED)
                job.progress = data.get("progress", "")
                job.error = data.get("error")
                job.result = data.get("result")
                job.created_at = data.get("created_at", time.time())
                job.updated_at = data.get("updated_at", time.time())
                job.completed_at = data.get("completed_at")
                self._jobs[job.id] = job
            except (json.JSONDecodeError, KeyError, OSError):
                continue

    def _prune(self) -> None:
        """Keep only the newest MAX_PERSISTED jobs to bound disk usage."""
        max_keep = 200
        with self._lock:
            if len(self._jobs) <= max_keep:
                return
            ordered = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
            for old in ordered[max_keep:]:
                self._jobs.pop(old.id, None)
                try:
                    self._job_file(old.id).unlink()
                except OSError:
                    pass

    # ------------------------------------------------------------------
    # Submission
    # ------------------------------------------------------------------
    def create_job(self, job_type: str, case_id: Optional[str], sighting_id: Optional[str]) -> Job:
        job = Job(uuid.uuid4().hex, job_type, case_id, sighting_id)
        with self._lock:
            self._jobs[job.id] = job
        self._persist(job)
        self._prune()
        return job

    def submit(self, job: Job, fn: Callable[[Job], dict]) -> None:
        if self._executor is None:
            self.start()

        def wrapper() -> None:
            job.touch(STATUS_PROCESSING, "Processing started")
            self._persist(job)
            started = time.time()
            try:
                result = fn(job)
                job.result = result
                job.touch(STATUS_COMPLETED, "Completed")
                job.completed_at = time.time()
                logger.info("Job %s completed in %.1fs", job.id, time.time() - started)
            except Exception as exc:
                job.error = str(exc)
                job.touch(STATUS_FAILED, "Failed")
                job.completed_at = time.time()
                logger.exception("Job %s failed: %s", job.id, exc)
            self._persist(job)

        assert self._executor is not None
        self._executor.submit(wrapper)

    def get_job(self, job_id: str) -> Optional[Job]:
        with self._lock:
            job = self._jobs.get(job_id)
        if job:
            return job
        # Restart fallback: reload from disk
        if self._job_file(job_id).exists():
            self._load_persisted()
            with self._lock:
                return self._jobs.get(job_id)
        return None

    def queue_depth(self) -> dict:
        with self._lock:
            counts: Dict[str, int] = {}
            for j in self._jobs.values():
                counts[j.status] = counts.get(j.status, 0) + 1
        return counts


manager = JobManager()


# ---------------------------------------------------------------------------
# Helpers shared by the pipelines
# ---------------------------------------------------------------------------
def _save_crop(job_id: str, name: str, frame: np.ndarray, box) -> str:
    """Save a person crop into storage/private/ai_crops/<job_id>/ and return
    the storage-private relative path (PHP maps it to media_files)."""
    x1, y1, x2, y2 = box
    crop = frame[max(0, y1):y2, max(0, x1):x2]
    if crop.size == 0:
        return ""
    out_dir = settings.crops_dir / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    rel = f"ai_crops/{job_id}/{name}.jpg"
    cv2.imwrite(str(out_dir / f"{name}.jpg"), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return rel


def _sorted_by_area(boxes) -> List:
    return sorted(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)


# ---------------------------------------------------------------------------
# Pipeline: single image
# ---------------------------------------------------------------------------
def run_process_image(job: Job, image_path: Path) -> dict:
    started = time.time()
    detector = get_detector()
    extractor = get_extractor()
    if not detector.ready or not extractor.ready:
        raise RuntimeError(
            "AI models are not loaded (YOLO or feature extractor unavailable). "
            "Check storage/logs/ai.log for the startup error."
        )

    job.touch(progress="Loading image")
    frame = cv2.imread(str(image_path))
    if frame is None:
        raise RuntimeError("Could not decode the image file (unsupported or corrupt)")

    job.touch(progress="Detecting persons (YOLO)")
    boxes = _sorted_by_area(detector.detect_persons(frame))[:MAX_PERSON_CROPS_PER_IMAGE]

    candidates: Dict[str, dict] = {}
    persons_with_features = 0
    index_info = matching.index_stats(job.case_id or "")

    for i, box in enumerate(boxes):
        x1, y1, x2, y2, conf = box
        crop = frame[y1:y2, x1:x2]
        vec = extractor.extract(crop)
        if vec is None:
            continue
        persons_with_features += 1
        matches = matching.compare(job.case_id or "", vec)
        for m in matches:
            ref = m["reference_id"]
            sim = float(m["similarity"])
            prev = candidates.get(ref)
            if prev is None or sim > prev["similarity"]:
                crop_rel = _save_crop(job.id, f"crop_p{i}_ref{ref}", frame, (x1, y1, x2, y2))
                candidates[ref] = {
                    "reference_id": ref,
                    "similarity": round(sim, 4),
                    "above_threshold": sim >= settings.similarity_threshold,
                    "bbox": [x1, y1, x2, y2],
                    "person_confidence": round(conf, 3),
                    "frame_ts": 0.0,
                    "crop_path": crop_rel,
                }

    result = {
        "media_kind": "IMAGE",
        "frames_analyzed": 1,
        "persons_detected": len(boxes),
        "persons_with_features": persons_with_features,
        "feature_method": extractor.method,
        "device_used": detector.device_name,
        "similarity_threshold": settings.similarity_threshold,
        "case_index": index_info,
        "candidates": sorted(candidates.values(), key=lambda c: c["similarity"], reverse=True),
        "processing_ms": int((time.time() - started) * 1000),
        "disclaimer": "Similarity scores are visual similarity measures, NOT identity probabilities. "
                      "Every candidate requires PENDING HUMAN VERIFICATION.",
    }
    if not index_info.get("references"):
        result["warning"] = (
            f"Case index has 0 reference images; register reference photos for case "
            f"{job.case_id} and index them before processing sightings."
        )
    return result


# ---------------------------------------------------------------------------
# Pipeline: video
# ---------------------------------------------------------------------------
def run_process_video(job: Job, video_path: Path) -> dict:
    started = time.time()
    detector = get_detector()
    extractor = get_extractor()
    if not detector.ready or not extractor.ready:
        raise RuntimeError("AI models are not loaded. Check storage/logs/ai.log for the startup error.")

    job.touch(progress="Checking video duration")
    try:
        duration = probe_duration_seconds(video_path)
    except VideoOpenError as exc:
        raise RuntimeError(str(exc)) from exc
    if duration > settings.max_video_seconds:
        raise VideoTooLongError(
            f"Video is {duration:.1f}s long; the configured maximum is {settings.max_video_seconds}s. "
            "Record a shorter clip or raise MAX_VIDEO_SECONDS in config/.env."
        )

    candidates: Dict[str, dict] = {}
    frames_analyzed = 0
    persons_total = 0
    index_info = matching.index_stats(job.case_id or "")

    def on_frame(frame_idx: int, ts: float, frame) -> bool:
        nonlocal frames_analyzed, persons_total
        frames_analyzed += 1
        job.touch(progress=f"Analyzing frame {frame_idx + 1} (t={ts:.1f}s)")
        boxes = _sorted_by_area(detector.detect_persons(frame))[:MAX_PERSON_CROPS_PER_IMAGE]
        persons_total += len(boxes)
        for i, box in enumerate(boxes):
            x1, y1, x2, y2, conf = box
            crop = frame[y1:y2, x1:x2]
            vec = extractor.extract(crop)
            if vec is None:
                continue
            for m in matching.compare(job.case_id or "", vec):
                ref = m["reference_id"]
                sim = float(m["similarity"])
                prev = candidates.get(ref)
                if prev is None or sim > prev["similarity"]:
                    crop_rel = _save_crop(job.id, f"crop_ref{ref}", frame, (x1, y1, x2, y2))
                    candidates[ref] = {
                        "reference_id": ref,
                        "similarity": round(sim, 4),
                        "above_threshold": sim >= settings.similarity_threshold,
                        "bbox": [x1, y1, x2, y2],
                        "person_confidence": round(conf, 3),
                        "frame_ts": round(ts, 2),
                        "crop_path": crop_rel,
                    }
        return True

    try:
        extract_frames(video_path, on_frame)
    except VideoTooLongError:
        raise
    except VideoOpenError as exc:
        raise RuntimeError(str(exc)) from exc

    result = {
        "media_kind": "VIDEO",
        "frames_analyzed": frames_analyzed,
        "persons_detected": persons_total,
        "video_duration_seconds": round(duration, 2) if duration > 0 else None,
        "frame_interval_seconds": settings.frame_interval_seconds,
        "feature_method": extractor.method,
        "device_used": detector.device_name,
        "similarity_threshold": settings.similarity_threshold,
        "case_index": index_info,
        "candidates": sorted(candidates.values(), key=lambda c: c["similarity"], reverse=True),
        "processing_ms": int((time.time() - started) * 1000),
        "disclaimer": "Similarity scores are visual similarity measures, NOT identity probabilities. "
                      "Every candidate requires PENDING HUMAN VERIFICATION.",
    }
    if not index_info.get("references"):
        result["warning"] = (
            f"Case index has 0 reference images; register reference photos for case "
            f"{job.case_id} and index them before processing sightings."
        )
    return result


# ---------------------------------------------------------------------------
# Pipeline: reference indexing (called synchronously - single image)
# ---------------------------------------------------------------------------
def index_reference_image(case_id: str, reference_id: str, image_path: Path) -> dict:
    """Extract a feature vector for a case reference photo and store it.
    If several persons are detected, the LARGEST person crop is used so group
    photos do not silently index the wrong person. Raises RuntimeError on failure."""
    detector = get_detector()
    extractor = get_extractor()
    if not detector.ready or not extractor.ready:
        raise RuntimeError("AI models are not loaded. Check storage/logs/ai.log.")

    frame = cv2.imread(str(image_path))
    if frame is None:
        raise RuntimeError("Could not decode the reference image")

    boxes = detector.detect_persons(frame)
    if boxes:
        x1, y1, x2, y2, _ = _sorted_by_area(boxes)[0]
        patch = frame[y1:y2, x1:x2]
        note = f"Indexed person crop (largest of {len(boxes)} detected)"
    else:
        patch = frame
        note = "No person detected by YOLO; indexed the whole image"

    vec = extractor.extract(patch)
    if vec is None:
        raise RuntimeError("Feature extraction failed for the reference image")

    total = matching.add_reference(case_id, reference_id, vec, extractor.method)
    return {
        "reference_id": reference_id,
        "case_id": case_id,
        "method": extractor.method,
        "vector_dim": int(vec.shape[0]),
        "device_used": detector.device_name,
        "note": note,
        "case_index": {"references": total},
    }
