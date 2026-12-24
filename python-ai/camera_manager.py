"""
FindTrack AI - camera registry.

Browser cameras (laptop webcam / Android phone browser) capture media on the
CLIENT side with getUserMedia() and upload photos/short recordings through the
PHP portal; the AI backend never streams video from browsers. This module
therefore keeps a lightweight in-memory registry of capture sessions that
heart-beat to the service, plus a snapshot persisted to disk so /camera-status
survives restarts. No hidden or background recording exists anywhere in this
system - every session is started explicitly by a logged-in user who gave consent.
"""
import json
import logging
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from settings import settings

logger = logging.getLogger("findtrack.cameras")

SNAPSHOT_FILE = "camera_registry.json"
HEARTBEAT_TIMEOUT_SECONDS = 60  # older heartbeats => session considered offline


class CameraRegistry:
    def __init__(self) -> None:
        self._sessions: Dict[str, dict] = {}
        self._lock = threading.Lock()
        self._snapshot_path: Optional[Path] = None

    def _snapshot(self) -> Path:
        if self._snapshot_path is None:
            self._snapshot_path = settings.storage_dir / "temporary" / SNAPSHOT_FILE
        return self._snapshot_path

    def _save(self) -> None:
        try:
            self._snapshot().write_text(json.dumps(self._sessions))
        except OSError:
            logger.warning("Could not persist camera registry snapshot")

    def load_snapshot(self) -> None:
        try:
            if self._snapshot().exists():
                self._sessions = json.loads(self._snapshot().read_text())
        except (json.JSONDecodeError, OSError):
            self._sessions = {}

    # ------------------------------------------------------------------
    def heartbeat(
        self, session_id: str, camera_id: str, camera_name: str = "",
        camera_type: str = "", operator: str = "", action: str = "HEARTBEAT",
    ) -> dict:
        now = time.time()
        with self._lock:
            entry = self._sessions.get(session_id) or {
                "session_id": session_id,
                "camera_id": camera_id,
                "camera_name": camera_name,
                "camera_type": camera_type,
                "operator": operator,
                "started_at": now,
                "captures": 0,
            }
            entry.update({
                "camera_id": camera_id or entry.get("camera_id", ""),
                "camera_name": camera_name or entry.get("camera_name", ""),
                "camera_type": camera_type or entry.get("camera_type", ""),
                "operator": operator or entry.get("operator", ""),
                "last_activity": now,
                "last_action": action,
                "status": "ONLINE",
            })
            if action in ("CAPTURE_PHOTO", "RECORD_VIDEO"):
                entry["captures"] = int(entry.get("captures", 0)) + 1
            self._sessions[session_id] = entry
            self._save()
            return dict(entry)

    def end_session(self, session_id: str) -> bool:
        with self._lock:
            entry = self._sessions.get(session_id)
            if not entry:
                return False
            entry["status"] = "CLOSED"
            entry["ended_at"] = time.time()
            self._save()
            return True

    # ------------------------------------------------------------------
    def status(self) -> dict:
        now = time.time()
        with self._lock:
            sessions = []
            for entry in self._sessions.values():
                e = dict(entry)
                last = float(e.get("last_activity", 0))
                if e.get("status") == "CLOSED":
                    e["status"] = "CLOSED"
                elif now - last > HEARTBEAT_TIMEOUT_SECONDS:
                    e["status"] = "OFFLINE"
                sessions.append(e)
            sessions.sort(key=lambda e: e.get("last_activity", 0), reverse=True)
        return {
            "active_sessions": [s for s in sessions if s["status"] == "ONLINE"],
            "recent_sessions": sessions[:20],
            "note": "Browser cameras upload captured media; there is no live video streaming to this service.",
        }


_registry = CameraRegistry()


def get_registry() -> CameraRegistry:
    return _registry
