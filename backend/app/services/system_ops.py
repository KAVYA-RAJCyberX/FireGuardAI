"""Audit logging, system health monitoring, and database backup helpers."""

from __future__ import annotations

import logging
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import psutil
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import diagnostic_handler
from app.db.models import AdminActivityLog, Camera, CameraAgent, DetectionEvent, User
from app.services.camera_manager import camera_manager
from app.services.notifications import notification_service
from app.services.yolo_engine import yolo_engine

logger = logging.getLogger(__name__)


def log_admin_action(
    db: Session,
    admin_id: Optional[int],
    action: str,
    target_user_id: Optional[int] = None,
    previous_value: Optional[dict] = None,
    new_value: Optional[dict] = None,
    ip_address: str = "",
) -> AdminActivityLog:
    entry = AdminActivityLog(
        admin_id=admin_id,
        target_user_id=target_user_id,
        action=action,
        previous_value=previous_value,
        new_value=new_value,
        ip_address=ip_address,
    )
    db.add(entry)
    return entry


def collect_system_health(db: Session) -> Dict[str, Any]:
    s = get_settings()
    db_ok = False
    db_error = None
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        db_error = str(exc)

    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path(s.backup_dir).anchor or "/"))
    cpu_pct = psutil.cpu_percent(interval=None)

    total_users = db.scalar(select(func.count(User.id))) or 0
    total_cams = db.scalar(select(func.count(Camera.id))) or 0
    connected_cams = db.scalar(select(func.count(Camera.id)).where(Camera.connection_status == "connected")) or 0
    ai_active_cams = db.scalar(select(func.count(Camera.id)).where(Camera.ai_active.is_(True))) or 0
    online_agents = db.scalar(
        select(func.count(CameraAgent.id)).where(CameraAgent.status == "online", CameraAgent.is_revoked.is_(False))
    ) or 0
    total_agents = db.scalar(select(func.count(CameraAgent.id)).where(CameraAgent.is_revoked.is_(False))) or 0
    active_alerts = db.scalar(select(func.count(DetectionEvent.id)).where(DetectionEvent.status == "confirmed")) or 0

    yolo_status = yolo_engine.status_snapshot()
    notif_status = notification_service.service_status()

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "backend": {
            "status": "healthy",
            "app_name": s.app_name,
            "environment": s.app_env,
        },
        "database": {
            "status": "connected" if db_ok else "error",
            "engine": "sqlite" if s.is_sqlite else "postgresql",
            "error": db_error,
        },
        "yolo_model": yolo_status,
        "camera_agents": {
            "online": online_agents,
            "total": total_agents,
            "status": "online" if online_agents > 0 else "no_active_agents",
        },
        "cameras": {
            "total": total_cams,
            "connected": connected_cams,
            "ai_active": ai_active_cams,
            "active_workers": camera_manager.active_worker_count(),
            "max_concurrent": s.max_concurrent_cameras,
        },
        "alerts": {
            "active_confirmed": active_alerts,
        },
        "users": {
            "total": total_users,
        },
        "resources": {
            "cpu_percent": round(cpu_pct, 1),
            "ram_percent": round(mem.percent, 1),
            "ram_used_gb": round((mem.total - mem.available) / (1024 ** 3), 2),
            "ram_total_gb": round(mem.total / (1024 ** 3), 2),
            "disk_percent": round(disk.percent, 1),
            "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        },
        "notifications": notif_status,
        "recent_logs": diagnostic_handler.recent(limit=40),
    }


def create_database_backup() -> Dict[str, Any]:
    """Create a safe consistent backup of the SQLite database."""
    s = get_settings()
    backup_dir = Path(s.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    if not s.is_sqlite:
        return {
            "status": "manual_required",
            "message": "PostgreSQL configured. Use pg_dump as documented in README.md.",
        }

    db_path_str = s.database_url.replace("sqlite:///", "", 1)
    src_path = Path(db_path_str)
    if not src_path.exists():
        raise FileNotFoundError(f"Database file not found at {src_path}")

    dest_path = backup_dir / f"fireguard_backup_{ts}.db"
    src_conn = sqlite3.connect(str(src_path))
    dst_conn = sqlite3.connect(str(dest_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    size_kb = round(dest_path.stat().st_size / 1024, 1)
    logger.info("Created SQLite backup: %s (%.1f KB)", dest_path.name, size_kb)
    return {
        "status": "created",
        "filename": dest_path.name,
        "path": str(dest_path),
        "size_kb": size_kb,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def restore_database_backup(backup_filename: str) -> Dict[str, Any]:
    """Restore a SQLite backup file safely (offline/maintenance utility)."""
    s = get_settings()
    if not s.is_sqlite:
        raise RuntimeError("Automated restore helper is for SQLite only; use pg_restore for PostgreSQL.")
    backup_path = (Path(s.backup_dir) / Path(backup_filename).name).resolve()
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup not found: {backup_path.name}")
    db_path = Path(s.database_url.replace("sqlite:///", "", 1))
    safety_copy = db_path.with_suffix(".pre_restore.db")
    if db_path.exists():
        shutil.copy2(db_path, safety_copy)
    shutil.copy2(backup_path, db_path)
    return {"status": "restored", "backup": backup_path.name, "safety_copy": safety_copy.name}
