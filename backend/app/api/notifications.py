"""Notifications, preferences, FCM mobile device token registration, test sends, and retry API."""

from __future__ import annotations

from datetime import datetime, timezone
import secrets
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.database import get_db
from app.db.models import DeviceToken, Notification, NotificationPreference, User
from app.schemas.schemas import (
    DeviceTokenRegisterRequest,
    GenericMessage,
    NotificationOut,
    NotificationPreferenceUpdate,
)
from app.services.notifications import notification_service

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("", response_model=List[NotificationOut])
def list_notifications(
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Notification)
        .where(Notification.owner_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    ).all()
    return [NotificationOut.model_validate(r, from_attributes=True) for r in rows]


@router.get("/service-status")
def service_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return notification_service.service_status(db=db, user_id=user.id)


@router.post("/{notification_id}/read", response_model=GenericMessage)
def mark_read(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    note = db.get(Notification, notification_id)
    if not note or note.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found.")
    note.read = True
    db.commit()
    return GenericMessage(message="Notification marked as read.")


@router.post("/{notification_id}/retry", response_model=NotificationOut)
def retry_notification(notification_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    note = db.get(Notification, notification_id)
    if not note or note.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found.")
    updated = notification_service.retry_notification(db, note)
    return NotificationOut.model_validate(updated, from_attributes=True)


def _serialize_prefs(prefs: NotificationPreference) -> dict:
    return {
        "browser_alerts": prefs.browser_alerts,
        "audible_alarm": prefs.audible_alarm,
        "push_enabled": prefs.push_enabled,
        "ntfy_enabled": prefs.ntfy_enabled,
        "ntfy_server_url": prefs.ntfy_server_url or "https://ntfy.sh",
        "ntfy_topic": prefs.ntfy_topic or "",
        "email_enabled": prefs.email_enabled,
        "email_address": prefs.email_address,
        "alert_on_smoke": prefs.alert_on_smoke,
        "save_snapshots": prefs.save_snapshots,
        "alarm_muted": prefs.alarm_muted,
    }


@router.get("/preferences")
def get_preferences(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
    if not prefs:
        prefs = NotificationPreference(user_id=user.id, email_address=user.email)
        db.add(prefs)
        db.commit()
        db.refresh(prefs)
    return _serialize_prefs(prefs)


@router.put("/preferences")
def update_preferences(
    payload: NotificationPreferenceUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
    if not prefs:
        prefs = NotificationPreference(user_id=user.id, email_address=user.email)
        db.add(prefs)
    updates = payload.model_dump(exclude_unset=True)
    if "ntfy_server_url" in updates or "ntfy_topic" in updates:
        raw_url = updates.get("ntfy_server_url", prefs.ntfy_server_url) or "https://ntfy.sh"
        raw_topic = updates.get("ntfy_topic", prefs.ntfy_topic) or ""
        try:
            clean_url, clean_topic = notification_service.validate_ntfy_config(raw_url, raw_topic)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        updates["ntfy_server_url"] = clean_url
        updates["ntfy_topic"] = clean_topic
    for field_name, val in updates.items():
        setattr(prefs, field_name, val)
    db.commit()
    db.refresh(prefs)
    return _serialize_prefs(prefs)


@router.post("/ntfy/generate-topic")
def generate_ntfy_topic(user: User = Depends(get_current_user)):
    """Generate an unpredictable private topic name for ntfy push subscriptions."""
    return {"topic": f"fireguard-{secrets.token_hex(10)}"}


@router.get("/devices")
def list_devices(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(DeviceToken).where(DeviceToken.user_id == user.id).order_by(DeviceToken.created_at.desc())
    ).all()
    return [
        {
            "id": d.id,
            "platform": d.platform,
            "device_name": d.device_name,
            "token_preview": f"{d.token[:12]}...{d.token[-4:]}" if len(d.token) > 16 else "***",
            "is_active": d.is_active,
            "last_used_at": d.last_used_at.isoformat() if d.last_used_at else None,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]


@router.post("/devices")
def register_device(
    payload: DeviceTokenRegisterRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = db.scalar(
        select(DeviceToken).where(DeviceToken.user_id == user.id, DeviceToken.token == payload.token.strip())
    )
    if existing:
        existing.is_active = True
        existing.platform = payload.platform
        existing.device_name = payload.device_name.strip()
        existing.last_used_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(existing)
        return {"id": existing.id, "message": "Device token updated."}
    dt = DeviceToken(
        user_id=user.id,
        token=payload.token.strip(),
        platform=payload.platform,
        device_name=payload.device_name.strip(),
        is_active=True,
    )
    db.add(dt)
    db.commit()
    db.refresh(dt)
    return {"id": dt.id, "message": "Device registered for push notifications."}


@router.delete("/devices/{device_id}", response_model=GenericMessage)
def remove_device(device_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dt = db.get(DeviceToken, device_id)
    if not dt or dt.user_id != user.id:
        raise HTTPException(status_code=404, detail="Device not found.")
    db.delete(dt)
    db.commit()
    return GenericMessage(message="Device removed.")


@router.post("/test", response_model=NotificationOut)
def send_test(
    channel: str = Query(default="browser", pattern="^(browser|ntfy|push_fcm|email)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = notification_service.send_test_notification(db, user, channel=channel)
    return NotificationOut.model_validate(note, from_attributes=True)
