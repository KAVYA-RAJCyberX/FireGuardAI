"""Pydantic v2 request and response schemas (never expose passwords or secrets)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------------------------------------------------------------------------
# Auth & User Schemas
# ---------------------------------------------------------------------------
class UserRegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    company_name: str = Field(default="", max_length=160)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class SetupAdminRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(default="System Administrator", min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10)
    new_password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    company_name: Optional[str] = Field(default=None, max_length=160)


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    fire_detection: bool
    camera_discovery: bool
    live_monitoring: bool
    push_notifications: bool
    email_notifications: bool
    event_recording: bool
    evidence_snapshots: bool


class PermissionUpdateRequest(BaseModel):
    fire_detection: Optional[bool] = None
    camera_discovery: Optional[bool] = None
    live_monitoring: Optional[bool] = None
    push_notifications: Optional[bool] = None
    email_notifications: Optional[bool] = None
    event_recording: Optional[bool] = None
    evidence_snapshots: Optional[bool] = None


class CameraLimitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    max_cameras: int
    max_agents: int


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    plan_name: str
    status: str
    license_key: str
    monthly_price_usd: float
    starts_at: datetime
    expires_at: Optional[datetime] = None


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    company_name: str
    role: str
    status: str
    email_verified: bool = False
    last_login_at: Optional[datetime] = None
    created_at: datetime
    camera_limit: Optional[CameraLimitOut] = None
    camera_count: int = 0
    permissions: Optional[PermissionOut] = None
    subscription: Optional[SubscriptionOut] = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


# ---------------------------------------------------------------------------
# Camera & Agent Schemas
# ---------------------------------------------------------------------------
class CameraCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    location: str = Field(default="Unspecified", max_length=200)
    camera_type: str = Field(default="rtsp", pattern="^(rtsp|onvif|usb|webcam|wifi_rtsp|http_mjpeg|video_file)$")
    connection_url: Optional[str] = Field(default=None, max_length=800)
    ip_address: Optional[str] = Field(default=None, max_length=64)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    device_index: Optional[int] = Field(default=None, ge=0, le=32)
    username: Optional[str] = Field(default=None, max_length=200)
    password: Optional[str] = Field(default=None, max_length=200)
    agent_id: Optional[int] = None
    confidence_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.99)
    target_fps: Optional[float] = Field(default=None, ge=0.5, le=30.0)


class CameraUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    location: Optional[str] = Field(default=None, max_length=200)
    camera_type: Optional[str] = Field(default=None, pattern="^(rtsp|onvif|usb|webcam|wifi_rtsp|http_mjpeg|video_file)$")
    connection_url: Optional[str] = Field(default=None, max_length=800)
    ip_address: Optional[str] = Field(default=None, max_length=64)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    device_index: Optional[int] = Field(default=None, ge=0, le=32)
    username: Optional[str] = Field(default=None, max_length=200)
    password: Optional[str] = Field(default=None, max_length=200)
    confidence_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.99)
    target_fps: Optional[float] = Field(default=None, ge=0.5, le=30.0)
    alarm_muted: Optional[bool] = None


class CameraOut(BaseModel):
    id: int
    owner_id: int
    agent_id: Optional[int] = None
    name: str
    location: str
    camera_type: str
    display_source: str
    ip_address: Optional[str] = None
    port: Optional[int] = None
    device_index: Optional[int] = None
    has_credentials: bool = False
    connection_status: str
    ai_active: bool
    monitoring_desired: bool
    alarm_muted: bool
    confidence_threshold: Optional[float] = None
    target_fps: Optional[float] = None
    last_frame_at: Optional[datetime] = None
    last_inference_at: Optional[datetime] = None
    last_error: Optional[str] = None
    detection_state: str = "clear"
    latest_confidence: Optional[float] = None
    latest_label: Optional[str] = None
    created_at: datetime


class DiscoveredCameraOut(BaseModel):
    name: str
    connection_type: str  # usb | webcam | onvif
    ip_address: Optional[str] = None
    port: Optional[int] = None
    device_index: Optional[int] = None
    suggested_url: Optional[str] = None
    status: str = "available"
    source: str = "backend_local"
    requires_credentials: bool = False
    notes: str = ""


class AgentCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    hostname: str = Field(default="", max_length=160)


class AgentOut(BaseModel):
    id: int
    owner_id: int
    agent_uid: str
    name: str
    hostname: str
    os_info: str
    version: str
    api_key_prefix: str
    status: str
    is_revoked: bool
    last_heartbeat_at: Optional[datetime] = None
    metrics_json: Optional[dict] = None
    discovered_devices_json: Optional[list] = None
    created_at: datetime


class AgentRegistrationResponse(BaseModel):
    agent: AgentOut
    api_key: str  # Returned ONCE on registration


class AgentHeartbeatRequest(BaseModel):
    hostname: str = ""
    os_info: str = ""
    version: str = "1.0.0"
    metrics: dict = Field(default_factory=dict)
    discovered_devices: list = Field(default_factory=list)
    camera_statuses: list[dict] = Field(default_factory=list)


class AgentDetectionReport(BaseModel):
    camera_id: int
    detections: list[dict] = Field(default_factory=list)
    frame_base64: Optional[str] = None
    inference_ms: Optional[float] = None
    model_name: Optional[str] = None


# ---------------------------------------------------------------------------
# Events & Notifications
# ---------------------------------------------------------------------------
class DetectionEventOut(BaseModel):
    id: int
    owner_id: int
    camera_id: int
    camera_name: str = ""
    camera_location: str = ""
    status: str
    label: str
    confidence: float
    peak_confidence: float
    consecutive_hits: int
    bboxes_json: Optional[list] = None
    snapshot_filename: Optional[str] = None
    model_name: str
    acknowledged: bool
    acknowledged_at: Optional[datetime] = None
    notes: str
    detected_at: datetime
    confirmed_at: Optional[datetime] = None
    cleared_at: Optional[datetime] = None


class EventAcknowledgeRequest(BaseModel):
    notes: str = Field(default="", max_length=1000)


class NotificationOut(BaseModel):
    id: int
    owner_id: int
    event_id: Optional[int] = None
    channel: str
    recipient: str
    title: str
    body: str
    status: str
    attempts: int
    last_error: Optional[str] = None
    read: bool
    created_at: datetime
    sent_at: Optional[datetime] = None


class NotificationPreferenceUpdate(BaseModel):
    browser_alerts: Optional[bool] = None
    audible_alarm: Optional[bool] = None
    push_enabled: Optional[bool] = None
    ntfy_enabled: Optional[bool] = None
    ntfy_server_url: Optional[str] = Field(default=None, max_length=255)
    ntfy_topic: Optional[str] = Field(default=None, max_length=160)
    email_enabled: Optional[bool] = None
    email_address: Optional[str] = Field(default=None, max_length=255)
    alert_on_smoke: Optional[bool] = None
    save_snapshots: Optional[bool] = None
    alarm_muted: Optional[bool] = None


class DeviceTokenRegisterRequest(BaseModel):
    token: str = Field(min_length=10, max_length=512)
    platform: str = Field(default="android", pattern="^(android|ios|web)$")
    device_name: str = Field(default="Mobile Device", max_length=120)


# ---------------------------------------------------------------------------
# Admin Schemas
# ---------------------------------------------------------------------------
class AdminUserLimitUpdate(BaseModel):
    max_cameras: int = Field(ge=0, le=500)
    max_agents: Optional[int] = Field(default=None, ge=0, le=100)


class AdminUserStatusUpdate(BaseModel):
    status: str = Field(pattern="^(active|suspended|disabled|locked)$")
    reason: str = Field(default="", max_length=255)


class AdminSubscriptionUpdate(BaseModel):
    plan_name: str = Field(pattern="^(trial|starter|business|enterprise)$")
    status: str = Field(pattern="^(active|past_due|expired|cancelled)$")
    monthly_price_usd: float = Field(ge=0.0, le=100000.0)
    expires_days: Optional[int] = Field(default=None, ge=1, le=3650)


class AdminResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class ModelConfigUpdateRequest(BaseModel):
    model_path: Optional[str] = Field(default=None, min_length=1, max_length=500)
    device: Optional[str] = Field(default=None, pattern="^(auto|cuda|cpu)$")
    confidence_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.99)
    iou_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.99)
    imgsz: Optional[int] = Field(default=None, ge=160, le=1280)
    target_classes: Optional[str] = Field(default=None, max_length=200)
    alert_classes: Optional[str] = Field(default=None, max_length=200)
    inference_fps: Optional[float] = Field(default=None, ge=0.5, le=30.0)
    confirm_consecutive_frames: Optional[int] = Field(default=None, ge=1, le=30)
    confirm_window_seconds: Optional[float] = Field(default=None, ge=0.5, le=60.0)
    clear_consecutive_seconds: Optional[float] = Field(default=None, ge=1.0, le=120.0)


class AuditLogOut(BaseModel):
    id: int
    admin_id: Optional[int] = None
    admin_email: str = ""
    target_user_id: Optional[int] = None
    target_user_email: str = ""
    action: str
    previous_value: Optional[dict] = None
    new_value: Optional[dict] = None
    ip_address: str
    created_at: datetime


class GenericMessage(BaseModel):
    message: str
    detail: Optional[Any] = None
