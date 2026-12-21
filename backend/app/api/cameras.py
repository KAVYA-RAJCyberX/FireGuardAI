"""Camera discovery, CRUD with encrypted credentials, limit enforcement, and live MJPEG stream."""

from __future__ import annotations

import asyncio
import logging
from typing import List, Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_camera_limit, get_current_user, require_permission
from app.core.config import get_settings
from app.core.security import create_stream_token, decode_token, encrypt_secret, mask_stream_url
from app.db.database import get_db
from app.db.models import Camera, CameraAgent, CameraCredential, RefreshToken, User, UserPermission
from app.schemas.schemas import (
    CameraCreateRequest,
    CameraOut,
    CameraUpdateRequest,
    DiscoveredCameraOut,
    GenericMessage,
)
from app.services.camera_manager import (
    camera_manager,
    discover_local_webcams,
    discover_onvif_cameras,
)
from app.services.event_manager import event_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/cameras", tags=["Cameras"])


def _serialize_camera(db: Session, cam: Camera) -> CameraOut:
    cred = db.scalar(select(CameraCredential).where(CameraCredential.camera_id == cam.id))
    st = event_manager.get_state(cam.id)
    return CameraOut(
        id=cam.id,
        owner_id=cam.owner_id,
        agent_id=cam.agent_id,
        name=cam.name,
        location=cam.location,
        camera_type=cam.camera_type,
        display_source=mask_stream_url(cam.display_source),
        ip_address=cam.ip_address,
        port=cam.port,
        device_index=cam.device_index,
        has_credentials=bool(cred and cred.has_credentials),
        connection_status=cam.connection_status,
        ai_active=cam.ai_active,
        monitoring_desired=cam.monitoring_desired,
        alarm_muted=cam.alarm_muted,
        confidence_threshold=cam.confidence_threshold,
        target_fps=cam.target_fps,
        last_frame_at=cam.last_frame_at,
        last_inference_at=cam.last_inference_at,
        last_error=cam.last_error,
        detection_state=st.status,
        latest_confidence=st.latest_confidence,
        latest_label=st.latest_label,
        created_at=cam.created_at,
    )


def _get_owned_camera(db: Session, user: User, camera_id: int) -> Camera:
    cam = db.get(Camera, camera_id)
    if not cam or cam.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Camera not found.")
    return cam


