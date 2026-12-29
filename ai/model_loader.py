"""AI model availability registry.

Explicitly reports whether YOLO / DINOv2 weights are loaded. When a model is
unavailable the pipeline must surface that status instead of pretending
matching works. Thread-safe lazy loading.
"""
import logging
import os
import threading

logger = logging.getLogger("findtrack.ai")


class ModelRegistry:
    def __init__(self):
        self._lock = threading.RLock()
        self._yolo = None
        self._dino = None
        self._enabled = {"yolo": True, "dino": True}
        self._device = "cpu"
        self._status = {
            "yolo": {"state": "not_loaded", "detail": "", "weights": ""},
            "dino": {"state": "not_loaded", "detail": "", "weights": ""},
            "device": "cpu",
            "torch_version": "",
        }

    # ---------------------------------------------------------------- yolo
    def get_yolo(self):
        with self._lock:
            if not self._enabled["yolo"]:
                return None
            if self._status["yolo"]["state"] == "failed":
                return None
            if self._yolo is None:
                self._load_yolo()
            return self._yolo

    def _load_yolo(self):
        from flask import current_app

        weights = None
        try:
            weights = current_app.config["YOLO_WEIGHTS"]
        except RuntimeError:
            from config import Config
            weights = Config.YOLO_WEIGHTS
        self._status["yolo"]["weights"] = weights
        if not os.path.exists(weights):
            self._status["yolo"].update(
                state="failed",
                detail=(f"YOLO weights not found at {weights}. Download yolov8n.pt "
                        f"into the models/ folder (see models/README.md)."))
            logger.warning(self._status["yolo"]["detail"])
            return
        try:
            from ultralytics import YOLO
            self._yolo = YOLO(weights)
            self._yolo.model.to(self.get_torch_device())
            self._status["yolo"].update(state="loaded", detail="yolov8n ready")
        except Exception as exc:                       # pragma: no cover
            self._yolo = None
            self._status["yolo"].update(state="failed", detail=f"load error: {exc}")
            logger.exception("YOLO load failed")

    # ---------------------------------------------------------------- dino
    def get_dino(self):
        with self._lock:
            if not self._enabled["dino"]:
                return None
            if self._status["dino"]["state"] == "failed":
                return None
            if self._dino is None:
                self._load_dino()
            return self._dino

    def _load_dino(self):
        try:
            from flask import current_app
            weights = current_app.config["DINO_WEIGHTS"]
            name = current_app.config["DINO_MODEL_NAME"]
        except RuntimeError:
            from config import Config
            weights, name = Config.DINO_WEIGHTS, Config.DINO_MODEL_NAME
        self._status["dino"]["weights"] = weights
        try:
            import torch
            has_local_weights = os.path.exists(weights)
            try:
                model = torch.hub.load('facebookresearch/dinov2', name,
                                       pretrained=not has_local_weights)
                if has_local_weights:
                    state = torch.load(weights, map_location="cpu")
                    model.load_state_dict(state)
                self._dino = model.to(self.get_torch_device()).eval()
            except Exception as hub_err:
                # Repo/weights unreachable -> hard unavailable, never fake it.
                self._dino = None
                self._status["dino"].update(
                    state="failed",
                    detail=("DINOv2 could not be loaded ({}). Place {} in models/ or run "
                            "with internet once to cache it. Matching is DISABLED until then."
                            .format(hub_err, os.path.basename(weights))))
                logger.warning(self._status["dino"]["detail"])
                return
            self._status["dino"].update(state="loaded", detail=f"{name} ready")
        except Exception as exc:                       # pragma: no cover
            self._dino = None
            self._status["dino"].update(state="failed", detail=f"load error: {exc}")
            logger.exception("DINOv2 load failed")

    # -------------------------------------------------------------- device
    def get_torch_device(self):
        with self._lock:
            try:
                import torch
                self._status["torch_version"] = torch.__version__
                if not hasattr(torch, "cuda"):
                    self._device = "cpu"
                else:
                    cfg = "auto"
                    try:
                        from flask import current_app
                        cfg = current_app.config["AI_DEVICE"]
                    except RuntimeError:
                        from config import Config
                        cfg = Config.AI_DEVICE
                    if cfg == "cuda" and not torch.cuda.is_available():
                        logger.warning("AI_DEVICE=cuda requested but CUDA unavailable; using CPU.")
                    if cfg == "cuda" and torch.cuda.is_available():
                        self._device = "cuda"
                    elif cfg == "auto" and torch.cuda.is_available():
                        self._device = "cuda"
                    else:
                        self._device = "cpu"
                self._status["device"] = self._device
            except Exception:
                self._device = "cpu"
                self._status["device"] = "cpu"
            return self._device

    # ---------------------------------------------------------- manual controls
    def set_enabled(self, model, enabled):
        """Enable/disable a model without unloading its already-loaded object."""
        if model not in self._enabled:
            raise ValueError(f"unknown AI model: {model}")
        with self._lock:
            self._enabled[model] = bool(enabled)
            return self.status()

    def is_enabled(self, model):
        with self._lock:
            return self._enabled.get(model, False)

    def reload_model(self, model):
        """Clear a failed load and retry using the configured weights path."""
        if model not in self._enabled:
            raise ValueError(f"unknown AI model: {model}")
        with self._lock:
            self._status[model].update(state="not_loaded", detail="")
            if model == "yolo":
                self._yolo = None
                if self._enabled[model]:
                    self.get_yolo()
            else:
                self._dino = None
                if self._enabled[model]:
                    self.get_dino()
            return self.status()

    def apply_persisted_settings(self):
        """Restore dashboard model switches from system settings."""
        from database import get_setting
        for model in ("yolo", "dino"):
            raw = get_setting(f"ai_{model}_enabled", "1")
            self.set_enabled(model, raw != "0")

    def status(self):
        with self._lock:
            return {
                "yolo_state": (
                    "disabled" if not self._enabled["yolo"]
                    else self._status["yolo"]["state"]
                ),
                "yolo_detail": self._status["yolo"]["detail"],
                "yolo_weights": self._status["yolo"]["weights"],
                "yolo_enabled": self._enabled["yolo"],
                "dino_state": (
                    "disabled" if not self._enabled["dino"]
                    else self._status["dino"]["state"]
                ),
                "dino_detail": self._status["dino"]["detail"],
                "dino_weights": self._status["dino"]["weights"],
                "dino_enabled": self._enabled["dino"],
                "device": self._status["device"],
                "torch_version": self._status["torch_version"],
            }


REGISTRY = ModelRegistry()
