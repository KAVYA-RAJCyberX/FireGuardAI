"""Database initialization, role seeding, default configs, and safe admin bootstrap."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.database import Base, engine
from app.db.models import (
    ApplicationSetting,
    ModelConfiguration,
    NotificationPreference,
    Role,
    Subscription,
    User,
    UserCameraLimit,
    UserPermission,
)

logger = logging.getLogger(__name__)


def generate_license_key() -> str:
    return f"FG-{secrets.token_hex(3).upper()}-{secrets.token_hex(3).upper()}-{secrets.token_hex(3).upper()}"


def provision_user_defaults(
    db: Session,
    user: User,
    max_cameras: int = 2,
    max_agents: int = 2,
    plan_name: str = "starter",
    monthly_price_usd: float = 49.0,
) -> None:
    if not user.camera_limit:
        db.add(UserCameraLimit(user_id=user.id, max_cameras=max_cameras, max_agents=max_agents))
    if not user.permissions:
        db.add(UserPermission(user_id=user.id))
    if not user.subscription:
        db.add(
            Subscription(
                user_id=user.id,
                plan_name=plan_name,
                status="active",
                license_key=generate_license_key(),
                monthly_price_usd=monthly_price_usd,
                expires_at=datetime.now(timezone.utc) + timedelta(days=365),
            )
        )
    if not user.notification_preference:
        db.add(NotificationPreference(user_id=user.id, email_address=user.email))


def _ensure_ntfy_columns() -> None:
    """Idempotently add columns for pre-existing databases."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    stmts = []
    if "notification_preferences" in tables:
        existing = {col["name"] for col in inspector.get_columns("notification_preferences")}
        if "ntfy_enabled" not in existing:
            stmts.append("ALTER TABLE notification_preferences ADD COLUMN ntfy_enabled BOOLEAN NOT NULL DEFAULT 0")
        if "ntfy_server_url" not in existing:
            stmts.append("ALTER TABLE notification_preferences ADD COLUMN ntfy_server_url VARCHAR(255) NOT NULL DEFAULT 'https://ntfy.sh'")
        if "ntfy_topic" not in existing:
            stmts.append("ALTER TABLE notification_preferences ADD COLUMN ntfy_topic VARCHAR(160) NOT NULL DEFAULT ''")
    if "users" in tables:
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        if "email_verified" not in user_cols:
            stmts.append("ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 0")
    if stmts:
        with engine.begin() as conn:
            for stmt in stmts:
                conn.execute(text(stmt))
        logger.info("Applied %d schema column upgrade(s).", len(stmts))


def init_db(db: Session) -> None:
    """Create schema tables if missing and seed reference rows safely (idempotent)."""
    Base.metadata.create_all(bind=engine)
    _ensure_ntfy_columns()
    settings = get_settings()

    # Roles
    for role_name, desc in [
        ("admin", "Platform administrator with full tenant, model, and system control"),
        ("user", "Standard customer account with isolated cameras and alerts"),
    ]:
        if not db.scalar(select(Role).where(Role.name == role_name)):
            db.add(Role(name=role_name, description=desc))
    db.flush()

    # Default model configuration
    if not db.scalar(select(ModelConfiguration)):
        db.add(
            ModelConfiguration(
                name="default-yolo26-fire",
                model_path=settings.model_path,
                device=settings.model_device,
                confidence_threshold=settings.model_conf_threshold,
                iou_threshold=settings.model_iou_threshold,
                imgsz=settings.model_imgsz,
                target_classes=settings.model_target_classes,
                alert_classes=settings.model_alert_classes,
                inference_fps=settings.inference_fps,
                confirm_consecutive_frames=settings.confirm_consecutive_frames,
                confirm_window_seconds=settings.confirm_window_seconds,
                clear_consecutive_seconds=settings.clear_consecutive_seconds,
                is_active=True,
            )
        )

    # Default application settings
    default_app_settings = [
        ("platform_name", {"value": settings.app_name}, "Displayed commercial platform name"),
        ("allow_self_registration", {"enabled": True}, "Whether new customers can self-register"),
        ("default_user_camera_limit", {"max_cameras": 2}, "Default camera quota for newly registered users"),
        ("suspend_stops_monitoring", {"enabled": True}, "Stop active AI monitoring immediately when a user is suspended"),
    ]
    for key, val, desc in default_app_settings:
        if not db.get(ApplicationSetting, key):
            db.add(ApplicationSetting(key=key, value_json=val, description=desc))

    # Env-based one-time admin bootstrap (never hardcoded)
    admin_role = db.scalar(select(Role).where(Role.name == "admin"))
    if admin_role and settings.admin_bootstrap_email and settings.admin_bootstrap_password:
        existing_admin = db.scalar(select(User).where(User.role_id == admin_role.id))
        if not existing_admin:
            admin_user = User(
                role_id=admin_role.id,
                email=settings.admin_bootstrap_email.strip().lower(),
                full_name=settings.admin_bootstrap_name.strip() or "System Administrator",
                company_name="FireGuard AI Platform",
                password_hash=hash_password(settings.admin_bootstrap_password),
                status="active",
                email_verified=True,
            )
            db.add(admin_user)
            db.flush()
            provision_user_defaults(
                db,
                admin_user,
                max_cameras=50,
                max_agents=20,
                plan_name="enterprise",
                monthly_price_usd=0.0,
            )
            logger.info("Bootstrapped initial administrator account from environment: %s", admin_user.email)

    db.commit()
