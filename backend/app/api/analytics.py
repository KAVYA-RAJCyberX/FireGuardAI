"""Tenant-scoped detection and notification analytics."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.database import get_db
from app.db.models import Camera, DetectionEvent, Notification, Role, User

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get("/summary")
def analytics_summary(
    days: int = Query(default=7, ge=1, le=90),
    global_scope: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role = db.get(Role, user.role_id)
    is_admin = bool(role and role.name == "admin")
    use_global = bool(global_scope and is_admin)

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    ev_q = select(DetectionEvent).where(DetectionEvent.detected_at >= since)
    cam_q = select(Camera)
    note_q = select(Notification).where(Notification.created_at >= since)
    if not use_global:
        ev_q = ev_q.where(DetectionEvent.owner_id == user.id)
        cam_q = cam_q.where(Camera.owner_id == user.id)
        note_q = note_q.where(Notification.owner_id == user.id)

    events = db.scalars(ev_q).all()
    cameras = db.scalars(cam_q).all()
    notes = db.scalars(note_q).all()
    cam_map = {c.id: c.name for c in cameras}

    # Daily bucketed counts
    day_buckets: dict[str, int] = {}
    for offset in range(days - 1, -1, -1):
        d = (now - timedelta(days=offset)).strftime("%Y-%m-%d")
        day_buckets[d] = 0

    status_counts: dict[str, int] = defaultdict(int)
    camera_counts: dict[str, int] = defaultdict(int)
    acknowledged_count = 0
    conf_sum = 0.0

    for ev in events:
        day_key = ev.detected_at.strftime("%Y-%m-%d")
        if day_key in day_buckets:
            day_buckets[day_key] += 1
        status_counts[ev.status] += 1
        camera_counts[cam_map.get(ev.camera_id, f"Camera #{ev.camera_id}")] += 1
        if ev.acknowledged:
            acknowledged_count += 1
        conf_sum += float(ev.confidence or 0.0)

    channel_status: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for n in notes:
        channel_status[n.channel][n.status] += 1

    return {
        "window_days": days,
        "scope": "global" if use_global else "tenant",
        "total_events": len(events),
        "acknowledged_events": acknowledged_count,
        "avg_confidence": round(conf_sum / len(events), 4) if events else 0.0,
        "daily_events": [{"date": k, "count": v} for k, v in day_buckets.items()],
        "by_status": dict(status_counts),
        "by_camera": [{"camera": k, "count": v} for k, v in sorted(camera_counts.items(), key=lambda x: -x[1])],
        "notifications": {ch: dict(st) for ch, st in channel_status.items()},
    }
