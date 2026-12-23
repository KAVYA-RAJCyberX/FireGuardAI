"""FastAPI security dependencies: auth, RBAC, active status, tenant isolation, permissions, agent auth."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Optional

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import decode_token, hash_token
from app.db.database import get_db
from app.db.models import (
    Camera,
    CameraAgent,
    RefreshToken,
    Role,
    User,
    UserCameraLimit,
    UserPermission,
)
from app.schemas.schemas import CameraLimitOut, PermissionOut, SubscriptionOut, UserOut

bearer_scheme = HTTPBearer(auto_error=False)


def serialize_user(db: Session, user: User) -> UserOut:
    role = db.get(Role, user.role_id)
    cam_count = db.scalar(select(func.count(Camera.id)).where(Camera.owner_id == user.id)) or 0
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        company_name=user.company_name,
        role=role.name if role else "user",
        status=user.status,
        email_verified=bool(user.email_verified),
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        camera_limit=CameraLimitOut.model_validate(user.camera_limit) if user.camera_limit else None,
        camera_count=cam_count,
        permissions=PermissionOut.model_validate(user.permissions) if user.permissions else None,
        subscription=SubscriptionOut.model_validate(user.subscription) if user.subscription else None,
    )


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _verify_session_active(db: Session, user_id: int, session_id: str) -> bool:
    rt = db.scalar(
        select(RefreshToken).where(
            RefreshToken.user_id == user_id,
            RefreshToken.session_id == session_id,
            RefreshToken.revoked.is_(False),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
    )
    return rt is not None


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
        user_id = int(payload["sub"])
        session_id = str(payload.get("sid", ""))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token.")

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found.")
    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account is {user.status}. Access to protected services is blocked.",
        )
    if session_id and not _verify_session_active(db, user.id, session_id):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked.")

    # Attach session id for stream token minting
    user._current_session_id = session_id  # type: ignore[attr-defined]
    return user


def require_admin(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    role = db.get(Role, user.role_id)
    if not role or role.name != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator privileges required.")
    return user


def require_permission(module_name: str) -> Callable:
    def _checker(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        role = db.get(Role, user.role_id)
        if role and role.name == "admin":
            return user
        perms = db.scalar(select(UserPermission).where(UserPermission.user_id == user.id))
        if perms is not None and not getattr(perms, module_name, True):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Module '{module_name}' is disabled for your account by the administrator.",
            )
        return user
    return _checker


def get_camera_limit(db: Session, user_id: int) -> int:
    lim = db.scalar(select(UserCameraLimit).where(UserCameraLimit.user_id == user_id))
    return lim.max_cameras if lim else 2


def authenticate_agent(
    x_agent_key: Optional[str] = Header(default=None, alias="X-Agent-Key"),
    db: Session = Depends(get_db),
) -> CameraAgent:
    if not x_agent_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Agent-Key header.")
    key_hash = hash_token(x_agent_key.strip())
    agent = db.scalar(select(CameraAgent).where(CameraAgent.api_key_hash == key_hash))
    if not agent:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid agent API key.")
    if agent.is_revoked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Camera agent has been revoked.")
    owner = db.get(User, agent.owner_id)
    if not owner or owner.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Agent owner account is not active.")
    return agent
