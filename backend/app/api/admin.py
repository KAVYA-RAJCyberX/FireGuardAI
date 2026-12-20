"""Administrator API: users, camera limits, account control, modules, licenses, health, audit, model config."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, require_admin, serialize_user
from app.core.security import hash_password, validate_password_strength
from app.db.database import get_db
from app.db.models import (
    AdminActivityLog,
    ApplicationSetting,
    Camera,
    CameraAgent,
    DetectionEvent,
    ModelConfiguration,
    RefreshToken,
    Role,
    Subscription,
    User,
    UserCameraLimit,
    UserPermission,
)
from app.schemas.schemas import (
    AdminResetPasswordRequest,
    AdminSubscriptionUpdate,
    AdminUserLimitUpdate,
    AdminUserStatusUpdate,
    AuditLogOut,
    GenericMessage,
    ModelConfigUpdateRequest,
    PermissionUpdateRequest,
    UserOut,
)
from app.services.system_ops import collect_system_health, create_database_backup, log_admin_action
from app.services.camera_manager import camera_manager
from app.services.yolo_engine import InferenceConfig, yolo_engine

router = APIRouter(prefix="/api/admin", tags=["Administrator"])


def _revoke_all_user_sessions(db: Session, user_id: int) -> int:
    rows = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False))
    ).all()
    for r in rows:
        r.revoked = True
    return len(rows)


@router.get("/overview")
def admin_overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    total_users = db.scalar(select(func.count(User.id))) or 0
    active_users = db.scalar(select(func.count(User.id)).where(User.status == "active")) or 0
    suspended_users = db.scalar(select(func.count(User.id)).where(User.status.in_(["suspended", "disabled", "locked"]))) or 0
    total_cameras = db.scalar(select(func.count(Camera.id))) or 0
    connected_cameras = db.scalar(select(func.count(Camera.id)).where(Camera.connection_status == "connected")) or 0
    ai_active_cameras = db.scalar(select(func.count(Camera.id)).where(Camera.ai_active.is_(True))) or 0
    total_events = db.scalar(select(func.count(DetectionEvent.id))) or 0
    active_alerts = db.scalar(select(func.count(DetectionEvent.id)).where(DetectionEvent.status == "confirmed")) or 0
    online_agents = db.scalar(select(func.count(CameraAgent.id)).where(CameraAgent.status == "online", CameraAgent.is_revoked.is_(False))) or 0

    return {
        "total_users": total_users,
        "active_users": active_users,
        "restricted_users": suspended_users,
        "total_cameras": total_cameras,
        "connected_cameras": connected_cameras,
        "ai_active_cameras": ai_active_cameras,
        "total_events": total_events,
        "active_alerts": active_alerts,
        "online_agents": online_agents,
        "model_status": yolo_engine.status_snapshot()["status"],
        "model_device": yolo_engine.status_snapshot()["device_used"],
    }


@router.get("/users", response_model=List[UserOut])
def list_users(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = select(User).order_by(User.created_at.desc())
    if status_filter:
        q = q.where(User.status == status_filter)
    users = db.scalars(q).all()
    if search:
        s = search.strip().lower()
        users = [u for u in users if s in u.email.lower() or s in u.full_name.lower() or s in u.company_name.lower()]
    return [serialize_user(db, u) for u in users]


@router.get("/users/{user_id}")
def get_user_detail(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    cams = db.scalars(select(Camera).where(Camera.owner_id == user.id)).all()
    events_count = db.scalar(select(func.count(DetectionEvent.id)).where(DetectionEvent.owner_id == user.id)) or 0
    active_sessions = db.scalar(
        select(func.count(RefreshToken.id)).where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked.is_(False),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
    ) or 0
    return {
        "user": serialize_user(db, user),
        "cameras": [
            {
                "id": c.id,
                "name": c.name,
                "location": c.location,
                "camera_type": c.camera_type,
                "connection_status": c.connection_status,
                "ai_active": c.ai_active,
            }
            for c in cams
        ],
        "events_count": events_count,
        "active_sessions": active_sessions,
    }


@router.put("/users/{user_id}/limits", response_model=UserOut)
def update_user_limits(
    user_id: int,
    payload: AdminUserLimitUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    lim = db.scalar(select(UserCameraLimit).where(UserCameraLimit.user_id == user.id))
    prev = {"max_cameras": lim.max_cameras, "max_agents": lim.max_agents} if lim else None
    if not lim:
        lim = UserCameraLimit(user_id=user.id, max_cameras=payload.max_cameras, max_agents=payload.max_agents or 2)
        db.add(lim)
    else:
        lim.max_cameras = payload.max_cameras
        if payload.max_agents is not None:
            lim.max_agents = payload.max_agents
    new_val = {"max_cameras": lim.max_cameras, "max_agents": lim.max_agents}
    log_admin_action(db, admin.id, "update_camera_limit", user.id, prev, new_val, get_client_ip(request))
    db.commit()
    db.refresh(user)
    return serialize_user(db, user)


@router.put("/users/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: int,
    payload: AdminUserStatusUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == admin.id and payload.status != "active":
        raise HTTPException(status_code=400, detail="Administrators cannot disable or suspend their own account.")

    prev = {"status": user.status}
    user.status = payload.status
    if payload.status == "active":
        user.failed_login_attempts = 0
        user.locked_until = None
    else:
        # Stop active monitoring & revoke sessions per security policy (never delete customer data)
        stop_setting = db.get(ApplicationSetting, "suspend_stops_monitoring")
        should_stop = bool(stop_setting.value_json.get("enabled", True)) if stop_setting else True
        if should_stop:
            camera_manager.stop_user_cameras(user.id)
            cams = db.scalars(select(Camera).where(Camera.owner_id == user.id)).all()
            for c in cams:
                c.ai_active = False
                c.monitoring_desired = False
                c.connection_status = "disconnected"
        _revoke_all_user_sessions(db, user.id)

    log_admin_action(
        db,
        admin.id,
        f"set_user_status_{payload.status}",
        user.id,
        prev,
        {"status": payload.status, "reason": payload.reason},
        get_client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return serialize_user(db, user)


@router.put("/users/{user_id}/permissions", response_model=UserOut)
def update_user_permissions(
    user_id: int,
    payload: PermissionUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    perms = db.scalar(select(UserPermission).where(UserPermission.user_id == user.id))
    if not perms:
        perms = UserPermission(user_id=user.id)
        db.add(perms)
        db.flush()

    prev = {
        "fire_detection": perms.fire_detection,
        "camera_discovery": perms.camera_discovery,
        "live_monitoring": perms.live_monitoring,
        "push_notifications": perms.push_notifications,
        "email_notifications": perms.email_notifications,
        "event_recording": perms.event_recording,
        "evidence_snapshots": perms.evidence_snapshots,
    }
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(perms, k, v)
    new_val = dict(prev)
    new_val.update(updates)
    log_admin_action(db, admin.id, "update_module_permissions", user.id, prev, new_val, get_client_ip(request))
    db.commit()
    db.refresh(user)
    return serialize_user(db, user)


@router.put("/users/{user_id}/subscription", response_model=UserOut)
def update_user_subscription(
    user_id: int,
    payload: AdminSubscriptionUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription record missing.")
    prev = {"plan_name": sub.plan_name, "status": sub.status, "monthly_price_usd": sub.monthly_price_usd}
    sub.plan_name = payload.plan_name
    sub.status = payload.status
    sub.monthly_price_usd = payload.monthly_price_usd
    if payload.expires_days:
        sub.expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_days)
    log_admin_action(
        db,
        admin.id,
        "update_subscription",
        user.id,
        prev,
        {"plan_name": sub.plan_name, "status": sub.status, "monthly_price_usd": sub.monthly_price_usd},
        get_client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return serialize_user(db, user)


@router.post("/users/{user_id}/revoke-sessions", response_model=GenericMessage)
def revoke_user_sessions(
    user_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    count = _revoke_all_user_sessions(db, user.id)
    log_admin_action(db, admin.id, "revoke_user_sessions", user.id, None, {"revoked_count": count}, get_client_ip(request))
    db.commit()
    return GenericMessage(message=f"Revoked {count} active refresh token(s).")


@router.post("/users/{user_id}/reset-password", response_model=GenericMessage)
def admin_reset_password(
    user_id: int,
    payload: AdminResetPasswordRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    pw_err = validate_password_strength(payload.new_password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)
    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    _revoke_all_user_sessions(db, user.id)
    log_admin_action(db, admin.id, "admin_reset_password", user.id, None, {"sessions_revoked": True}, get_client_ip(request))
    db.commit()
    return GenericMessage(message="User password reset and existing sessions revoked.")


@router.get("/audit-logs", response_model=List[AuditLogOut])
def get_audit_logs(
    limit: int = Query(default=150, ge=1, le=500),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(AdminActivityLog).order_by(AdminActivityLog.created_at.desc()).limit(limit)
    ).all()
    users = {u.id: u.email for u in db.scalars(select(User)).all()}
    return [
        AuditLogOut(
            id=r.id,
            admin_id=r.admin_id,
            admin_email=users.get(r.admin_id, "") if r.admin_id else "",
            target_user_id=r.target_user_id,
            target_user_email=users.get(r.target_user_id, "") if r.target_user_id else "",
            action=r.action,
            previous_value=r.previous_value,
            new_value=r.new_value,
            ip_address=r.ip_address,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/system-health")
def get_system_health(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return collect_system_health(db)


@router.post("/backup")
def trigger_backup(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    result = create_database_backup()
    log_admin_action(db, admin.id, "create_database_backup", None, None, result, get_client_ip(request))
    db.commit()
    return result


@router.get("/model-config")
def get_model_config(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    mc = db.scalar(select(ModelConfiguration).where(ModelConfiguration.is_active.is_(True)))
    return {
        "db_config": {
            "id": mc.id,
            "name": mc.name,
            "model_path": mc.model_path,
            "device": mc.device,
            "confidence_threshold": mc.confidence_threshold,
            "iou_threshold": mc.iou_threshold,
            "imgsz": mc.imgsz,
            "target_classes": mc.target_classes,
            "alert_classes": mc.alert_classes,
            "inference_fps": mc.inference_fps,
            "confirm_consecutive_frames": mc.confirm_consecutive_frames,
            "confirm_window_seconds": mc.confirm_window_seconds,
            "clear_consecutive_seconds": mc.clear_consecutive_seconds,
            "updated_at": mc.updated_at.isoformat(),
        } if mc else None,
        "runtime": yolo_engine.status_snapshot(),
    }


@router.put("/model-config")
def update_model_config(
    payload: ModelConfigUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    mc = db.scalar(select(ModelConfiguration).where(ModelConfiguration.is_active.is_(True)))
    if not mc:
        raise HTTPException(status_code=404, detail="Active model configuration not found.")

    prev = {
        "model_path": mc.model_path,
        "device": mc.device,
        "confidence_threshold": mc.confidence_threshold,
        "inference_fps": mc.inference_fps,
        "confirm_consecutive_frames": mc.confirm_consecutive_frames,
    }
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(mc, k, v)
    db.flush()

    cfg = InferenceConfig(
        model_path=mc.model_path,
        device=mc.device,
        confidence_threshold=mc.confidence_threshold,
        iou_threshold=mc.iou_threshold,
        imgsz=mc.imgsz,
        target_classes=[c.strip().lower() for c in mc.target_classes.split(",") if c.strip()],
        alert_classes=[c.strip().lower() for c in mc.alert_classes.split(",") if c.strip()],
        inference_fps=mc.inference_fps,
        confirm_consecutive_frames=mc.confirm_consecutive_frames,
        confirm_window_seconds=mc.confirm_window_seconds,
        clear_consecutive_seconds=mc.clear_consecutive_seconds,
    )
    yolo_engine.update_config(cfg, reload_if_changed=True)
    log_admin_action(db, admin.id, "update_model_config", None, prev, updates, get_client_ip(request))
    db.commit()
    return {"message": "Model configuration updated.", "runtime": yolo_engine.status_snapshot()}


@router.post("/model-config/reload")
def reload_model(admin: User = Depends(require_admin)):
    ok = yolo_engine.load_model()
    return {"loaded": ok, "runtime": yolo_engine.status_snapshot()}
