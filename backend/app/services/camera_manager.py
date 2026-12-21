"""Camera discovery (USB/webcam/ONVIF) and isolated per-camera capture + YOLO26 workers."""

from __future__ import annotations

import logging
import os
import re
import socket
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse, urlunparse

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_secret, mask_stream_url
from app.db.database import SessionLocal
from app.db.models import Camera, CameraCredential, NotificationPreference, User, UserPermission
from app.services.event_manager import event_manager
from app.services.notifications import ws_manager
from app.services.yolo_engine import DetectionBox, yolo_engine

logger = logging.getLogger(__name__)


def build_authenticated_source(
    camera_type: str,
    url: Optional[str],
    device_index: Optional[int],
    username: Optional[str],
    password: Optional[str],
) -> Any:
    """Construct OpenCV VideoCapture source in memory only (never logged)."""
    if camera_type in ("usb", "webcam"):
        return int(device_index if device_index is not None else 0)
    raw_url = (url or "").strip()
    if not raw_url:
        raise ValueError("Camera connection URL is required for network cameras.")
    if username and password and "://" in raw_url:
        parsed = urlparse(raw_url)
        if not parsed.username:
            netloc = f"{quote(username, safe='')}:{quote(password, safe='')}@{parsed.hostname}"
            if parsed.port:
                netloc = f"{netloc}:{parsed.port}"
            raw_url = urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))
    return raw_url


def _check_network_reachable(source: str, timeout: float = 2.5) -> None:
    """Fast TCP reachability pre-check so unreachable RTSP/HTTP cameras never stall FFmpeg/OpenCV."""
    parsed = urlparse(source)
    if parsed.scheme.lower() not in ("rtsp", "rtsps", "http", "https", "onvif"):
        return
    host = parsed.hostname
    if not host:
        return
    default_ports = {"rtsp": 554, "rtsps": 322, "http": 80, "https": 443, "onvif": 80}
    port = parsed.port or default_ports.get(parsed.scheme.lower(), 554)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return
    except OSError as exc:
        raise ConnectionError(f"Camera endpoint {host}:{port} unreachable ({exc})") from exc


# Ensure OpenCV FFmpeg RTSP backend uses bounded timeouts instead of stalling indefinitely
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;5000000|rw_timeout;5000000")


def _looks_like_auth_error(err_msg: str, camera_type: str = "") -> bool:
    if camera_type in ("usb", "webcam", "video_file"):
        return False
    lowered = (err_msg or "").lower()
    return any(k in lowered for k in ("401", "403", "unauthorized", "authentication failed", "invalid credential", "forbidden"))


def discover_local_webcams(max_index: int = 5) -> List[Dict[str, Any]]:
    """Probe authorized local USB/laptop camera indices via OpenCV."""
    found: List[Dict[str, Any]] = []
    backend = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY
    for idx in range(max_index):
        cap = None
        try:
            cap = cv2.VideoCapture(idx, backend)
            if not cap.isOpened():
                cap.release()
                cap = cv2.VideoCapture(idx)
            if cap.isOpened():
                ok, _frame = cap.read()
                w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                found.append(
                    {
                        "name": f"Local Camera #{idx}" + (f" ({w}x{h})" if w and h else ""),
                        "connection_type": "webcam" if idx == 0 else "usb",
                        "ip_address": None,
                        "port": None,
                        "device_index": idx,
                        "suggested_url": None,
                        "status": "available" if ok else "detected_no_frame",
                        "source": "backend_local",
                        "requires_credentials": False,
                        "notes": "OS camera permission required before live capture.",
                    }
                )
        except Exception as exc:
            logger.debug("Webcam probe failed for index %s: %s", idx, exc)
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
    return found


