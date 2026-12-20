"""Local camera agent registration, revocation, authenticated heartbeat, sync, and detection ingest."""

from __future__ import annotations

import base64
import secrets
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import authenticate_agent, get_current_user
from app.core.security import decrypt_secret, generate_opaque_token, hash_token
from app.db.database import get_db
from app.db.models import Camera, CameraAgent, CameraCredential, User, UserCameraLimit
from app.schemas.schemas import (
    AgentCreateRequest,
    AgentDetectionReport,
    AgentHeartbeatRequest,
    AgentOut,
    AgentRegistrationResponse,
    GenericMessage,
)
from app.services.camera_manager import camera_manager
from app.services.event_manager import event_manager
from app.services.yolo_engine import DetectionBox

router = APIRouter(prefix="/api/agents", tags=["Camera Agents"])


@router.get("", response_model=List[AgentOut])
def list_agents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(CameraAgent).where(CameraAgent.owner_id == user.id).order_by(CameraAgent.created_at.desc())
    ).all()
    return [AgentOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/register", response_model=AgentRegistrationResponse, status_code=status.HTTP_201_CREATED)
def register_agent(
    payload: AgentCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lim = db.scalar(select(UserCameraLimit).where(UserCameraLimit.user_id == user.id))
    max_agents = lim.max_agents if lim else 2
    current = db.scalar(
        select(func.count(CameraAgent.id)).where(CameraAgent.owner_id == user.id, CameraAgent.is_revoked.is_(False))
    ) or 0
    if current >= max_agents:
        raise HTTPException(status_code=403, detail=f"Agent limit reached ({current}/{max_agents}).")

    raw_key = f"fga_{generate_opaque_token(32)}"
    agent = CameraAgent(
        owner_id=user.id,
        agent_uid=f"agent-{secrets.token_hex(6)}",
        name=payload.name.strip(),
        hostname=payload.hostname.strip(),
        api_key_hash=hash_token(raw_key),
        api_key_prefix=raw_key[:12],
        status="offline",
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return AgentRegistrationResponse(
        agent=AgentOut.model_validate(agent, from_attributes=True),
        api_key=raw_key,
    )


@router.delete("/{agent_id}/revoke", response_model=GenericMessage)
def revoke_agent(agent_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    agent = db.get(CameraAgent, agent_id)
    if not agent or agent.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Camera agent not found.")
    agent.is_revoked = True
    agent.status = "revoked"
    db.commit()
    return GenericMessage(message="Camera agent revoked. Its API key can no longer authenticate.")


# ---------------------------------------------------------------------------
# Outbound authenticated endpoints called by agent/agent.py
# ---------------------------------------------------------------------------
@router.post("/heartbeat")
def agent_heartbeat(
    payload: AgentHeartbeatRequest,
    agent: CameraAgent = Depends(authenticate_agent),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    agent.status = "online"
    agent.last_heartbeat_at = now
    if payload.hostname:
        agent.hostname = payload.hostname[:160]
    if payload.os_info:
        agent.os_info = payload.os_info[:160]
    if payload.version:
        agent.version = payload.version[:32]
    agent.metrics_json = payload.metrics
    if payload.discovered_devices is not None:
        agent.discovered_devices_json = payload.discovered_devices

    for cs in payload.camera_statuses:
        cid = cs.get("camera_id")
        if cid is None:
            continue
        cam = db.get(Camera, int(cid))
        if cam and cam.owner_id == agent.owner_id and cam.agent_id == agent.id:
            if cs.get("connection_status"):
                cam.connection_status = str(cs["connection_status"])[:32]
            if "ai_active" in cs:
                cam.ai_active = bool(cs["ai_active"])
            if "last_error" in cs:
                cam.last_error = str(cs["last_error"])[:500] if cs["last_error"] else None
            cam.last_frame_at = now

    db.commit()
    return {"status": "ok", "agent_uid": agent.agent_uid, "server_time": now.isoformat()}


@router.get("/cameras")
def agent_sync_cameras(agent: CameraAgent = Depends(authenticate_agent), db: Session = Depends(get_db)):
    """Return cameras assigned to this authenticated agent (encrypted secrets decrypted only over trusted agent auth)."""
    cams = db.scalars(
        select(Camera).where(Camera.owner_id == agent.owner_id, Camera.agent_id == agent.id)
    ).all()
    out = []
    for c in cams:
        cred = db.scalar(select(CameraCredential).where(CameraCredential.camera_id == c.id))
        out.append(
            {
                "id": c.id,
                "name": c.name,
                "location": c.location,
                "camera_type": c.camera_type,
                "device_index": c.device_index,
                "connection_url": decrypt_secret(cred.encrypted_url) if cred else None,
                "username": decrypt_secret(cred.encrypted_username) if cred else None,
                "password": decrypt_secret(cred.encrypted_password) if cred else None,
                "monitoring_desired": c.monitoring_desired,
                "confidence_threshold": c.confidence_threshold,
                "target_fps": c.target_fps,
            }
        )
    return {"cameras": out}


@router.post("/detections")
def agent_report_detection(
    payload: AgentDetectionReport,
    agent: CameraAgent = Depends(authenticate_agent),
    db: Session = Depends(get_db),
):
    cam = db.get(Camera, payload.camera_id)
    if not cam or cam.owner_id != agent.owner_id or cam.agent_id != agent.id:
        raise HTTPException(status_code=404, detail="Assigned camera not found for this agent.")

    now = datetime.now(timezone.utc)
    cam.last_inference_at = now
    cam.connection_status = "connected"
    cam.ai_active = True

    frame_np = None
    if payload.frame_base64:
        try:
            jpg_bytes = base64.b64decode(payload.frame_base64)
            camera_manager.ingest_agent_frame(
                cam.id, cam.owner_id, cam.name, cam.location, jpg_bytes, payload.detections
            )
            import cv2
            import numpy as np
            arr = np.frombuffer(jpg_bytes, dtype=np.uint8)
            frame_np = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        except Exception:
            pass

    boxes: List[DetectionBox] = []
    for d in payload.detections:
        try:
            boxes.append(
                DetectionBox(
                    label=str(d.get("label", "fire")).lower(),
                    class_id=int(d.get("class_id", 0)),
                    confidence=float(d.get("confidence", 0.0)),
                    bbox=[int(v) for v in d.get("bbox", [0, 0, 0, 0])],
                    bbox_norm=[float(v) for v in d.get("bbox_norm", [0, 0, 0, 0])],
                )
            )
        except Exception:
            continue

    state = event_manager.process_detections(
        camera_id=cam.id,
        owner_id=cam.owner_id,
        camera_name=cam.name,
        camera_location=cam.location,
        alarm_muted=cam.alarm_muted,
        detections=boxes,
        annotated_frame=frame_np,
        model_name=payload.model_name or "agent-yolo26",
    )
    db.commit()
    return {"status": "ok", "detection_state": state}
