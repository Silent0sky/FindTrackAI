"""Independent per-camera processing worker (one thread per camera).

Design:
- Live preview and AI inference are decoupled: MJPEG frames update at the
  stream/capture rate, AI runs on a sampled copy every AI_SAMPLE_INTERVAL.
- A failed camera never affects other workers (all exceptions contained).
- Automatic reconnection with capped exponential backoff for stream sources.
- Browser cameras are passive: the phone pushes JPEG frames via ingest_jpeg().
- Records online/offline/error events + keeps last error for the dashboard.
"""
import logging
import threading
import time
from datetime import datetime, timezone

import numpy as np

logger = logging.getLogger("findtrack.camera")


class CameraWorker(threading.Thread):
    JPEG_QUALITY = 78
    MAX_PREVIEW_W = 960

    def __init__(self, app, camera_row, manager):
        super().__init__(daemon=True, name=f"cam-worker-{camera_row['id']}")
        self.app = app
        self.cam = dict(camera_row)
        self.cam_id = camera_row["id"]
        self.manager = manager
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._lock = threading.RLock()

        self.status = "idle"            # idle|connecting|online|offline|error|paused|waiting_frames
        self.last_error = ""
        self.last_frame_at = None       # UTC iso of newest frame (raw source)
        self.last_detection_at = None
        self.connected_at = None
        self.fps = 0.0
        self.last_detections = []       # live overlay data for /api/status
        self.last_candidates = {}
        self.ai_note = ""

        self._jpeg = None               # latest annotated preview JPEG
        self._jpeg_ver = 0
        self._raw = None                # latest raw BGR frame
        self._cap = None
        self._last_ai_ts = 0.0
        self._last_frames_ts = []       # fps EMA window
        self._backoff = 1.0
        self._device = None             # browser session info

    # ------------------------------------------------------------- control
    def stop(self):
        self._stop_evt.set()
        self._pause_evt.clear()

    def pause(self):
        self._pause_evt.set()

    def resume(self):
        self._pause_evt.clear()

    def paused(self):
        return self._pause_evt.is_set()

    def reload_config(self, camera_row):
        """Apply edited DB row; restart connection on next loop cycle."""
        with self._lock:
            self.cam = dict(camera_row)
        self.close_capture()

    # -------------------------------------------------------- frame intake
    def ingest_jpeg(self, jpeg_bytes, device_label=""):
        """Browser camera path: replace preview buffer with an incoming frame."""
        from camera.browser_camera import decode_jpeg_bytes
        frame = decode_jpeg_bytes(jpeg_bytes)
        if frame is None:
            return False
        with self._lock:
            self._raw = frame
            self.last_frame_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            self.status = "online"
            self.last_error = ""
            self.connected_at = self.connected_at or self.last_frame_at
            self._track_fps()
            if device_label:
                self._device = device_label
        self._maybe_annotate()
        self._maybe_run_ai()
        return True

    def _read_capture(self):
        with self._lock:
            cap = self._cap
        if cap is None:
            return None
        try:
            ok, frame = cap.read()
            return frame if ok and frame is not None else None
        except Exception:
            return None

    def _track_fps(self):
        now = time.time()
        self._last_frames_ts.append(now)
        while self._last_frames_ts and now - self._last_frames_ts[0] > 3.0:
            self._last_frames_ts.pop(0)
        if len(self._last_frames_ts) >= 2:
            span = self._last_frames_ts[-1] - self._last_frames_ts[0]
            if span > 0.2:
                self.fps = round((len(self._last_frames_ts) - 1) / span, 1)

    # ------------------------------------------------------------- run loop
    def run(self):
        cam_type = self.cam["camera_type"]
        if cam_type == "browser":
            self.status = "waiting_frames"
            self._browser_loop()
        else:
            self._stream_loop()
        self.close_capture()
        self.status = "stopped"

    def _browser_loop(self):
        """Wait for pushed frames; mark offline when frames stop arriving."""
        idle_limit = 6.0
        while not self._stop_evt.is_set():
            time.sleep(0.5)
            with self._lock:
                last = self.last_frame_at
                if last and self.status == "online":
                    import re
                    from modules.utils import utcnow_iso
                    age = _age_seconds(last)
                    if age is not None and age > idle_limit:
                        self.status = "offline"
                        self._log_event("offline", "phone stopped sending frames")
                        self._notify_camera_failure("phone stopped sending frames")

    def _stream_loop(self):
        interval = 1.0 / max(2, int(self._cfg("MJPEG_FPS_TARGET", 12)))
        ai_interval = float(self._cfg("AI_SAMPLE_INTERVAL", 1.5))
        while not self._stop_evt.is_set():
            if self._cap is None:
                self._connect()
                if self._cap is None:
                    if self._stop_evt.wait(min(self._backoff, 15.0)):
                        break
                    self._backoff = min(self._backoff * 2, 15.0)
                    continue
            frame = self._read_capture()
            if frame is None:
                self.close_capture()
                with self._lock:
                    if self.status == "online":
                        self.status = "offline"
                        self._log_event("offline", "stream interrupted")
                        self._notify_camera_failure("stream interrupted")
                self._backoff = 1.0
                continue
            with self._lock:
                self._backoff = 1.0
                if self.status != "online":
                    self.status = "online"
                    self.connected_at = datetime.now(timezone.utc).isoformat()
                    self._log_event("online")
                self._raw = frame
                self.last_frame_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
                self._track_fps()
            self._maybe_annotate()
            now = time.time()
            if now - self._last_ai_ts >= ai_interval and not self.paused() \
                    and self._cam_flag("ai_enabled"):
                self._last_ai_ts = now
                self._run_ai(frame)
            # pace the read loop to target FPS, skipping stale buffers
            if self._stop_evt.wait(interval):
                break

    # ----------------------------------------------------------- connection
    def _connect(self):
        with self._lock:
            self.status = "connecting"
        cam = self.cam
        cap = None
        try:
            if cam["camera_type"] == "usb":
                from camera.usb_camera import open_capture
                cap = open_capture(cam.get("device_index") or 0)
                err = f"USB camera index {cam.get('device_index')} not accessible"
            else:   # rtsp / ip / onvif
                from camera.rtsp_camera import open_capture
                cap, url = open_capture(self._rtsp_cfg())
                err = f"Stream connect failed ({url or 'no URL configured'})"
            if cap is None:
                with self._lock:
                    self.status = "error"
                    self.last_error = err
                self._log_event("error", err)
                return
            with self._lock:
                self._cap = cap
                self.last_error = ""
        except Exception as exc:
            with self._lock:
                self.status = "error"
                self.last_error = str(exc)
            self._log_event("error", str(exc))

    def close_capture(self):
        with self._lock:
            if self._cap is not None:
                try:
                    self._cap.release()
                except Exception:
                    pass
                self._cap = None

    def _rtsp_cfg(self):
        cam = self.cam
        with self._lock:
            pwd = self.manager.decrypt(cam.get("password_enc") or "")
        return {"rtsp_url": cam.get("rtsp_url"), "ip_address": cam.get("ip_address"),
                "stream_path": cam.get("stream_path"), "port": cam.get("port"),
                "username": cam.get("username"), "password": pwd}

    # ---------------------------------------------------------------- AI
    def _maybe_run_ai(self):
        now = time.time()
        if now - self._last_ai_ts >= float(self._cfg("AI_SAMPLE_INTERVAL", 1.5)) \
                and not self.paused() and self._cam_flag("ai_enabled"):
            self._last_ai_ts = now
            with self._lock:
                frame = None if self._raw is None else self._raw.copy()
            if frame is not None:
                self._run_ai(frame)

    def _run_ai(self, frame):
        """AI inference in a short-lived app context; failures are isolated."""
        try:
            with self.app.app_context():
                from ai import pipeline
                res = pipeline.process_frame(self.cam_id, frame)
            with self._lock:
                self.last_detections = res.get("detections", [])
                self.last_candidates = res.get("candidates", {})
                self.ai_note = res.get("note", "")
                if res.get("candidates"):
                    self.last_detection_at = res.get("timestamp")
        except Exception:
            logger.exception("AI pipeline error on camera %s", self.cam_id)
            with self._lock:
                self.ai_note = "ai_error"

    def _maybe_annotate(self):
        """Encode preview JPEG with real detection overlay (throttled)."""
        with self._lock:
            if self.paused() or self._raw is None:
                return
            frame = self._raw
            dets = list(self.last_detections)
            cands = dict(self.last_candidates)
        try:
            if dets:
                from ai.yolo_detector import annotate_frame
                frame = annotate_frame(frame, [{"box": tuple(d["box"]), "conf": d["conf"]} for d in dets],
                                       {int(k): v for k, v in cands.items()})
            self._encode_and_store(frame)
        except Exception:
            logger.exception("annotate failed cam %s", self.cam_id)

    def _encode_and_store(self, frame):
        import cv2
        h, w = frame.shape[:2]
        if w > self.MAX_PREVIEW_W:
            scale = self.MAX_PREVIEW_W / w
            frame = cv2.resize(frame, (int(w * scale), int(h * scale)))
        ok, buf = cv2.imencode(".jpg", frame,
                               [int(cv2.IMWRITE_JPEG_QUALITY), self.JPEG_QUALITY])
        if ok:
            with self._lock:
                self._jpeg = buf.tobytes()
                self._jpeg_ver += 1

    # ------------------------------------------------------------- outputs
    def get_jpeg(self):
        with self._lock:
            return self._jpeg

    def info(self):
        with self._lock:
            return {
                "camera_id": self.cam_id,
                "name": self.cam.get("name"),
                "camera_type": self.cam.get("camera_type"),
                "location": self.cam.get("location"),
                "status": self.status,
                "ai_enabled": bool(self.cam.get("ai_enabled")),
                "paused": self.paused(),
                "fps": self.fps,
                "last_frame_at": self.last_frame_at,
                "last_detection_at": self.last_detection_at,
                "last_error": self.last_error,
                "detections": self.last_detections,
                "candidates": self.last_candidates,
                "ai_note": self.ai_note,
                "device": self._device,
            }

    # -------------------------------------------------------------- helpers
    def _cfg(self, key, default):
        try:
            return self.app.config.get(key, default)
        except Exception:
            return default

    def _cam_flag(self, key):
        return bool(self.cam.get(key, 1))

    def _log_event(self, event_type, message=""):
        try:
            with self.app.app_context():
                from modules.utils import camera_status_log
                camera_status_log(self.cam_id, event_type, message)
        except Exception:
            pass

    def _notify_camera_failure(self, message):
        if getattr(self, "_failure_notified_at", None) and \
                time.time() - self._failure_notified_at < 300:
            return
        self._failure_notified_at = time.time()
        try:
            with self.app.app_context():
                from modules.telegram_bot import notify_camera_failure
                notify_camera_failure(self.cam_id, message)
        except Exception:
            pass


def _age_seconds(iso_ts):
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - dt).total_seconds()
    except (ValueError, TypeError):
        return None