def discover_onvif_cameras(timeout: float = 2.5) -> List[Dict[str, Any]]:
    """Discover compatible ONVIF cameras on the authorized local network using WS-Discovery."""
    found: List[Dict[str, Any]] = []
    try:
        from wsdiscovery.discovery import ThreadedWSDiscovery
        from wsdiscovery import QName

        wsd = ThreadedWSDiscovery()
        wsd.start()
        try:
            services = wsd.searchServices(
                types=[QName("http://www.onvif.org/ver10/network/wsdl", "NetworkVideoTransmitter")],
                timeout=timeout,
            )
            seen = set()
            for svc in services:
                for xaddr in svc.getXAddrs() or []:
                    parsed = urlparse(xaddr)
                    host = parsed.hostname or ""
                    port = parsed.port or 80
                    if not host or (host, port) in seen:
                        continue
                    seen.add((host, port))
                    found.append(
                        {
                            "name": f"ONVIF Camera ({host})",
                            "connection_type": "onvif",
                            "ip_address": host,
                            "port": port,
                            "device_index": None,
                            "suggested_url": f"rtsp://{host}:554/stream1",
                            "status": "available",
                            "source": "onvif_ws_discovery",
                            "requires_credentials": True,
                            "notes": f"Discovered via ONVIF endpoint {xaddr}. Verify RTSP path & credentials.",
                        }
                    )
        finally:
            wsd.stop()
    except Exception as exc:
        logger.info("ONVIF WS-Discovery skipped/unavailable: %s", exc)
    return found


def make_placeholder_frame(camera_name: str, status: str, detail: str = "") -> bytes:
    """Create a clean diagnostic JPEG frame when a stream is connecting or unavailable."""
    img = np.full((480, 854, 3), (30, 23, 15), dtype=np.uint8)
    cv2.rectangle(img, (24, 24), (830, 456), (65, 50, 35), 2)
    cv2.putText(img, camera_name, (48, 210), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (248, 250, 252), 2, cv2.LINE_AA)
    cv2.putText(img, f"STATUS: {status.upper()}", (48, 255), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (11, 158, 245), 2, cv2.LINE_AA)
    if detail:
        cv2.putText(img, detail[:72], (48, 295), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 190, 205), 1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    return buf.tobytes() if ok else b""


