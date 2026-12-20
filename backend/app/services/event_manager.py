"""Per-camera fire detection event state machine to prevent single-frame false alarms.

States:
- clear: No active alert-class detection.
- detected: Candidate fire hit(s) seen, awaiting consecutive-frame / time confirmation.
- confirmed: Alert confirmed, DB event stored, snapshot saved, alarm + notifications sent.
- cleared: Previously confirmed event cleared after quiet period with no detections.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.database import SessionLocal
from app.db.models import Camera, DetectionEvent, NotificationPreference, UserPermission
from app.services.notifications import notification_service, ws_manager
from app.services.yolo_engine import DetectionBox, yolo_engine

logger = logging.getLogger(__name__)


@dataclass
class CameraEventState:
    status: str = "clear"  # clear | detected | confirmed
    consecutive_hits: int = 0
    first_hit_mono: Optional[float] = None
    last_hit_mono: Optional[float] = None
    peak_confidence: float = 0.0
    latest_confidence: Optional[float] = None
    latest_label: Optional[str] = None
    active_event_id: Optional[int] = None
    hit_timestamps: List[float] = field(default_factory=list)


class DetectionEventManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: Dict[int, CameraEventState] = {}

    def get_state(self, camera_id: int) -> CameraEventState:
        with self._lock:
            st = self._states.get(camera_id)
            if not st:
                return CameraEventState()
            return CameraEventState(
                status=st.status,
                consecutive_hits=st.consecutive_hits,
                first_hit_mono=st.first_hit_mono,
                last_hit_mono=st.last_hit_mono,
                peak_confidence=st.peak_confidence,
                latest_confidence=st.latest_confidence,
                latest_label=st.latest_label,
                active_event_id=st.active_event_id,
            )

    def reset_camera(self, camera_id: int) -> None:
        with self._lock:
            self._states.pop(camera_id, None)

    def _save_snapshot(self, camera_id: int, annotated_frame: np.ndarray) -> Optional[str]:
        s = get_settings()
        snap_dir = Path(s.snapshot_dir)
        snap_dir.mkdir(parents=True, exist_ok=True)
        fname = f"cam{camera_id}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
        out_path = snap_dir / fname
        try:
            cv2.imwrite(str(out_path), annotated_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            return fname
        except Exception as exc:
            logger.warning("Failed to save snapshot for camera %s: %s", camera_id, exc)
            return None

    def process_detections(
        self,
        camera_id: int,
        owner_id: int,
        camera_name: str,
        camera_location: str,
        alarm_muted: bool,
        detections: List[DetectionBox],
        annotated_frame: Optional[np.ndarray],
        model_name: str,
        alert_classes_override: Optional[List[str]] = None,
    ) -> str:
        """Update state machine for a camera and persist/emit confirmed or cleared events."""
        cfg = yolo_engine.config
        alert_classes = {c.lower() for c in (alert_classes_override or cfg.alert_classes or ["fire"])}
        now_mono = time.monotonic()
        now_utc = datetime.now(timezone.utc)

        matching = [d for d in detections if d.label.lower() in alert_classes]
        top_det = max(matching, key=lambda d: d.confidence) if matching else None

        action = "none"
        event_id_to_update: Optional[int] = None
        state_copy: Optional[CameraEventState] = None

        with self._lock:
            st = self._states.setdefault(camera_id, CameraEventState())

            if top_det is not None:
                # Prune hits outside confirmation window
                cutoff = now_mono - max(0.5, cfg.confirm_window_seconds)
                st.hit_timestamps = [t for t in st.hit_timestamps if t >= cutoff]
                st.hit_timestamps.append(now_mono)

                st.consecutive_hits = len(st.hit_timestamps)
                st.last_hit_mono = now_mono
                st.latest_confidence = top_det.confidence
                st.latest_label = top_det.label
                st.peak_confidence = max(st.peak_confidence, top_det.confidence)

                if st.status == "clear":
                    st.status = "detected"
                    st.first_hit_mono = now_mono
                    action = "detected_update"
                elif st.status == "detected":
                    if st.consecutive_hits >= max(1, cfg.confirm_consecutive_frames):
                        st.status = "confirmed"
                        action = "confirm"
                    else:
                        action = "detected_update"
                elif st.status == "confirmed":
                    event_id_to_update = st.active_event_id
                    action = "confirmed_update"
            else:
                st.latest_confidence = detections[0].confidence if detections else None
                st.latest_label = detections[0].label if detections else None
                if st.status == "detected":
                    # Reset candidate if quiet beyond confirmation window
                    if st.last_hit_mono is None or (now_mono - st.last_hit_mono) > cfg.confirm_window_seconds:
                        st.status = "clear"
                        st.consecutive_hits = 0
                        st.hit_timestamps.clear()
                        st.peak_confidence = 0.0
                        action = "candidate_reset"
                elif st.status == "confirmed":
                    if st.last_hit_mono is not None and (now_mono - st.last_hit_mono) >= cfg.clear_consecutive_seconds:
                        event_id_to_update = st.active_event_id
                        st.status = "clear"
                        st.consecutive_hits = 0
                        st.hit_timestamps.clear()
                        st.peak_confidence = 0.0
                        st.active_event_id = None
                        action = "clear"

            state_copy = CameraEventState(
                status=st.status,
                consecutive_hits=st.consecutive_hits,
                peak_confidence=st.peak_confidence,
                latest_confidence=st.latest_confidence,
                latest_label=st.latest_label,
                active_event_id=st.active_event_id,
            )

        # Persist changes outside the in-memory lock
        if action == "confirm" and top_det is not None:
            self._handle_confirm(
                camera_id=camera_id,
                owner_id=owner_id,
                camera_name=camera_name,
                camera_location=camera_location,
                alarm_muted=alarm_muted,
                top_det=top_det,
                all_detections=detections,
                peak_confidence=state_copy.peak_confidence,
                hits=state_copy.consecutive_hits,
                annotated_frame=annotated_frame,
                model_name=model_name,
                now_utc=now_utc,
            )
        elif action == "confirmed_update" and event_id_to_update and top_det is not None:
            self._handle_confirmed_update(event_id_to_update, state_copy.peak_confidence, state_copy.consecutive_hits)
        elif action == "clear" and event_id_to_update:
            self._handle_clear(event_id_to_update, owner_id, camera_id, camera_name, now_utc)
        elif action in ("detected_update", "candidate_reset"):
            ws_manager.broadcast_to_user_threadsafe(
                owner_id,
                {
                    "type": "detection_state",
                    "camera_id": camera_id,
                    "camera_name": camera_name,
                    "state": state_copy.status,
                    "label": state_copy.latest_label,
                    "confidence": state_copy.latest_confidence,
                    "consecutive_hits": state_copy.consecutive_hits,
                },
                include_admins=False,
            )

        return state_copy.status

    def _handle_confirm(
        self,
        camera_id: int,
        owner_id: int,
        camera_name: str,
        camera_location: str,
        alarm_muted: bool,
        top_det: DetectionBox,
        all_detections: List[DetectionBox],
        peak_confidence: float,
        hits: int,
        annotated_frame: Optional[np.ndarray],
        model_name: str,
        now_utc: datetime,
    ) -> None:
        db: Session = SessionLocal()
        try:
            perms = db.scalar(select(UserPermission).where(UserPermission.user_id == owner_id))
            prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == owner_id))
            record_events = perms is None or perms.event_recording
            save_snaps = (perms is None or perms.evidence_snapshots) and (prefs is None or prefs.save_snapshots)

            snap_file = None
            if save_snaps and annotated_frame is not None:
                snap_file = self._save_snapshot(camera_id, annotated_frame)

            if not record_events:
                ws_manager.broadcast_to_user_threadsafe(
                    owner_id,
                    {
                        "type": "fire_alert",
                        "event": {
                            "id": None,
                            "camera_id": camera_id,
                            "camera_name": camera_name,
                            "camera_location": camera_location,
                            "status": "confirmed",
                            "label": top_det.label,
                            "confidence": top_det.confidence,
                            "peak_confidence": peak_confidence,
                            "detected_at": now_utc.isoformat(),
                            "confirmed_at": now_utc.isoformat(),
                            "snapshot_filename": snap_file,
                            "muted": alarm_muted,
                            "audible_alarm": not alarm_muted,
                        },
                        "title": f"FIRE ALERT! ({top_det.label.upper()})",
                        "body": f"Fire detected on {camera_name} ({camera_location}).",
                    },
                )
                return

            event = DetectionEvent(
                owner_id=owner_id,
                camera_id=camera_id,
                status="confirmed",
                label=top_det.label,
                confidence=round(top_det.confidence, 4),
                peak_confidence=round(peak_confidence, 4),
                consecutive_hits=hits,
                bboxes_json=[d.to_dict() for d in all_detections],
                snapshot_filename=snap_file,
                model_name=model_name,
                detected_at=now_utc,
                confirmed_at=now_utc,
            )
            db.add(event)
            db.commit()
            db.refresh(event)

            with self._lock:
                if camera_id in self._states:
                    self._states[camera_id].active_event_id = event.id

            notification_service.dispatch_fire_alert(
                db=db,
                event=event,
                camera_name=camera_name,
                camera_location=camera_location,
                alarm_muted=alarm_muted,
            )
            logger.warning(
                "FIRE CONFIRMED camera_id=%s name='%s' label=%s conf=%.3f event_id=%s",
                camera_id,
                camera_name,
                top_det.label,
                top_det.confidence,
                event.id,
            )
        except Exception:
            db.rollback()
            logger.exception("Error recording confirmed detection event for camera %s", camera_id)
        finally:
            db.close()

    def _handle_confirmed_update(self, event_id: int, peak_confidence: float, hits: int) -> None:
        db: Session = SessionLocal()
        try:
            event = db.get(DetectionEvent, event_id)
            if event and event.status == "confirmed":
                event.peak_confidence = max(event.peak_confidence, round(peak_confidence, 4))
                event.consecutive_hits = max(event.consecutive_hits, hits)
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

    def _handle_clear(
        self,
        event_id: int,
        owner_id: int,
        camera_id: int,
        camera_name: str,
        now_utc: datetime,
    ) -> None:
        db: Session = SessionLocal()
        try:
            event = db.get(DetectionEvent, event_id)
            if event and event.status == "confirmed":
                event.status = "cleared"
                event.cleared_at = now_utc
                db.commit()
            ws_manager.broadcast_to_user_threadsafe(
                owner_id,
                {
                    "type": "fire_cleared",
                    "event_id": event_id,
                    "camera_id": camera_id,
                    "camera_name": camera_name,
                    "cleared_at": now_utc.isoformat(),
                },
            )
            logger.info("Fire event %s cleared on camera_id=%s", event_id, camera_id)
        except Exception:
            db.rollback()
        finally:
            db.close()


event_manager = DetectionEventManager()
