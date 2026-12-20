"""Authenticated WebSocket endpoint for real-time fire alerts and camera status updates."""

from __future__ import annotations

import logging

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.core.security import decode_token
from app.db.database import SessionLocal
from app.db.models import RefreshToken, Role, User
from app.services.notifications import ws_manager

logger = logging.getLogger(__name__)
router = APIRouter()


@router.websocket("/ws/alerts")
async def alerts_websocket(websocket: WebSocket, token: str = Query(...)):
    """Authenticate via short-lived access JWT before accepting real-time alert stream."""
    db = SessionLocal()
    user_id = None
    is_admin = False
    try:
        try:
            payload = decode_token(token, expected_type="access")
            user_id = int(payload["sub"])
            sid = str(payload.get("sid", ""))
        except (jwt.PyJWTError, KeyError, ValueError):
            await websocket.close(code=4001, reason="Invalid token")
            return

        user = db.get(User, user_id)
        if not user or user.status != "active":
            await websocket.close(code=4003, reason="Account inactive")
            return
        if sid:
            rt = db.scalar(
                select(RefreshToken).where(
                    RefreshToken.user_id == user.id,
                    RefreshToken.session_id == sid,
                    RefreshToken.revoked.is_(False),
                )
            )
            if not rt:
                await websocket.close(code=4001, reason="Session revoked")
                return
        role = db.get(Role, user.role_id)
        is_admin = bool(role and role.name == "admin")
    finally:
        db.close()

    await ws_manager.connect(websocket, user_id, is_admin=is_admin)
    try:
        await websocket.send_json({"type": "connected", "message": "FireGuard AI real-time alerts connected."})
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(websocket, user_id)
