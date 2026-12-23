"""Complete SQLAlchemy schema for FireGuard AI.

Includes all 14 required core tables plus session/reset/preference tables:
1. roles                2. users                 3. cameras
4. camera_credentials   5. camera_agents         6. detection_events
7. notifications        8. user_permissions      9. user_camera_limits
10. subscriptions       11. device_tokens        12. admin_activity_logs
13. application_settings 14. model_configurations
+ refresh_tokens, password_reset_tokens, notification_preferences
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# 1. roles
class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    users: Mapped[list["User"]] = relationship(back_populates="role")


# 2. users
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    company_name: Mapped[str] = mapped_column(String(160), default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # active | suspended | disabled | locked
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    role: Mapped["Role"] = relationship(back_populates="users")
    camera_limit: Mapped[Optional["UserCameraLimit"]] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    permissions: Mapped[Optional["UserPermission"]] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    subscription: Mapped[Optional["Subscription"]] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    notification_preference: Mapped[Optional["NotificationPreference"]] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    cameras: Mapped[list["Camera"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    agents: Mapped[list["CameraAgent"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


# 3. camera_agents (declared before cameras for FK)
class CameraAgent(Base):
    __tablename__ = "camera_agents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    hostname: Mapped[str] = mapped_column(String(160), default="")
    os_info: Mapped[str] = mapped_column(String(160), default="")
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    api_key_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    api_key_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="offline", nullable=False)  # online | offline | revoked
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    metrics_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    discovered_devices_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    owner: Mapped["User"] = relationship(back_populates="agents")
    cameras: Mapped[list["Camera"]] = relationship(back_populates="agent")


# 4. cameras
class Camera(Base):
    __tablename__ = "cameras"
    __table_args__ = (
        Index("ix_cameras_owner_status", "owner_id", "connection_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("camera_agents.id", ondelete="SET NULL"), nullable=True, index=True)

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str] = mapped_column(String(200), default="Unspecified")
    # rtsp | onvif | usb | webcam | wifi_rtsp | http_mjpeg | video_file
    camera_type: Mapped[str] = mapped_column(String(32), default="rtsp", nullable=False)
    # Masked/sanitized URL or device index (e.g., "0", "rtsp://192.168.1.10:554/stream1")
    display_source: Mapped[str] = mapped_column(String(500), default="")
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    device_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # connected | disconnected | connecting | auth_failed | stream_unavailable | reconnecting
    connection_status: Mapped[str] = mapped_column(String(32), default="disconnected", nullable=False)
    ai_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    monitoring_desired: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    alarm_muted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Per-camera inference overrides (null = use global model_configurations)
    confidence_threshold: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    target_fps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    last_frame_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_inference_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner: Mapped["User"] = relationship(back_populates="cameras")
    agent: Mapped[Optional["CameraAgent"]] = relationship(back_populates="cameras")
    credential: Mapped[Optional["CameraCredential"]] = relationship(back_populates="camera", uselist=False, cascade="all, delete-orphan")
    events: Mapped[list["DetectionEvent"]] = relationship(back_populates="camera", cascade="all, delete-orphan")


# 5. camera_credentials (Fernet encrypted — NEVER returned in API responses)
class CameraCredential(Base):
    __tablename__ = "camera_credentials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), unique=True, nullable=False)
    encrypted_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    encrypted_username: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    encrypted_password: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    has_credentials: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    camera: Mapped["Camera"] = relationship(back_populates="credential")


# 6. detection_events
class DetectionEvent(Base):
    __tablename__ = "detection_events"
    __table_args__ = (
        Index("ix_events_owner_detected", "owner_id", "detected_at"),
        Index("ix_events_camera_status", "camera_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True)

    # detected | confirmed | cleared
    status: Mapped[str] = mapped_column(String(24), default="detected", nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(64), default="fire", nullable=False)
    # Actual model confidence (NOT guaranteed detection accuracy)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    peak_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    consecutive_hits: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    bboxes_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    snapshot_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    model_name: Mapped[str] = mapped_column(String(120), default="fire/best.pt")

    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")

    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cleared_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    camera: Mapped["Camera"] = relationship(back_populates="events")
    notifications: Mapped[list["Notification"]] = relationship(back_populates="event", cascade="all, delete-orphan")


# 7. notifications
class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id: Mapped[Optional[int]] = mapped_column(ForeignKey("detection_events.id", ondelete="CASCADE"), nullable=True, index=True)

    # browser | push_fcm | email
    channel: Mapped[str] = mapped_column(String(24), nullable=False)
    recipient: Mapped[str] = mapped_column(String(255), default="")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    # queued | sent | delivered | failed | skipped_unconfigured | muted
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    event: Mapped[Optional["DetectionEvent"]] = relationship(back_populates="notifications")


# 8. user_permissions (admin-controlled feature flags per user)
class UserPermission(Base):
    __tablename__ = "user_permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    fire_detection: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    camera_discovery: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    live_monitoring: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    push_notifications: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    event_recording: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    evidence_snapshots: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="permissions")


# 9. user_camera_limits
class UserCameraLimit(Base):
    __tablename__ = "user_camera_limits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    max_cameras: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    max_agents: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="camera_limit")


# 10. subscriptions
class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    plan_name: Mapped[str] = mapped_column(String(64), default="starter", nullable=False)  # trial | starter | business | enterprise
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False)  # active | past_due | expired | cancelled
    license_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    monthly_price_usd: Mapped[float] = mapped_column(Float, default=49.0, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="subscription")


# 11. device_tokens (FCM mobile push registrations)
class DeviceToken(Base):
    __tablename__ = "device_tokens"
    __table_args__ = (
        UniqueConstraint("user_id", "token", name="uq_user_device_token"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token: Mapped[str] = mapped_column(String(512), nullable=False)
    platform: Mapped[str] = mapped_column(String(24), default="android", nullable=False)  # android | ios | web
    device_name: Mapped[str] = mapped_column(String(120), default="Mobile Device")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 12. admin_activity_logs
class AdminActivityLog(Base):
    __tablename__ = "admin_activity_logs"
    __table_args__ = (
        Index("ix_audit_admin_created", "admin_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    target_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    previous_value: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    new_value: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# 13. application_settings
class ApplicationSetting(Base):
    __tablename__ = "application_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    description: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


# 14. model_configurations
class ModelConfiguration(Base):
    __tablename__ = "model_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    model_path: Mapped[str] = mapped_column(String(500), nullable=False)
    device: Mapped[str] = mapped_column(String(24), default="auto", nullable=False)  # auto | cuda | cpu
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.45, nullable=False)
    iou_threshold: Mapped[float] = mapped_column(Float, default=0.45, nullable=False)
    imgsz: Mapped[int] = mapped_column(Integer, default=640, nullable=False)
    target_classes: Mapped[str] = mapped_column(String(200), default="fire,smoke", nullable=False)
    alert_classes: Mapped[str] = mapped_column(String(200), default="fire", nullable=False)
    inference_fps: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)
    confirm_consecutive_frames: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    confirm_window_seconds: Mapped[float] = mapped_column(Float, default=4.0, nullable=False)
    clear_consecutive_seconds: Mapped[float] = mapped_column(Float, default=8.0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


# Supporting security tables
class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index("ix_refresh_user_active", "user_id", "revoked"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmailVerificationToken(Base):
    __tablename__ = "email_verification_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    browser_alerts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    audible_alarm: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    push_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ntfy_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ntfy_server_url: Mapped[str] = mapped_column(String(255), default="https://ntfy.sh", nullable=False)
    ntfy_topic: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email_address: Mapped[str] = mapped_column(String(255), default="")
    alert_on_smoke: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    save_snapshots: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    alarm_muted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="notification_preference")
