"""Real YOLO26 fire detection engine using the supplied trained weights (models/fire/best.pt).

Never silently substitutes an unrelated pretrained model if the configured weights are missing.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from app.core.config import BASE_DIR, get_settings

logger = logging.getLogger(__name__)


@dataclass
class InferenceConfig:
    model_path: str = "models/fire/best.pt"
    device: str = "auto"  # auto | cuda | cpu
    confidence_threshold: float = 0.45
    iou_threshold: float = 0.45
    imgsz: int = 640
    target_classes: List[str] = field(default_factory=lambda: ["fire", "smoke"])
    alert_classes: List[str] = field(default_factory=lambda: ["fire"])
    inference_fps: float = 5.0
    confirm_consecutive_frames: int = 3
    confirm_window_seconds: float = 4.0
    clear_consecutive_seconds: float = 8.0


@dataclass
class DetectionBox:
    label: str
    class_id: int
    confidence: float
    bbox: List[int]  # [x1, y1, x2, y2] in pixels
    bbox_norm: List[float]  # [x1, y1, x2, y2] normalized 0..1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "class_id": self.class_id,
            "confidence": round(self.confidence, 4),
            "bbox": self.bbox,
            "bbox_norm": [round(v, 4) for v in self.bbox_norm],
        }


@dataclass
class InferenceResult:
    detections: List[DetectionBox]
    inference_ms: float
    timestamp: datetime
    model_name: str
    device: str


class YOLOFireEngine:
    """Thread-safe wrapper around Ultralytics YOLO26 trained fire/smoke weights."""

    def __init__(self) -> None:
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._model = None
        self._status: str = "unloaded"  # unloaded | loading | ready | missing | error
        self._error: Optional[str] = None
        self._loaded_path: Optional[str] = None
        self._device_used: str = "cpu"
        self._class_names: Dict[int, str] = {}
        self._task: str = "detect"
        self._last_inference_at: Optional[datetime] = None
        self._last_inference_ms: Optional[float] = None
        self._total_inferences: int = 0
        self._config = InferenceConfig()
        self._apply_settings_defaults()

    def _apply_settings_defaults(self) -> None:
        s = get_settings()
        self._config = InferenceConfig(
            model_path=s.model_path,
            device=s.model_device,
            confidence_threshold=s.model_conf_threshold,
            iou_threshold=s.model_iou_threshold,
            imgsz=s.model_imgsz,
            target_classes=s.target_class_list,
            alert_classes=s.alert_class_list,
            inference_fps=s.inference_fps,
            confirm_consecutive_frames=s.confirm_consecutive_frames,
            confirm_window_seconds=s.confirm_window_seconds,
            clear_consecutive_seconds=s.clear_consecutive_seconds,
        )

    @property
    def config(self) -> InferenceConfig:
        return self._config

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        return p if p.is_absolute() else (BASE_DIR / p)

    def _select_device(self, requested: str) -> str:
        req = (requested or "auto").lower()
        try:
            import torch
            cuda_ok = torch.cuda.is_available()
        except Exception:
            cuda_ok = False
        if req == "cpu":
            return "cpu"
        if req == "cuda":
            if cuda_ok:
                return "cuda:0"
            logger.warning("CUDA requested but unavailable; falling back to CPU.")
            return "cpu"
        return "cuda:0" if cuda_ok else "cpu"

    def update_config(self, cfg: InferenceConfig, reload_if_changed: bool = True) -> None:
        path_changed = cfg.model_path != self._config.model_path
        device_changed = cfg.device != self._config.device
        self._config = cfg
        if reload_if_changed and (path_changed or device_changed or self._status != "ready"):
            self.load_model()

    def load_model(self) -> bool:
        """Load the configured trained YOLO26 model. Never falls back to a different model."""
        with self._load_lock:
            resolved = self.resolve_path(self._config.model_path)
            if not resolved.exists() or not resolved.is_file():
                self._model = None
                self._status = "missing"
                self._error = (
                    f"Trained YOLO26 model not found at '{resolved}'. "
                    "Supply your trained best.pt checkpoint at this path or update Model Settings."
                )
                self._loaded_path = None
                logger.error(self._error)
                return False

            self._status = "loading"
            self._error = None
            target_device = self._select_device(self._config.device)
            try:
                from ultralytics import YOLO

                model = YOLO(str(resolved))
                names = {int(k): str(v) for k, v in (model.names or {}).items()}
                # Warm up with a small zero tensor/image on selected device
                warmup_img = np.zeros((320, 320, 3), dtype=np.uint8)
                model.predict(
                    source=warmup_img,
                    imgsz=min(self._config.imgsz, 320),
                    conf=self._config.confidence_threshold,
                    device=target_device,
                    verbose=False,
                )
                with self._infer_lock:
                    self._model = model
                    self._loaded_path = str(resolved)
                    self._device_used = target_device
                    self._class_names = names
                    self._task = str(getattr(model, "task", "detect"))
                    self._status = "ready"
                    self._error = None
                logger.info(
                    "YOLO26 fire model loaded: path=%s device=%s task=%s classes=%s",
                    resolved,
                    target_device,
                    self._task,
                    names,
                )
                return True
            except Exception as exc:
                self._model = None
                self._status = "error"
                self._error = f"Failed to load model '{resolved}': {exc}"
                logger.exception(self._error)
                return False

    def ensure_loaded(self) -> bool:
        if self._status == "ready" and self._model is not None:
            return True
        if self._status == "unloaded":
            return self.load_model()
        return False

    def infer(
        self,
        frame: np.ndarray,
        conf_override: Optional[float] = None,
    ) -> InferenceResult:
        """Run YOLO26 object detection on a BGR OpenCV frame."""
        if not self.ensure_loaded() or self._model is None:
            raise RuntimeError(self._error or f"YOLO26 model is not ready (status={self._status}).")

        conf = float(conf_override if conf_override is not None else self._config.confidence_threshold)
        iou = float(self._config.iou_threshold)
        imgsz = int(self._config.imgsz)
        allowed = {c.lower() for c in self._config.target_classes} if self._config.target_classes else None

        h, w = frame.shape[:2]
        t0 = time.perf_counter()
        with self._infer_lock:
            results = self._model.predict(
                source=frame,
                conf=conf,
                iou=iou,
                imgsz=imgsz,
                device=self._device_used,
                verbose=False,
            )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        now = datetime.now(timezone.utc)

        boxes_out: List[DetectionBox] = []
        if results and len(results) > 0:
            r = results[0]
            if r.boxes is not None and len(r.boxes) > 0:
                xyxy_list = r.boxes.xyxy.cpu().numpy()
                conf_list = r.boxes.conf.cpu().numpy()
                cls_list = r.boxes.cls.cpu().numpy()
                for xyxy, score, cls_id_raw in zip(xyxy_list, conf_list, cls_list):
                    cid = int(cls_id_raw)
                    label = self._class_names.get(cid, str(cid)).lower()
                    if allowed is not None and label not in allowed:
                        continue
                    x1, y1, x2, y2 = [int(max(0, round(float(v)))) for v in xyxy]
                    x2 = min(w, x2)
                    y2 = min(h, y2)
                    boxes_out.append(
                        DetectionBox(
                            label=label,
                            class_id=cid,
                            confidence=float(score),
                            bbox=[x1, y1, x2, y2],
                            bbox_norm=[x1 / max(w, 1), y1 / max(h, 1), x2 / max(w, 1), y2 / max(h, 1)],
                        )
                    )

        self._last_inference_at = now
        self._last_inference_ms = round(elapsed_ms, 2)
        self._total_inferences += 1

        return InferenceResult(
            detections=boxes_out,
            inference_ms=round(elapsed_ms, 2),
            timestamp=now,
            model_name=Path(self._config.model_path).name,
            device=self._device_used,
        )

    def annotate_frame(
        self,
        frame: np.ndarray,
        detections: List[DetectionBox],
        camera_name: str,
        ai_active: bool,
        detection_state: str = "clear",
        timestamp: Optional[datetime] = None,
    ) -> np.ndarray:
        """Render bounding boxes, model confidence, camera name, timestamp, and AI status."""
        out = frame.copy()
        h, w = out.shape[:2]
        ts_str = (timestamp or datetime.now(timezone.utc)).astimezone().strftime("%Y-%m-%d %H:%M:%S")

        for det in detections:
            x1, y1, x2, y2 = det.bbox
            if det.label == "fire":
                color = (36, 36, 239)  # Red (BGR)
            elif det.label == "smoke":
                color = (11, 158, 245)  # Amber (BGR)
            else:
                color = (180, 180, 180)
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
            label_text = f"{det.label.upper()} {det.confidence * 100:.1f}%"
            (tw, th), _ = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            top_y = max(y1, th + 10)
            cv2.rectangle(out, (x1, top_y - th - 8), (x1 + tw + 10, top_y), color, -1)
            cv2.putText(out, label_text, (x1 + 5, top_y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

        # Top HUD overlay bar
        overlay = out.copy()
        cv2.rectangle(overlay, (0, 0), (w, 34), (15, 23, 42), -1)
        cv2.addWeighted(overlay, 0.72, out, 0.28, 0, out)

        status_color = (74, 222, 128) if ai_active else (148, 163, 184)
        status_text = "AI ACTIVE" if ai_active else "AI STOPPED"
        if detection_state == "confirmed":
            status_color = (68, 68, 239)
            status_text = "FIRE CONFIRMED"
        elif detection_state == "detected":
            status_color = (11, 158, 245)
            status_text = "VERIFYING"

        cv2.putText(out, f"{camera_name}", (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (248, 250, 252), 1, cv2.LINE_AA)
        cv2.putText(out, f"[{status_text}]", (max(160, w // 2 - 60), 22), cv2.FONT_HERSHEY_SIMPLEX, 0.52, status_color, 2, cv2.LINE_AA)
        (tsw, _), _ = cv2.getTextSize(ts_str, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
        cv2.putText(out, ts_str, (max(10, w - tsw - 10), 22), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (203, 213, 225), 1, cv2.LINE_AA)
        return out

    def gpu_info(self) -> Dict[str, Any]:
        info: Dict[str, Any] = {
            "cuda_available": False,
            "device_name": None,
            "memory_total_mb": None,
            "memory_used_mb": None,
            "memory_free_mb": None,
        }
        try:
            import torch
            if torch.cuda.is_available():
                info["cuda_available"] = True
                info["device_name"] = torch.cuda.get_device_name(0)
                free_b, total_b = torch.cuda.mem_get_info(0)
                info["memory_total_mb"] = round(total_b / (1024 * 1024), 1)
                info["memory_free_mb"] = round(free_b / (1024 * 1024), 1)
                info["memory_used_mb"] = round((total_b - free_b) / (1024 * 1024), 1)
        except Exception as exc:
            info["error"] = str(exc)
        return info

    def status_snapshot(self) -> Dict[str, Any]:
        resolved = self.resolve_path(self._config.model_path)
        return {
            "status": self._status,
            "error": self._error,
            "configured_path": self._config.model_path,
            "resolved_path": str(resolved),
            "file_exists": resolved.exists(),
            "device_requested": self._config.device,
            "device_used": self._device_used,
            "task": self._task,
            "classes": self._class_names,
            "confidence_threshold": self._config.confidence_threshold,
            "iou_threshold": self._config.iou_threshold,
            "imgsz": self._config.imgsz,
            "target_classes": self._config.target_classes,
            "alert_classes": self._config.alert_classes,
            "inference_fps": self._config.inference_fps,
            "confirm_consecutive_frames": self._config.confirm_consecutive_frames,
            "confirm_window_seconds": self._config.confirm_window_seconds,
            "clear_consecutive_seconds": self._config.clear_consecutive_seconds,
            "last_inference_at": self._last_inference_at.isoformat() if self._last_inference_at else None,
            "last_inference_ms": self._last_inference_ms,
            "total_inferences": self._total_inferences,
            "gpu": self.gpu_info(),
        }


yolo_engine = YOLOFireEngine()
