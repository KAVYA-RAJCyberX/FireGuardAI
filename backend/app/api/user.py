"""User profile, dashboard summary, subscription, and password update endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, serialize_user
from app.core.security import hash_password, validate_password_strength, verify_password
from app.db.database import get_db
from app.db.models import Camera, DetectionEvent, User, UserCameraLimit
from app.schemas.schemas import ChangePasswordRequest, GenericMessage, ProfileUpdateRequest

router = APIRouter(prefix="/api/user", tags=["User"])


@router.get("/dashboard")
def user_dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lim = db.scalar(select(UserCameraLimit).where(UserCameraLimit.user_id == user.id))
    allocated = lim.max_cameras if lim else 2
    cams = db.scalars(select(Camera).where(Camera.owner_id == user.id)).all()
    connected = sum(1 for c in cams if c.connection_status == "connected")
    monitoring = sum(1 for c in cams if c.ai_active)
    disconnected = sum(1 for c in cams if c.connection_status != "connected")

    active_alerts = db.scalar(
        select(func.count(DetectionEvent.id)).where(
            DetectionEvent.owner_id == user.id,
            DetectionEvent.status == "confirmed",
        )
    ) or 0

    recent_events = db.scalars(
        select(DetectionEvent)
        .where(DetectionEvent.owner_id == user.id)
        .order_by(DetectionEvent.detected_at.desc())
        .limit(8)
    ).all()

    cam_map = {c.id: c for c in cams}
    return {
        "stats": {
            "allocated_cameras": allocated,
            "total_cameras": len(cams),
            "connected_cameras": connected,
            "active_monitoring": monitoring,
            "disconnected_cameras": disconnected,
            "active_fire_alerts": active_alerts,
        },
        "recent_events": [
            {
                "id": e.id,
                "camera_id": e.camera_id,
                "camera_name": cam_map[e.camera_id].name if e.camera_id in cam_map else "Unknown",
                "camera_location": cam_map[e.camera_id].location if e.camera_id in cam_map else "",
                "status": e.status,
                "label": e.label,
                "confidence": e.confidence,
                "peak_confidence": e.peak_confidence,
                "acknowledged": e.acknowledged,
                "snapshot_filename": e.snapshot_filename,
                "detected_at": e.detected_at.isoformat(),
            }
            for e in recent_events
        ],
    }


@router.put("/profile")
def update_profile(payload: ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.company_name is not None:
        user.company_name = payload.company_name.strip()
    db.commit()
    db.refresh(user)
    return serialize_user(db, user)


@router.post("/change-password", response_model=GenericMessage)
def change_password(payload: ChangePasswordRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    pw_err = validate_password_strength(payload.new_password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return GenericMessage(message="Password updated successfully.")
