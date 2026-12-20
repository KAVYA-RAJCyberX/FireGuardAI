"""Detection events history, acknowledge, mute, and tenant-scoped evidence snapshot endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import decode_token
from app.db.database import get_db
from app.db.models import Camera, DetectionEvent, NotificationPreference, User
from app.schemas.schemas import DetectionEventOut, EventAcknowledgeRequest, GenericMessage

router = APIRouter(prefix="/api/events", tags=["Detection Events"])


def _serialize_event(ev: DetectionEvent, cam: Optional[Camera]) -> DetectionEventOut:
    return DetectionEventOut(
        id=ev.id,
        owner_id=ev.owner_id,
        camera_id=ev.camera_id,
        camera_name=cam.name if cam else "Removed Camera",
        camera_location=cam.location if cam else "",
        status=ev.status,
        label=ev.label,
        confidence=ev.confidence,
        peak_confidence=ev.peak_confidence,
        consecutive_hits=ev.consecutive_hits,
        bboxes_json=ev.bboxes_json,
        snapshot_filename=ev.snapshot_filename,
        model_name=ev.model_name,
        acknowledged=ev.acknowledged,
        acknowledged_at=ev.acknowledged_at,
        notes=ev.notes,
        detected_at=ev.detected_at,
        confirmed_at=ev.confirmed_at,
        cleared_at=ev.cleared_at,
    )


@router.get("", response_model=List[DetectionEventOut])
def list_events(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    camera_id: Optional[int] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = select(DetectionEvent).where(DetectionEvent.owner_id == user.id)
    if status_filter:
        q = q.where(DetectionEvent.status == status_filter)
    if camera_id:
        q = q.where(DetectionEvent.camera_id == camera_id)
    events = db.scalars(q.order_by(DetectionEvent.detected_at.desc()).limit(limit)).all()
    cam_map = {c.id: c for c in db.scalars(select(Camera).where(Camera.owner_id == user.id)).all()}
    return [_serialize_event(e, cam_map.get(e.camera_id)) for e in events]


@router.post("/{event_id}/acknowledge", response_model=DetectionEventOut)
def acknowledge_event(
    event_id: int,
    payload: EventAcknowledgeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.get(DetectionEvent, event_id)
    if not ev or ev.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Detection event not found.")
    ev.acknowledged = True
    ev.acknowledged_by = user.id
    ev.acknowledged_at = datetime.now(timezone.utc)
    if payload.notes:
        ev.notes = payload.notes.strip()
    db.commit()
    db.refresh(ev)
    cam = db.get(Camera, ev.camera_id)
    return _serialize_event(ev, cam)


@router.post("/mute-alarm", response_model=GenericMessage)
def set_global_alarm_mute(
    muted: bool = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mute or unmute audible alarm UX without disabling fire detection."""
    prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
    if not prefs:
        prefs = NotificationPreference(user_id=user.id, email_address=user.email, alarm_muted=muted)
        db.add(prefs)
    else:
        prefs.alarm_muted = muted
    db.commit()
    return GenericMessage(
        message="Alarm audio muted. Fire detection remains ACTIVE." if muted else "Alarm audio unmuted."
    )


@router.get("/snapshots/{filename}")
def get_snapshot(
    filename: str,
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Serve evidence snapshot with tenant check (accepts short access token query param for <img>)."""
    if not token:
        raise HTTPException(status_code=401, detail="Token required to access snapshot.")
    try:
        payload = decode_token(token, expected_type="access")
        uid = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid token.")
    safe_name = Path(filename).name
    ev = db.scalar(select(DetectionEvent).where(DetectionEvent.snapshot_filename == safe_name))
    if not ev or ev.owner_id != uid:
        raise HTTPException(status_code=404, detail="Snapshot not found.")
    full_path = Path(get_settings().snapshot_dir) / safe_name
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="Snapshot file missing on disk.")
    return FileResponse(str(full_path), media_type="image/jpeg")
