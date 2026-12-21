"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

import json
import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from cryptography.fernet import Fernet
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[3]
DATA_DIR = BASE_DIR / "data"
LOCAL_SECRETS_FILE = DATA_DIR / ".local_secrets.json"


def _load_or_create_local_secrets() -> dict[str, str]:
    """Persist randomly generated development secrets locally (never hardcoded)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if LOCAL_SECRETS_FILE.exists():
        try:
            data = json.loads(LOCAL_SECRETS_FILE.read_text(encoding="utf-8"))
            if data.get("jwt_secret_key") and data.get("credential_encryption_key"):
                return data
        except Exception:
            pass
    generated = {
        "jwt_secret_key": secrets.token_urlsafe(48),
        "credential_encryption_key": Fernet.generate_key().decode("utf-8"),
    }
    try:
        LOCAL_SECRETS_FILE.write_text(json.dumps(generated, indent=2), encoding="utf-8")
        try:
            os.chmod(LOCAL_SECRETS_FILE, 0o600)
        except OSError:
            pass
    except OSError:
        pass
    return generated


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_name: str = "FireGuard AI"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    debug: bool = False

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    frontend_url: str = "http://localhost:5173"

    # Database
    database_url: str = f"sqlite:///{(DATA_DIR / 'fireguard.db').as_posix()}"

    # Security
    jwt_secret_key: str = ""
    credential_encryption_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    stream_token_expire_seconds: int = 120
    reset_token_expire_minutes: int = 30

    max_failed_login_attempts: int = 5
    account_lockout_minutes: int = 15
    auth_rate_limit_per_minute: int = 30

    # Admin bootstrap (optional env-based one-time setup)
    admin_bootstrap_email: str = ""
    admin_bootstrap_password: str = ""
    admin_bootstrap_name: str = "System Administrator"

    # YOLO26 Engine
    model_path: str = "models/fire/best.pt"
    model_device: str = "auto"
    model_conf_threshold: float = 0.45
    model_iou_threshold: float = 0.45
    model_imgsz: int = 640
    model_target_classes: str = "fire,smoke"
    model_alert_classes: str = "fire"
    inference_fps: float = 5.0
    confirm_consecutive_frames: int = 3
    confirm_window_seconds: float = 4.0
    clear_consecutive_seconds: float = 8.0
    max_concurrent_cameras: int = 8

    # Storage & backups
    snapshot_dir: str = str(DATA_DIR / "snapshots")
    backup_dir: str = str(DATA_DIR / "backups")
    max_snapshot_mb: int = 500

    # Camera Discovery & Reconnect
    enable_onvif_discovery: bool = True
    enable_local_webcam_discovery: bool = True
    local_webcam_max_index: int = 5
    camera_reconnect_max_retries: int = 10
    camera_reconnect_base_delay: float = 2.0
    camera_reconnect_max_delay: float = 60.0

    # Firebase Cloud Messaging (HTTP v1)
    fcm_enabled: bool = False
    fcm_project_id: str = ""
    fcm_service_account_path: str = ""

    # ntfy Mobile Push (Instant, free, zero Firebase required)
    ntfy_default_server_url: str = "https://ntfy.sh"
    ntfy_access_token: str = ""

    # SMTP Email
    smtp_enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_use_tls: bool = True
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "alerts@fireguard.local"
    smtp_from_name: str = "FireGuard AI Alerts"

    # Notification retry
    notification_max_retries: int = 3

    def ensure_secrets(self) -> None:
        # Normalize Neon / Supabase / Railway Postgres URLs to SQLAlchemy psycopg v3 driver
        if self.database_url.startswith("postgres://"):
            self.database_url = "postgresql+psycopg://" + self.database_url[len("postgres://"):]
        elif self.database_url.startswith("postgresql://"):
            self.database_url = "postgresql+psycopg://" + self.database_url[len("postgresql://"):]

        is_prod = self.app_env.lower() == "production"
        if not self.jwt_secret_key or not self.credential_encryption_key:
            if is_prod:
                raise RuntimeError(
                    "JWT_SECRET_KEY and CREDENTIAL_ENCRYPTION_KEY must be set in production."
                )
            local = _load_or_create_local_secrets()
            if not self.jwt_secret_key:
                self.jwt_secret_key = local["jwt_secret_key"]
            if not self.credential_encryption_key:
                self.credential_encryption_key = local["credential_encryption_key"]

        Path(self.snapshot_dir).mkdir(parents=True, exist_ok=True)
        Path(self.backup_dir).mkdir(parents=True, exist_ok=True)
        DATA_DIR.mkdir(parents=True, exist_ok=True)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_model_path(self) -> Path:
        p = Path(self.model_path)
        return p if p.is_absolute() else (BASE_DIR / p)

    @property
    def target_class_list(self) -> List[str]:
        return [c.strip().lower() for c in self.model_target_classes.split(",") if c.strip()]

    @property
    def alert_class_list(self) -> List[str]:
        return [c.strip().lower() for c in self.model_alert_classes.split(",") if c.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.ensure_secrets()
    return s
