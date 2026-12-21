"""Multi-channel notification & WebSocket alert hub (browser, FCM HTTP v1, SMTP email)."""

from __future__ import annotations

import asyncio
import json
import logging
import smtplib
import threading
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import requests
from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    DetectionEvent,
    DeviceToken,
    Notification,
    NotificationPreference,
    User,
    UserPermission,
)

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Tenant-scoped WebSocket connection registry for real-time fire alerts & camera status."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._user_sockets: Dict[int, Set[WebSocket]] = {}
        self._admin_sockets: Set[WebSocket] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, ws: WebSocket, user_id: int, is_admin: bool = False) -> None:
        await ws.accept()
        with self._lock:
            self._user_sockets.setdefault(user_id, set()).add(ws)
            if is_admin:
                self._admin_sockets.add(ws)

    def disconnect(self, ws: WebSocket, user_id: int) -> None:
        with self._lock:
            if user_id in self._user_sockets:
                self._user_sockets[user_id].discard(ws)
                if not self._user_sockets[user_id]:
                    del self._user_sockets[user_id]
            self._admin_sockets.discard(ws)

    async def _send_to_set(self, sockets: List[WebSocket], payload: Dict[str, Any]) -> None:
        text = json.dumps(payload, default=str)
        dead: List[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        if dead:
            with self._lock:
                for ws in dead:
                    self._admin_sockets.discard(ws)
                    for uid in list(self._user_sockets.keys()):
                        self._user_sockets[uid].discard(ws)
                        if not self._user_sockets[uid]:
                            del self._user_sockets[uid]

    def broadcast_to_user_threadsafe(self, user_id: int, payload: Dict[str, Any], include_admins: bool = True) -> None:
        if self._loop is None or self._loop.is_closed():
            return
        with self._lock:
            targets = set(self._user_sockets.get(user_id, set()))
            if include_admins:
                targets |= self._admin_sockets
        if not targets:
            return
        try:
            asyncio.run_coroutine_threadsafe(self._send_to_set(list(targets), payload), self._loop)
        except Exception:
            logger.debug("Failed to schedule WebSocket broadcast", exc_info=True)


ws_manager = WebSocketManager()


class NotificationService:
    """Dispatches browser, ntfy push, FCM push, and email notifications with honest status reporting and retries."""

    @staticmethod
    def validate_ntfy_config(server_url: str, topic: str) -> tuple[str, str]:
        import re

        clean_url = (server_url or "").strip().rstrip("/")
        if clean_url and not re.match(r"^https?://[^\s/]+", clean_url, re.IGNORECASE):
            raise ValueError("ntfy server URL must start with http:// or https://")
        clean_topic = (topic or "").strip()
        if clean_topic and not re.match(r"^[A-Za-z0-9_-]{3,128}$", clean_topic):
            raise ValueError("ntfy topic must be 3-128 characters using only letters, numbers, '-' or '_'.")
        return clean_url or "https://ntfy.sh", clean_topic

    def service_status(self, db: Optional[Session] = None, user_id: Optional[int] = None) -> Dict[str, Any]:
        s = get_settings()
        fcm_ready = bool(s.fcm_enabled and s.fcm_project_id and s.fcm_service_account_path and Path(s.fcm_service_account_path).exists())
        smtp_ready = bool(s.smtp_enabled and s.smtp_host)

        ntfy_enabled = False
        ntfy_configured = False
        ntfy_note = "Free Android & iOS push (no Firebase needed). Generate a secret topic below, subscribe in the ntfy app, and save."
        if db is not None and user_id is not None:
            prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
            if prefs and prefs.ntfy_enabled and prefs.ntfy_topic.strip():
                ntfy_enabled = True
                ntfy_configured = True
                ntfy_note = f"Sending urgent alerts to {prefs.ntfy_server_url.rstrip('/')}/{prefs.ntfy_topic[:10]}..."
            elif prefs and prefs.ntfy_topic.strip():
                ntfy_note = "Topic saved — enable 'ntfy mobile push' in Alert Preferences to activate."

        return {
            "browser_ws": {"configured": True, "status": "active"},
            "ntfy_push": {
                "enabled": ntfy_enabled,
                "configured": ntfy_configured,
                "status": "active" if ntfy_configured else "unconfigured",
                "note": ntfy_note,
            },
            "fcm_push": {
                "enabled": s.fcm_enabled,
                "configured": fcm_ready,
                "status": "active" if fcm_ready else ("missing_credentials" if s.fcm_enabled else "unconfigured"),
                "note": None if fcm_ready else "Set FCM_ENABLED=true, FCM_PROJECT_ID, and FCM_SERVICE_ACCOUNT_PATH in .env to deliver live mobile push.",
            },
            "smtp_email": {
                "enabled": s.smtp_enabled,
                "configured": smtp_ready,
                "status": "active" if smtp_ready else ("missing_credentials" if s.smtp_enabled else "unconfigured"),
                "note": None if smtp_ready else "Set SMTP_ENABLED=true and SMTP_HOST credentials in .env to deliver alert emails.",
            },
        }

    def format_alert_message(
        self,
        camera_name: str,
        location: str,
        detected_at: datetime,
        label: str,
        confidence: float,
        status: str,
    ) -> tuple[str, str]:
        ts = detected_at.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        title = f"FIRE ALERT! ({label.upper()})"
        body = (
            f"FIRE ALERT!\n\n"
            f"Fire detected by FireGuard AI.\n\n"
            f"Camera: {camera_name}\n"
            f"Location: {location}\n"
            f"Time: {ts}\n"
            f"Status: {status.capitalize()}\n"
            f"Model confidence: {confidence * 100:.1f}% (not guaranteed accuracy)\n\n"
            f"Open the application to inspect the camera feed."
        )
        return title, body

    def dispatch_fire_alert(
        self,
        db: Session,
        event: DetectionEvent,
        camera_name: str,
        camera_location: str,
        alarm_muted: bool = False,
    ) -> List[Notification]:
        user = db.get(User, event.owner_id)
        if not user:
            return []
        perms = db.scalar(select(UserPermission).where(UserPermission.user_id == user.id))
        prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))

        title, body = self.format_alert_message(
            camera_name=camera_name,
            location=camera_location,
            detected_at=event.confirmed_at or event.detected_at,
            label=event.label,
            confidence=event.confidence,
            status=event.status,
        )

        created: List[Notification] = []

        # 1. Browser / Dashboard notification (always recorded unless muted? Keep recorded so event isn't hidden)
        browser_note = Notification(
            owner_id=user.id,
            event_id=event.id,
            channel="browser",
            recipient=user.email,
            title=title,
            body=body,
            status="muted" if (alarm_muted or (prefs and prefs.alarm_muted)) else "delivered",
            attempts=1,
            sent_at=datetime.now(timezone.utc),
        )
        db.add(browser_note)
        created.append(browser_note)

        # 2. ntfy instant mobile push (free, Android & iOS, zero Firebase needed)
        ntfy_allowed = (
            (perms is None or perms.push_notifications)
            and prefs is not None
            and prefs.ntfy_enabled
            and bool(prefs.ntfy_topic.strip())
        )
        if ntfy_allowed:
            server_url = (prefs.ntfy_server_url or get_settings().ntfy_default_server_url or "https://ntfy.sh").rstrip("/")
            topic = prefs.ntfy_topic.strip()
            ntfy_note = Notification(
                owner_id=user.id,
                event_id=event.id,
                channel="ntfy",
                recipient=f"{server_url}/{topic}",
                title=title,
                body=body,
                status="queued",
            )
            db.add(ntfy_note)
            db.flush()
            self._send_ntfy(ntfy_note, server_url, topic, event.id, urgent=True)
            created.append(ntfy_note)

        # 3. Push notifications (FCM)
        push_allowed = (perms is None or perms.push_notifications) and (prefs is None or prefs.push_enabled)
        if push_allowed:
            tokens = db.scalars(
                select(DeviceToken).where(DeviceToken.user_id == user.id, DeviceToken.is_active.is_(True))
            ).all()
            if tokens:
                for dt in tokens:
                    note = Notification(
                        owner_id=user.id,
                        event_id=event.id,
                        channel="push_fcm",
                        recipient=f"{dt.platform}:{dt.device_name} ({dt.token[:12]}...)",
                        title=title,
                        body=body,
                        status="queued",
                    )
                    db.add(note)
                    db.flush()
                    self._send_fcm(note, dt.token, event.id, event.camera_id)
                    dt.last_used_at = datetime.now(timezone.utc)
                    created.append(note)
            else:
                note = Notification(
                    owner_id=user.id,
                    event_id=event.id,
                    channel="push_fcm",
                    recipient="no-registered-device",
                    title=title,
                    body=body,
                    status="skipped_unconfigured",
                    last_error="No mobile device tokens registered for this account.",
                )
                db.add(note)
                created.append(note)

        # 3. Email notification (optional)
        email_allowed = (perms is None or perms.email_notifications) and (prefs is not None and prefs.email_enabled)
        if email_allowed:
            recipient_email = (prefs.email_address or user.email).strip()
            note = Notification(
                owner_id=user.id,
                event_id=event.id,
                channel="email",
                recipient=recipient_email,
                title=title,
                body=body,
                status="queued",
            )
            db.add(note)
            db.flush()
            self._send_email(note, recipient_email)
            created.append(note)

        db.commit()

        # Real-time WebSocket event to dashboard
        ws_manager.broadcast_to_user_threadsafe(
            user.id,
            {
                "type": "fire_alert",
                "event": {
                    "id": event.id,
                    "camera_id": event.camera_id,
                    "camera_name": camera_name,
                    "camera_location": camera_location,
                    "status": event.status,
                    "label": event.label,
                    "confidence": event.confidence,
                    "peak_confidence": event.peak_confidence,
                    "detected_at": event.detected_at.isoformat(),
                    "confirmed_at": event.confirmed_at.isoformat() if event.confirmed_at else None,
                    "snapshot_filename": event.snapshot_filename,
                    "muted": bool(alarm_muted or (prefs and prefs.alarm_muted)),
                    "audible_alarm": bool((not alarm_muted) and (prefs is None or (prefs.audible_alarm and not prefs.alarm_muted))),
                },
                "title": title,
                "body": body,
            },
        )
        return created

    def send_test_notification(self, db: Session, user: User, channel: str = "browser") -> Notification:
        title = "FireGuard AI — Test Notification"
        body = (
            f"This is a test {channel} notification triggered at "
            f"{datetime.now(timezone.utc).astimezone().strftime('%Y-%m-%d %H:%M:%S')}. "
            "Note: Delivery does not prove a human operator has responded."
        )
        if channel == "browser":
            note = Notification(
                owner_id=user.id,
                channel="browser",
                recipient=user.email,
                title=title,
                body=body,
                status="delivered",
                attempts=1,
                sent_at=datetime.now(timezone.utc),
            )
            db.add(note)
            db.commit()
            db.refresh(note)
            ws_manager.broadcast_to_user_threadsafe(
                user.id,
                {"type": "notification_test", "title": title, "body": body, "notification_id": note.id},
                include_admins=False,
            )
            return note
        if channel == "ntfy":
            prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
            server_url = (
                (prefs.ntfy_server_url if prefs and prefs.ntfy_server_url else get_settings().ntfy_default_server_url)
                or "https://ntfy.sh"
            ).rstrip("/")
            topic = (prefs.ntfy_topic if prefs else "").strip()
            note = Notification(
                owner_id=user.id,
                channel="ntfy",
                recipient=f"{server_url}/{topic}" if topic else "no-ntfy-topic",
                title=title,
                body=body,
                status="queued",
            )
            db.add(note)
            db.flush()
            if not topic:
                note.status = "skipped_unconfigured"
                note.last_error = "No ntfy topic configured. Generate and save a secret topic first."
            else:
                self._send_ntfy(note, server_url, topic, None, urgent=True)
            db.commit()
            db.refresh(note)
            return note
        if channel == "push_fcm":
            dt = db.scalar(
                select(DeviceToken).where(DeviceToken.user_id == user.id, DeviceToken.is_active.is_(True))
            )
            note = Notification(
                owner_id=user.id,
                channel="push_fcm",
                recipient=f"{dt.platform}:{dt.device_name}" if dt else "no-registered-device",
                title=title,
                body=body,
                status="queued",
            )
            db.add(note)
            db.flush()
            if not dt:
                note.status = "skipped_unconfigured"
                note.last_error = "No mobile device token registered."
            else:
                self._send_fcm(note, dt.token, None, None)
            db.commit()
            db.refresh(note)
            return note
        # email
        prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
        recipient = (prefs.email_address if prefs and prefs.email_address else user.email).strip()
        note = Notification(
            owner_id=user.id,
            channel="email",
            recipient=recipient,
            title=title,
            body=body,
            status="queued",
        )
        db.add(note)
        db.flush()
        self._send_email(note, recipient)
        db.commit()
        db.refresh(note)
        return note

    def _send_ntfy(
        self,
        note: Notification,
        server_url: str,
        topic: str,
        event_id: Optional[int],
        urgent: bool = True,
    ) -> None:
        s = get_settings()
        try:
            clean_url, clean_topic = self.validate_ntfy_config(server_url, topic)
        except ValueError as exc:
            note.status = "failed"
            note.last_error = str(exc)
            return
        if not clean_topic:
            note.status = "skipped_unconfigured"
            note.last_error = "ntfy topic is not configured."
            return

        note.attempts += 1
        headers = {"Content-Type": "application/json"}
        if s.ntfy_access_token:
            headers["Authorization"] = f"Bearer {s.ntfy_access_token}"

        payload: Dict[str, Any] = {
            "topic": clean_topic,
            "title": note.title,
            "message": note.body,
            "priority": 5 if urgent else 3,
            "tags": ["rotating_light", "fire"] if event_id is not None else ["bell", "white_check_mark"],
        }
        if s.frontend_url and s.frontend_url.startswith(("http://", "https://")):
            payload["click"] = f"{s.frontend_url.rstrip('/')}/app/live"

        try:
            resp = requests.post(
                f"{clean_url}/",
                headers=headers,
                json=payload,
                timeout=10,
            )
            if resp.ok:
                note.status = "sent"
                note.sent_at = datetime.now(timezone.utc)
                note.last_error = None
            else:
                note.status = "failed"
                note.last_error = f"ntfy HTTP {resp.status_code}: {resp.text[:250]}"
        except Exception as exc:
            note.status = "failed"
            note.last_error = str(exc)[:400]
            logger.warning("ntfy push failed for notification %s: %s", note.id, note.last_error)

    def _send_fcm(
        self,
        note: Notification,
        device_token: str,
        event_id: Optional[int],
        camera_id: Optional[int],
    ) -> None:
        s = get_settings()
        if not s.fcm_enabled or not s.fcm_project_id or not s.fcm_service_account_path:
            note.status = "skipped_unconfigured"
            note.last_error = "FCM credentials are not configured (FCM_ENABLED/FCM_PROJECT_ID/FCM_SERVICE_ACCOUNT_PATH)."
            return
        sa_path = Path(s.fcm_service_account_path)
        if not sa_path.exists():
            note.status = "skipped_unconfigured"
            note.last_error = f"FCM service account file not found: {sa_path.name}"
            return

        note.attempts += 1
        try:
            from google.auth.transport.requests import Request as GoogleAuthRequest
            from google.oauth2 import service_account

            creds = service_account.Credentials.from_service_account_file(
                str(sa_path),
                scopes=["https://www.googleapis.com/auth/firebase.messaging"],
            )
            creds.refresh(GoogleAuthRequest())
            url = f"https://fcm.googleapis.com/v1/projects/{s.fcm_project_id}/messages:send"
            payload = {
                "message": {
                    "token": device_token,
                    "notification": {"title": note.title, "body": note.body},
                    "data": {
                        "event_id": str(event_id or ""),
                        "camera_id": str(camera_id or ""),
                        "source": "fireguard-ai",
                    },
                    "android": {"priority": "HIGH"},
                }
            }
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"},
                json=payload,
                timeout=10,
            )
            if resp.ok:
                note.status = "sent"
                note.sent_at = datetime.now(timezone.utc)
                note.last_error = None
            else:
                note.status = "failed"
                note.last_error = f"FCM HTTP {resp.status_code}: {resp.text[:250]}"
        except Exception as exc:
            note.status = "failed"
            note.last_error = str(exc)[:400]
            logger.warning("FCM push failed for notification %s: %s", note.id, note.last_error)

    def _send_email(self, note: Notification, recipient: str) -> None:
        s = get_settings()
        if not s.smtp_enabled or not s.smtp_host:
            note.status = "skipped_unconfigured"
            note.last_error = "SMTP email service is not configured (SMTP_ENABLED/SMTP_HOST)."
            return

        note.attempts += 1
        try:
            msg = EmailMessage()
            msg["Subject"] = note.title
            msg["From"] = f"{s.smtp_from_name} <{s.smtp_from_email}>"
            msg["To"] = recipient
            msg.set_content(note.body)

            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as server:
                if s.smtp_use_tls:
                    server.starttls()
                if s.smtp_username and s.smtp_password:
                    server.login(s.smtp_username, s.smtp_password)
                server.send_message(msg)

            note.status = "sent"
            note.sent_at = datetime.now(timezone.utc)
            note.last_error = None
        except Exception as exc:
            note.status = "failed"
            note.last_error = str(exc)[:400]
            logger.warning("SMTP send failed for notification %s: %s", note.id, note.last_error)

    def retry_notification(self, db: Session, note: Notification) -> Notification:
        s = get_settings()
        if note.attempts >= s.notification_max_retries:
            note.last_error = f"Max retries ({s.notification_max_retries}) reached."
            db.commit()
            return note
        if note.channel == "email":
            self._send_email(note, note.recipient)
        elif note.channel == "ntfy":
            prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == note.owner_id))
            if prefs and prefs.ntfy_topic.strip():
                self._send_ntfy(
                    note,
                    prefs.ntfy_server_url or get_settings().ntfy_default_server_url or "https://ntfy.sh",
                    prefs.ntfy_topic.strip(),
                    note.event_id,
                    urgent=True,
                )
            else:
                note.status = "skipped_unconfigured"
                note.last_error = "No ntfy topic configured for this account."
        elif note.channel == "push_fcm":
            dt = db.scalar(
                select(DeviceToken).where(DeviceToken.user_id == note.owner_id, DeviceToken.is_active.is_(True))
            )
            if dt:
                self._send_fcm(note, dt.token, note.event_id, None)
            else:
                note.status = "skipped_unconfigured"
                note.last_error = "No active device token available."
        elif note.channel == "browser":
            note.status = "delivered"
            note.sent_at = datetime.now(timezone.utc)
            note.attempts += 1
        db.commit()
        db.refresh(note)
        return note


notification_service = NotificationService()
