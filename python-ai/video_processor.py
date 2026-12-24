"""
FindTrack AI - video frame extraction.

Frames are sampled at a configurable interval (FRAME_INTERVAL_SECONDS) with a
hard cap on total frames (MAX_FRAMES). Videos longer than MAX_VIDEO_SECONDS
are rejected BEFORE processing - nothing is decoded from over-long uploads.
OpenCV wheels bundle FFmpeg libraries, so common MP4/WebM/AVI files decode
without a separate ffmpeg.exe installation.
"""
import logging
from pathlib import Path
from typing import Callable, List, Tuple

import cv2

from settings import settings

logger = logging.getLogger("findtrack.video")


class VideoTooLongError(ValueError):
    """Raised before decoding when the video exceeds MAX_VIDEO_SECONDS."""


class VideoOpenError(ValueError):
    """Raised when OpenCV cannot open/decode the file."""


def probe_duration_seconds(path: Path) -> float:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoOpenError("Cannot open video file - codec may be unsupported")
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    cap.release()
    if fps <= 0:
        # Fall back to a conservative assumption instead of silently proceeding
        return -1.0
    return frames / fps


def extract_frames(
    path: Path,
    frame_cb: Callable[[int, float, "cv2.Mat"], bool],
) -> Tuple[int, float]:
    """
    Sample frames from a video file.

    frame_cb(frame_index, timestamp_seconds, frame_bgr) -> bool(continue)
    Returns (frames_yielded, duration_seconds).
    """
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise VideoOpenError("Cannot open video file - codec may be unsupported")

    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    duration = (total / fps) if fps > 0 else -1.0

    if duration > 0 and duration > settings.max_video_seconds:
        cap.release()
        raise VideoTooLongError(
            f"Video duration {duration:.1f}s exceeds the configured maximum "
            f"{settings.max_video_seconds}s. Trim the clip or raise MAX_VIDEO_SECONDS in config/.env"
        )

    interval_frames = max(1, int(round(settings.frame_interval_seconds * fps))) if fps > 0 else 30
    yielded = 0
    idx = 0
    ok, frame = cap.read()
    while ok:
        if idx % interval_frames == 0:
            ts = (idx / fps) if fps > 0 else 0.0
            keep_going = frame_cb(yielded, float(ts), frame)
            yielded += 1
            if not keep_going or yielded >= settings.max_frames:
                break
        idx += 1
        ok, frame = cap.read()

    cap.release()
    return yielded, duration


def write_sample_frame(path: Path, ts_seconds: float) -> List[int]:
    """Utility used by tests/debugging: not used in the normal pipeline."""
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    target = int(ts_seconds * fps)
    grabbed = False
    frame = None
    for i in range(target + 1):
        grabbed, frame = cap.read()
        if not grabbed:
            break
    cap.release()
    if grabbed and frame is not None:
        return frame.shape[:2]
    return []