@router.get("", response_model=List[CameraOut])
def list_cameras(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cams = db.scalars(
        select(Camera).where(Camera.owner_id == user.id).order_by(Camera.created_at.desc())
    ).all()
    return [_serialize_camera(db, c) for c in cams]


@router.post("/discover", response_model=List[DiscoveredCameraOut])
def scan_cameras(
    user: User = Depends(require_permission("camera_discovery")),
    db: Session = Depends(get_db),
):
    """Discover authorized USB/laptop webcams, ONVIF LAN cameras, and devices reported by user's online agents."""
    s = get_settings()
    results: List[DiscoveredCameraOut] = []

    if s.enable_local_webcam_discovery:
        for item in discover_local_webcams(max_index=s.local_webcam_max_index):
            results.append(DiscoveredCameraOut(**item))

    if s.enable_onvif_discovery:
        for item in discover_onvif_cameras(timeout=2.0):
            results.append(DiscoveredCameraOut(**item))

    # Include devices reported by this tenant's connected local agents
    agents = db.scalars(
        select(CameraAgent).where(CameraAgent.owner_id == user.id, CameraAgent.is_revoked.is_(False))
    ).all()
    for ag in agents:
        for dev in (ag.discovered_devices_json or []):
            try:
                results.append(
                    DiscoveredCameraOut(
                        name=dev.get("name", f"Agent Camera ({ag.name})"),
                        connection_type=dev.get("connection_type", "usb"),
                        ip_address=dev.get("ip_address"),
                        port=dev.get("port"),
                        device_index=dev.get("device_index"),
                        suggested_url=dev.get("suggested_url"),
                        status=dev.get("status", "available"),
                        source=f"agent:{ag.name}",
                        requires_credentials=bool(dev.get("requires_credentials", False)),
                        notes=dev.get("notes", f"Reported by local camera agent '{ag.name}'."),
                    )
                )
            except Exception:
                continue

    return results


@router.post("", response_model=CameraOut, status_code=status.HTTP_201_CREATED)
def create_camera(
    payload: CameraCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Add a camera while enforcing admin-defined camera limit on the backend and encrypting credentials."""
    max_cams = get_camera_limit(db, user.id)
    current_count = db.scalar(select(func.count(Camera.id)).where(Camera.owner_id == user.id)) or 0
    if current_count >= max_cams:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Camera limit reached ({current_count}/{max_cams}). Contact your administrator to increase your allowance.",
        )

    if payload.agent_id is not None:
        ag = db.get(CameraAgent, payload.agent_id)
        if not ag or ag.owner_id != user.id or ag.is_revoked:
            raise HTTPException(status_code=400, detail="Invalid camera agent selected.")

    # Derive safe display source without any credentials
    if payload.camera_type in ("usb", "webcam"):
        idx = payload.device_index if payload.device_index is not None else 0
        display_source = f"device://{idx}"
    else:
        url = (payload.connection_url or "").strip()
        if not url and payload.ip_address:
            default_port = payload.port or (554 if payload.camera_type in ("rtsp", "wifi_rtsp", "onvif") else 80)
            url = f"rtsp://{payload.ip_address}:{default_port}/stream1"
        if not url:
            raise HTTPException(status_code=400, detail="Provide a connection URL or camera IP address.")
        display_source = mask_stream_url(url)
        payload.connection_url = url

    cam = Camera(
        owner_id=user.id,
        agent_id=payload.agent_id,
        name=payload.name.strip(),
        location=payload.location.strip() or "Unspecified",
        camera_type=payload.camera_type,
        display_source=display_source,
        ip_address=payload.ip_address,
        port=payload.port,
        device_index=payload.device_index if payload.camera_type in ("usb", "webcam") else None,
        confidence_threshold=payload.confidence_threshold,
        target_fps=payload.target_fps,
        connection_status="disconnected",
        ai_active=False,
    )
    db.add(cam)
    db.flush()

    cred = CameraCredential(
        camera_id=cam.id,
        encrypted_url=encrypt_secret(payload.connection_url),
        encrypted_username=encrypt_secret(payload.username),
        encrypted_password=encrypt_secret(payload.password),
        has_credentials=bool(payload.username or payload.password),
    )
    db.add(cred)
    db.commit()
    db.refresh(cam)
    return _serialize_camera(db, cam)


@router.get("/{camera_id}", response_model=CameraOut)
def get_camera(camera_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cam = _get_owned_camera(db, user, camera_id)
    return _serialize_camera(db, cam)


@router.put("/{camera_id}", response_model=CameraOut)
def update_camera(
    camera_id: int,
    payload: CameraUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cam = _get_owned_camera(db, user, camera_id)
    cred = db.scalar(select(CameraCredential).where(CameraCredential.camera_id == cam.id))
    if not cred:
        cred = CameraCredential(camera_id=cam.id)
        db.add(cred)

    if payload.name is not None:
        cam.name = payload.name.strip()
    if payload.location is not None:
        cam.location = payload.location.strip()
    if payload.camera_type is not None:
        cam.camera_type = payload.camera_type
    if payload.ip_address is not None:
        cam.ip_address = payload.ip_address
    if payload.port is not None:
        cam.port = payload.port
    if payload.device_index is not None:
        cam.device_index = payload.device_index
        if cam.camera_type in ("usb", "webcam"):
            cam.display_source = f"device://{payload.device_index}"
    if payload.confidence_threshold is not None:
        cam.confidence_threshold = payload.confidence_threshold
    if payload.target_fps is not None:
        cam.target_fps = payload.target_fps
    if payload.alarm_muted is not None:
        cam.alarm_muted = payload.alarm_muted

    if payload.connection_url is not None and payload.connection_url.strip():
        clean_url = payload.connection_url.strip()
        cam.display_source = mask_stream_url(clean_url)
        cred.encrypted_url = encrypt_secret(clean_url)
    if payload.username is not None and payload.username != "":
        cred.encrypted_username = encrypt_secret(payload.username)
        cred.has_credentials = True
    if payload.password is not None and payload.password != "":
        cred.encrypted_password = encrypt_secret(payload.password)
        cred.has_credentials = True

    db.commit()
    db.refresh(cam)
    return _serialize_camera(db, cam)


@router.delete("/{camera_id}", response_model=GenericMessage)
def delete_camera(camera_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cam = _get_owned_camera(db, user, camera_id)
    camera_manager.stop_camera(cam.id)
    db.delete(cam)
    db.commit()
    return GenericMessage(message="Camera removed successfully.")


@router.post("/{camera_id}/start", response_model=CameraOut)
def start_monitoring(
    camera_id: int,
    user: User = Depends(require_permission("live_monitoring")),
    db: Session = Depends(get_db),
):
    cam = _get_owned_camera(db, user, camera_id)
    if cam.agent_id is not None:
        cam.monitoring_desired = True
        cam.connection_status = "connecting"
        db.commit()
        db.refresh(cam)
        return _serialize_camera(db, cam)

    ok, msg = camera_manager.start_camera(cam)
    if not ok:
        raise HTTPException(status_code=429, detail=msg)
    cam.monitoring_desired = True
    cam.connection_status = "connecting"
    cam.last_error = None
    db.commit()
    db.refresh(cam)
    return _serialize_camera(db, cam)


@router.post("/{camera_id}/stop", response_model=CameraOut)
def stop_monitoring(camera_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cam = _get_owned_camera(db, user, camera_id)
    cam.monitoring_desired = False
    cam.ai_active = False
    cam.connection_status = "disconnected"
    db.commit()
    camera_manager.stop_camera(cam.id)
    db.refresh(cam)
    return _serialize_camera(db, cam)


@router.post("/{camera_id}/stream-token")
def mint_stream_token(
    camera_id: int,
    user: User = Depends(require_permission("live_monitoring")),
    db: Session = Depends(get_db),
):
    """Issue a short-lived single-camera token so <img src=...> never leaks main JWT or camera passwords."""
    cam = _get_owned_camera(db, user, camera_id)
    sid = getattr(user, "_current_session_id", "")
    token = create_stream_token(user.id, cam.id, sid)
    s = get_settings()
    return {
        "stream_token": token,
        "expires_in": s.stream_token_expire_seconds,
        "stream_url": f"/api/cameras/{cam.id}/stream?token={token}",
        "snapshot_url": f"/api/cameras/{cam.id}/frame?token={token}",
    }


def _authorize_stream_token(token: str, camera_id: int, db: Session) -> Camera:
    try:
        payload = decode_token(token, expected_type="stream")
        uid = int(payload["sub"])
        cid = int(payload["cid"])
        sid = str(payload.get("sid", ""))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired stream token.")
    if cid != camera_id:
        raise HTTPException(status_code=403, detail="Stream token does not grant access to this camera.")
    user = db.get(User, uid)
    if not user or user.status != "active":
        raise HTTPException(status_code=403, detail="Account is not active.")
    perms = db.scalar(select(UserPermission).where(UserPermission.user_id == uid))
    if perms and not perms.live_monitoring:
        raise HTTPException(status_code=403, detail="Live monitoring is disabled for this account.")
    if sid:
        rt = db.scalar(select(RefreshToken).where(RefreshToken.user_id == uid, RefreshToken.session_id == sid, RefreshToken.revoked.is_(False)))
        if not rt:
            raise HTTPException(status_code=401, detail="Session revoked.")
    cam = db.get(Camera, camera_id)
    if not cam or cam.owner_id != uid:
        raise HTTPException(status_code=404, detail="Camera not found.")
    return cam


@router.get("/{camera_id}/frame")
def get_single_frame(camera_id: int, token: str = Query(...), db: Session = Depends(get_db)):
    cam = _authorize_stream_token(token, camera_id, db)
    jpg = camera_manager.get_frame(cam.id, cam.name, cam.connection_status)
    return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/{camera_id}/stream")
async def stream_mjpeg(camera_id: int, token: str = Query(...)):
    from app.db.database import SessionLocal
    db = SessionLocal()
    try:
        cam = _authorize_stream_token(token, camera_id, db)
        cam_id = cam.id
        cam_name = cam.name
        cam_status = cam.connection_status
    finally:
        db.close()

    async def _gen():
        last_seq = -2
        last_sent = 0.0
        try:
            while True:
                jpg, seq = camera_manager.get_frame_with_seq(cam_id, cam_name, cam_status)
                now = asyncio.get_running_loop().time()
                # Send immediately when a new frame arrives (or every 1.5s as keepalive)
                if seq != last_seq or (now - last_sent) >= 1.5:
                    last_seq = seq
                    last_sent = now
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        b"Content-Length: " + str(len(jpg)).encode() + b"\r\n\r\n"
                        + jpg + b"\r\n"
                    )
                    await asyncio.sleep(0.03)
                else:
                    await asyncio.sleep(0.02)
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        _gen(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