class CameraWorker:
    """Isolated capture + YOLO26 inference thread for a single camera."""

    def __init__(self, camera_id: int, owner_id: int, camera_name: str, camera_location: str) -> None:
        self.camera_id = camera_id
        self.owner_id = owner_id
        self.camera_name = camera_name
        self.camera_location = camera_location
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._frame_lock = threading.Lock()
        self._latest_jpeg: bytes = make_placeholder_frame(camera_name, "connecting")
        self._frame_seq: int = 0
        self._latest_detections: List[Dict[str, Any]] = []
        self._infer_lock = threading.Lock()
        self._infer_in_flight: bool = False
        self._last_detections: List[DetectionBox] = []
        self._last_det_state: str = "clear"
        self._last_infer_ok: bool = False
        self._status: str = "connecting"
        self._ai_active: bool = False
        self._last_error: Optional[str] = None
        self._last_frame_at: Optional[datetime] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name=f"cam-worker-{self.camera_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4.0)
        self._ai_active = False
        self._status = "disconnected"
        event_manager.reset_camera(self.camera_id)

    def get_latest_jpeg(self) -> bytes:
        with self._frame_lock:
            return self._latest_jpeg

    def get_latest_jpeg_with_seq(self) -> tuple[bytes, int]:
        with self._frame_lock:
            return self._latest_jpeg, self._frame_seq

    def _run_async_inference(self, frame: np.ndarray, params: Dict[str, Any]) -> None:
        """Execute YOLO26 inference off the capture thread so live streaming stays smooth."""
        try:
            if not yolo_engine.ensure_loaded():
                self._ai_active = False
                return
            res = yolo_engine.infer(frame, conf_override=params["conf_override"])
            detections = res.detections
            with self._infer_lock:
                cur_state = self._last_det_state
            annotated = yolo_engine.annotate_frame(
                frame=frame,
                detections=detections,
                camera_name=self.camera_name,
                ai_active=True,
                detection_state=cur_state,
                timestamp=res.timestamp,
            )
            new_state = event_manager.process_detections(
                camera_id=self.camera_id,
                owner_id=self.owner_id,
                camera_name=self.camera_name,
                camera_location=self.camera_location,
                alarm_muted=bool(params["alarm_muted"]),
                detections=detections,
                annotated_frame=annotated,
                model_name=res.model_name,
                alert_classes_override=params["alert_classes"],
            )
            with self._infer_lock:
                self._last_detections = detections
                self._last_det_state = new_state
                self._last_infer_ok = True
            self._ai_active = True
        except Exception as exc:
            logger.warning("Inference error on camera %s: %s", self.camera_id, exc)
            self._ai_active = False
        finally:
            with self._infer_lock:
                self._infer_in_flight = False

    def inject_agent_frame(self, jpeg_bytes: bytes, detections: List[Dict[str, Any]]) -> None:
        with self._frame_lock:
            self._latest_jpeg = jpeg_bytes
            self._frame_seq += 1
            self._latest_detections = detections
            self._last_frame_at = datetime.now(timezone.utc)
            self._status = "connected"
            self._ai_active = True

    def _update_db_status(self, status: str, ai_active: bool, error: Optional[str] = None, inferred: bool = False) -> None:
        self._status = status
        self._ai_active = ai_active
        self._last_error = error
        db: Session = SessionLocal()
        try:
            cam = db.get(Camera, self.camera_id)
            if cam:
                cam.connection_status = status
                cam.ai_active = ai_active
                cam.last_error = mask_stream_url(error)[:500] if error else None
                if self._last_frame_at:
                    cam.last_frame_at = self._last_frame_at
                if inferred:
                    cam.last_inference_at = datetime.now(timezone.utc)
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

        ws_manager.broadcast_to_user_threadsafe(
            self.owner_id,
            {
                "type": "camera_status",
                "camera_id": self.camera_id,
                "connection_status": status,
                "ai_active": ai_active,
                "last_error": mask_stream_url(error) if error else None,
            },
            include_admins=False,
        )

    def _load_runtime_params(self) -> Optional[Dict[str, Any]]:
        db: Session = SessionLocal()
        try:
            cam = db.get(Camera, self.camera_id)
            if not cam:
                return None
            owner = db.get(User, cam.owner_id)
            if not owner or owner.status != "active":
                return {"blocked": True, "reason": "Account is not active."}
            perms = db.scalar(select(UserPermission).where(UserPermission.user_id == cam.owner_id))
            prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == cam.owner_id))
            cred = db.scalar(select(CameraCredential).where(CameraCredential.camera_id == cam.id))
            raw_url = decrypt_secret(cred.encrypted_url) if cred else None
            username = decrypt_secret(cred.encrypted_username) if cred else None
            password = decrypt_secret(cred.encrypted_password) if cred else None
            self.camera_name = cam.name
            self.camera_location = cam.location
            alert_classes = list(yolo_engine.config.alert_classes or ["fire"])
            if prefs and prefs.alert_on_smoke and "smoke" not in alert_classes:
                alert_classes.append("smoke")
            return {
                "blocked": False,
                "camera_type": cam.camera_type,
                "device_index": cam.device_index,
                "raw_url": raw_url,
                "username": username,
                "password": password,
                "conf_override": cam.confidence_threshold,
                "target_fps": cam.target_fps,
                "alarm_muted": cam.alarm_muted,
                "fire_detection_enabled": perms is None or perms.fire_detection,
                "alert_classes": alert_classes,
            }
        finally:
            db.close()

    def _run(self) -> None:
        s = get_settings()
        retries = 0
        max_retries = s.camera_reconnect_max_retries
        base_delay = s.camera_reconnect_base_delay
        max_delay = s.camera_reconnect_max_delay

        while not self._stop_event.is_set():
            params = self._load_runtime_params()
            if params is None:
                self._update_db_status("disconnected", False, "Camera removed.")
                return
            if params.get("blocked"):
                self._update_db_status("disconnected", False, params.get("reason", "Access blocked."))
                return

            if retries > 0:
                self._update_db_status("reconnecting", False, f"Reconnect attempt {retries}/{max_retries}...")
            else:
                self._update_db_status("connecting", False, None)

            try:
                source = build_authenticated_source(
                    camera_type=params["camera_type"],
                    url=params["raw_url"],
                    device_index=params["device_index"],
                    username=params["username"],
                    password=params["password"],
                )
            except Exception as exc:
                self._update_db_status("stream_unavailable", False, str(exc))
                with self._frame_lock:
                    self._latest_jpeg = make_placeholder_frame(self.camera_name, "stream unavailable", str(exc))
                return

            cap = None
            try:
                if isinstance(source, str):
                    _check_network_reachable(source, timeout=2.0)
                if params["camera_type"] in ("usb", "webcam") and hasattr(cv2, "CAP_DSHOW"):
                    cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
                    if not cap.isOpened():
                        cap.release()
                        cap = cv2.VideoCapture(source)
                else:
                    cap = cv2.VideoCapture(source)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

                if not cap.isOpened():
                    if params["camera_type"] in ("usb", "webcam"):
                        raise ConnectionError(
                            f"Unable to open local camera index {source}. "
                            "Check Windows camera permission, close other apps using the camera, or try Device Index 0."
                        )
                    raise ConnectionError("Unable to open video stream. Verify the stream URL, network reachability, and camera settings.")

                retries = 0
                ai_allowed = bool(params["fire_detection_enabled"]) and yolo_engine.ensure_loaded()
                self._update_db_status("connected", ai_allowed, None if ai_allowed or not params["fire_detection_enabled"] else yolo_engine.status_snapshot().get("error"))

                last_infer_mono = 0.0
                last_detections: List[DetectionBox] = []
                last_det_state = "clear"
                last_status_db_sync = time.monotonic()
                consecutive_read_failures = 0

                while not self._stop_event.is_set():
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        consecutive_read_failures += 1
                        if params["camera_type"] == "video_file" and consecutive_read_failures == 1:
                            # Loop local test video smoothly
                            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            continue
                        if consecutive_read_failures >= 5:
                            raise ConnectionError("Stream stopped delivering video frames.")
                        time.sleep(0.1)
                        continue

                    consecutive_read_failures = 0
                    self._last_frame_at = datetime.now(timezone.utc)

                    # Resize very large frames to cap memory/CPU/bandwidth while keeping clarity
                    fh, fw = frame.shape[:2]
                    if fw > 960:
                        scale = 960.0 / fw
                        frame = cv2.resize(frame, (960, int(fh * scale)), interpolation=cv2.INTER_AREA)

                    fps = float(params["target_fps"] or yolo_engine.config.inference_fps or 5.0)
                    interval = 1.0 / max(0.5, min(fps, 30.0))
                    now_mono = time.monotonic()

                    # Run YOLO26 inference asynchronously so live video capture never stalls or buffers
                    if params["fire_detection_enabled"] and (now_mono - last_infer_mono) >= interval:
                        with self._infer_lock:
                            busy = self._infer_in_flight
                            if not busy:
                                self._infer_in_flight = True
                                last_infer_mono = now_mono
                        if not busy:
                            frame_copy = frame.copy()
                            threading.Thread(
                                target=self._run_async_inference,
                                args=(frame_copy, params),
                                name=f"cam-infer-{self.camera_id}",
                                daemon=True,
                            ).start()
                    elif not params["fire_detection_enabled"]:
                        self._ai_active = False

                    with self._infer_lock:
                        cur_detections = list(self._last_detections)
                        cur_det_state = self._last_det_state
                        did_infer = self._last_infer_ok
                        if did_infer:
                            self._last_infer_ok = False

                    display_frame = yolo_engine.annotate_frame(
                        frame=frame,
                        detections=cur_detections,
                        camera_name=self.camera_name,
                        ai_active=self._ai_active,
                        detection_state=cur_det_state,
                        timestamp=self._last_frame_at,
                    )
                    ok_enc, buf = cv2.imencode(".jpg", display_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
                    if ok_enc:
                        with self._frame_lock:
                            self._latest_jpeg = buf.tobytes()
                            self._frame_seq += 1
                            self._latest_detections = [d.to_dict() for d in cur_detections]

                    if did_infer and (now_mono - last_status_db_sync) >= 5.0:
                        last_status_db_sync = now_mono
                        self._update_db_status("connected", self._ai_active, None, inferred=True)

                    # Only pace looping test video files; live RTSP/webcams pace naturally on cap.read()
                    if params["camera_type"] == "video_file":
                        time.sleep(0.03)

            except Exception as exc:
                safe_err = mask_stream_url(str(exc))
                is_auth = _looks_like_auth_error(safe_err, params["camera_type"])
                status = "auth_failed" if is_auth else "stream_unavailable"
                self._update_db_status(status, False, safe_err)
                with self._frame_lock:
                    self._latest_jpeg = make_placeholder_frame(self.camera_name, status.replace("_", " "), safe_err)
                if is_auth:
                    logger.warning("Camera %s authentication failed; stopping reconnect loop.", self.camera_id)
                    return
                retries += 1
                if retries > max_retries:
                    logger.warning("Camera %s exceeded max retries (%s).", self.camera_id, max_retries)
                    self._update_db_status("disconnected", False, f"Max reconnect retries exceeded: {safe_err}")
                    return
                delay = min(max_delay, base_delay * (2 ** min(retries - 1, 5)))
                self._stop_event.wait(delay)
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass

        self._update_db_status("disconnected", False, None)


class CameraManager:
    """Manages active per-camera workers, concurrency caps, and recovery on backend restart."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._workers: Dict[int, CameraWorker] = {}

    def start_camera(self, camera: Camera) -> tuple[bool, str]:
        s = get_settings()
        with self._lock:
            existing = self._workers.get(camera.id)
            if existing and existing._thread and existing._thread.is_alive():
                return True, "Camera monitoring is already active."
            active_count = sum(1 for w in self._workers.values() if w._thread and w._thread.is_alive())
            if active_count >= s.max_concurrent_cameras:
                return False, f"System concurrency limit reached ({s.max_concurrent_cameras} active streams)."
            worker = CameraWorker(camera.id, camera.owner_id, camera.name, camera.location)
            self._workers[camera.id] = worker
            worker.start()
        return True, "Camera monitoring started."

    def stop_camera(self, camera_id: int) -> None:
        with self._lock:
            worker = self._workers.pop(camera_id, None)
        if worker:
            worker.stop()
        else:
            event_manager.reset_camera(camera_id)

    def stop_user_cameras(self, user_id: int) -> int:
        to_stop: List[CameraWorker] = []
        with self._lock:
            for cid in list(self._workers.keys()):
                if self._workers[cid].owner_id == user_id:
                    to_stop.append(self._workers.pop(cid))
        for w in to_stop:
            w.stop()
        return len(to_stop)

    def stop_all(self) -> None:
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
        for w in workers:
            w.stop()

    def get_frame(self, camera_id: int, camera_name: str = "Camera", status: str = "disconnected") -> bytes:
        with self._lock:
            worker = self._workers.get(camera_id)
        if worker:
            return worker.get_latest_jpeg()
        return make_placeholder_frame(camera_name, status, "Start monitoring to view live video feed.")

    def get_frame_with_seq(
        self, camera_id: int, camera_name: str = "Camera", status: str = "disconnected"
    ) -> tuple[bytes, int]:
        with self._lock:
            worker = self._workers.get(camera_id)
        if worker:
            return worker.get_latest_jpeg_with_seq()
        return make_placeholder_frame(camera_name, status, "Start monitoring to view live video feed."), -1

    def ingest_agent_frame(self, camera_id: int, owner_id: int, camera_name: str, camera_location: str, jpeg_bytes: bytes, detections: List[Dict[str, Any]]) -> None:
        with self._lock:
            worker = self._workers.get(camera_id)
            if not worker:
                worker = CameraWorker(camera_id, owner_id, camera_name, camera_location)
                self._workers[camera_id] = worker
            worker.inject_agent_frame(jpeg_bytes, detections)

    def active_worker_count(self) -> int:
        with self._lock:
            return sum(1 for w in self._workers.values() if w._thread and w._thread.is_alive())

    def recover_monitoring(self) -> int:
        """Resume monitoring for cameras marked monitoring_desired=True after backend restart."""
        db: Session = SessionLocal()
        started = 0
        try:
            cams = db.scalars(
                select(Camera).where(Camera.monitoring_desired.is_(True))
            ).all()
            for cam in cams:
                if cam.agent_id is not None:
                    # Remote agent manages its own stream
                    continue
                owner = db.get(User, cam.owner_id)
                if owner and owner.status == "active":
                    ok, _ = self.start_camera(cam)
                    if ok:
                        started += 1
                else:
                    cam.monitoring_desired = False
                    cam.ai_active = False
                    cam.connection_status = "disconnected"
            db.commit()
        except Exception:
            logger.exception("Error recovering camera monitoring state on startup")
        finally:
            db.close()
        if started:
            logger.info("Recovered monitoring for %s camera(s) on startup.", started)
        return started


camera_manager = CameraManager()
