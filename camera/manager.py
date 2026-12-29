"""Camera manager: registry of independent CameraWorker threads.

Enforces the concurrent-camera limit, isolates failures, persists status
events, and exposes status snapshots for the monitoring dashboard.
"""
import logging
import threading

logger = logging.getLogger("findtrack.camera")


class CameraManager:
    def __init__(self, app):
        self.app = app
        self._lock = threading.RLock()
        self.workers = {}

    # ------------------------------------------------------------ helpers
    def _decrypt(self, cipher):
        with self.app.app_context():
            from modules.utils import decrypt_secret
            return decrypt_secret(cipher)

    def get_camera_row(self, camera_id):
        with self.app.app_context():
            from database import db
            return db.query("SELECT * FROM cameras WHERE id=?", (camera_id,), one=True)

    def max_cameras(self):
        return int(self.app.config.get("MAX_CONCURRENT_CAMERAS", 9))

    # ------------------------------------------------------------ actions
    def start(self, camera_id):
        with self._lock:
            row = self.get_camera_row(camera_id)
            if not row:
                return False, "Camera not found."
            if not row["is_enabled"]:
                return False, "Camera is disabled. Enable it first."
            w = self.workers.get(camera_id)
            if w and w.is_alive():
                if w.status in ("offline", "error"):
                    w.close_capture()
                    with w._lock:
                        w.status = "connecting"
                    return True, "Reconnection triggered."
                return True, "Camera already running."
            running = len([x for x in self.workers.values() if x.is_alive()])
            if running >= self.max_cameras():
                return False, (f"Concurrent camera limit reached ({self.max_cameras()}). "
                               "Stop another camera or raise FINDTRACK_MAX_CAMERAS.")
            worker = self._spawn(row)
            return True, "Camera starting."

    def _spawn(self, row):
        from camera.camera_worker import CameraWorker
        w = CameraWorker(self.app, row, self)
        self.workers[row["id"]] = w
        w.start()
        return w

    def stop(self, camera_id):
        with self._lock:
            w = self.workers.pop(camera_id, None)
        if not w:
            return True, "Camera was not running."
        w.stop()
        return True, "Camera stopped."

    def pause(self, camera_id):
        w = self.workers.get(camera_id)
        if not w or not w.is_alive():
            return False, "Camera is not running."
        w.pause()
        return True, "Feed paused."

    def resume(self, camera_id):
        w = self.workers.get(camera_id)
        if not w or not w.is_alive():
            return False, "Camera is not running."
        w.resume()
        return True, "Feed resumed."

    def restart(self, camera_id):
        self.stop(camera_id)
        import time
        time.sleep(0.4)
        return self.start(camera_id)

    def remove(self, camera_id):
        self.stop(camera_id)

    def worker(self, camera_id):
        return self.workers.get(camera_id)

    def ingest_frame(self, camera_id, jpeg_bytes, device_label=""):
        """Browser camera frame intake. Spawns a lazy worker if none exists."""
        w = self.workers.get(camera_id)
        if not w or not w.is_alive():
            row = self.get_camera_row(camera_id)
            if not row:
                return False
            with self._lock:
                w = self.workers.get(camera_id)
                if not w or not w.is_alive():
                    w = self._spawn(row)
        return w.ingest_jpeg(jpeg_bytes, device_label)

    def autostart_enabled(self):
        """Start all enabled cameras at boot (best effort, error-isolated)."""
        with self.app.app_context():
            from database import db
            rows = db.query("SELECT * FROM cameras WHERE is_enabled=1 AND camera_type!='browser'")
        started = 0
        for r in rows[: self.max_cameras()]:
            try:
                ok, _ = self.start(r["id"])
                started += 1 if ok else 0
            except Exception:
                logger.exception("autostart failed camera %s", r["id"])
        return started

    # -------------------------------------------------------------- status
    def all_status(self):
        out = []
        with self.app.app_context():
            from database import db
            cams = db.query("SELECT * FROM cameras ORDER BY id")
        for cam in cams:
            w = self.workers.get(cam["id"])
            if w and w.is_alive():
                info = w.info()
                info["running"] = True
            else:
                info = {
                    "camera_id": cam["id"], "name": cam["name"],
                    "camera_type": cam["camera_type"], "location": cam["location"],
                    "status": "idle", "running": False, "paused": False, "fps": 0.0,
                    "last_frame_at": None, "last_detection_at": None, "last_error": "",
                    "detections": [], "candidates": {}, "ai_note": "", "device": None,
                    "ai_enabled": bool(cam["ai_enabled"]),
                }
            info["ai_enabled_cfg"] = bool(cam["ai_enabled"])
            info["is_enabled"] = bool(cam["is_enabled"])
            out.append(info)
        return out

    def shutdown_all(self):
        with self._lock:
            for w in list(self.workers.values()):
                try:
                    w.stop()
                except Exception:
                    pass
            self.workers.clear()
