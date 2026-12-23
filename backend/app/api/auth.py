"""Authentication API: setup-admin, register, login, refresh rotation, logout, forgot/reset password."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, serialize_user
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    rate_limiter,
    validate_password_strength,
    verify_password,
)
from app.db.database import get_db
from app.db.init_db import provision_user_defaults
from app.db.models import ApplicationSetting, EmailVerificationToken, PasswordResetToken, RefreshToken, Role, User
from app.schemas.schemas import (
    ForgotPasswordRequest,
    GenericMessage,
    LoginRequest,
    RefreshRequest,
    ResetPasswordRequest,
    SetupAdminRequest,
    TokenResponse,
    UserRegisterRequest,
    VerifyEmailRequest,
)
from app.services.system_ops import log_admin_action

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _ensure_rate_limit(request: Request, bucket: str) -> None:
    s = get_settings()
    ip = get_client_ip(request)
    if not rate_limiter.allow(f"{bucket}:{ip}", s.auth_rate_limit_per_minute, window_seconds=60):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please wait a minute and try again.",
        )


def _issue_session_tokens(db: Session, user: User, request: Request) -> TokenResponse:
    s = get_settings()
    role = db.get(Role, user.role_id)
    role_name = role.name if role else "user"
    session_id = secrets.token_hex(16)
    raw_refresh = generate_opaque_token(40)
    expires_at = datetime.now(timezone.utc) + timedelta(days=s.refresh_token_expire_days)

    db.add(
        RefreshToken(
            user_id=user.id,
            session_id=session_id,
            token_hash=hash_token(raw_refresh),
            user_agent=(request.headers.get("user-agent") or "")[:250],
            ip_address=get_client_ip(request),
            expires_at=expires_at,
        )
    )
    user.last_login_at = datetime.now(timezone.utc)
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()
    db.refresh(user)

    access_token = create_access_token(user.id, role_name, user.email, session_id)
    return TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=s.access_token_expire_minutes * 60,
        user=serialize_user(db, user),
    )


@router.get("/setup-status")
def setup_status(db: Session = Depends(get_db)):
    admin_role = db.scalar(select(Role).where(Role.name == "admin"))
    has_admin = False
    if admin_role:
        has_admin = db.scalar(select(User).where(User.role_id == admin_role.id)) is not None
    reg_setting = db.get(ApplicationSetting, "allow_self_registration")
    allow_reg = bool(reg_setting.value_json.get("enabled", True)) if reg_setting else True
    return {
        "needs_admin_setup": not has_admin,
        "allow_self_registration": allow_reg,
    }


@router.post("/setup-admin", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def setup_initial_admin(payload: SetupAdminRequest, request: Request, db: Session = Depends(get_db)):
    """One-time secure administrator creation. Disabled immediately after the first admin exists."""
    _ensure_rate_limit(request, "setup_admin")
    admin_role = db.scalar(select(Role).where(Role.name == "admin"))
    if not admin_role:
        raise HTTPException(status_code=500, detail="Admin role not seeded.")
    if db.scalar(select(User).where(User.role_id == admin_role.id)):
        raise HTTPException(status_code=403, detail="Initial administrator account has already been configured.")

    pw_err = validate_password_strength(payload.password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)

    email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email is already registered.")

    admin_user = User(
        role_id=admin_role.id,
        email=email,
        full_name=payload.full_name.strip(),
        company_name="FireGuard AI Platform",
        password_hash=hash_password(payload.password),
        status="active",
        email_verified=True,
    )
    db.add(admin_user)
    db.flush()
    provision_user_defaults(db, admin_user, max_cameras=50, max_agents=20, plan_name="enterprise", monthly_price_usd=0.0)
    log_admin_action(db, admin_user.id, "initial_admin_setup", admin_user.id, None, {"email": email}, get_client_ip(request))
    db.flush()
    return _issue_session_tokens(db, admin_user, request)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, request: Request, db: Session = Depends(get_db)):
    _ensure_rate_limit(request, "register")
    reg_setting = db.get(ApplicationSetting, "allow_self_registration")
    if reg_setting and not reg_setting.value_json.get("enabled", True):
        raise HTTPException(status_code=403, detail="Self-registration is currently disabled by the administrator.")

    pw_err = validate_password_strength(payload.password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)

    email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user_role = db.scalar(select(Role).where(Role.name == "user"))
    if not user_role:
        raise HTTPException(status_code=500, detail="User role not seeded.")

    default_lim_setting = db.get(ApplicationSetting, "default_user_camera_limit")
    default_max_cams = int(default_lim_setting.value_json.get("max_cameras", 2)) if default_lim_setting else 2

    user = User(
        role_id=user_role.id,
        email=email,
        full_name=payload.full_name.strip(),
        company_name=payload.company_name.strip(),
        password_hash=hash_password(payload.password),
        status="active",
        email_verified=False,
    )
    db.add(user)
    db.flush()
    provision_user_defaults(db, user, max_cameras=default_max_cams, max_agents=2, plan_name="starter", monthly_price_usd=49.0)
    db.flush()
    return _issue_session_tokens(db, user, request)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    _ensure_rate_limit(request, "login")
    s = get_settings()
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))

    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    now = datetime.now(timezone.utc)
    if user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is temporarily locked due to too many failed login attempts. Try again later or contact your administrator.",
        )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= s.max_failed_login_attempts:
            user.locked_until = now + timedelta(minutes=s.account_lockout_minutes)
            if user.status == "active":
                user.status = "locked"
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    # Auto-unlock if temporary lock expired
    if user.status == "locked" and user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) <= now:
        user.status = "active"
        user.locked_until = None
        user.failed_login_attempts = 0

    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account is {user.status}. Please contact your administrator.",
        )

    return _issue_session_tokens(db, user, request)


@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    """Rotate refresh tokens securely and revoke the session on token reuse."""
    s = get_settings()
    tok_hash = hash_token(payload.refresh_token.strip())
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == tok_hash))
    if not rt:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    if rt.revoked:
        # Possible token replay: revoke entire session family
        siblings = db.scalars(select(RefreshToken).where(RefreshToken.session_id == rt.session_id)).all()
        for sib in siblings:
            sib.revoked = True
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token reuse detected. Session revoked.")

    exp = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        rt.revoked = True
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = db.get(User, rt.user_id)
    if not user or user.status != "active":
        rt.revoked = True
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is not active.")

    # Rotate: revoke old token, issue new token within same session_id
    rt.revoked = True
    new_raw = generate_opaque_token(40)
    db.add(
        RefreshToken(
            user_id=user.id,
            session_id=rt.session_id,
            token_hash=hash_token(new_raw),
            user_agent=(request.headers.get("user-agent") or "")[:250],
            ip_address=get_client_ip(request),
            expires_at=datetime.now(timezone.utc) + timedelta(days=s.refresh_token_expire_days),
        )
    )
    db.commit()

    role = db.get(Role, user.role_id)
    access_token = create_access_token(user.id, role.name if role else "user", user.email, rt.session_id)
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_raw,
        expires_in=s.access_token_expire_minutes * 60,
        user=serialize_user(db, user),
    )


@router.post("/logout", response_model=GenericMessage)
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sid = getattr(user, "_current_session_id", None)
    if sid:
        tokens = db.scalars(
            select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.session_id == sid)
        ).all()
        for t in tokens:
            t.revoked = True
        db.commit()
    return GenericMessage(message="Logged out successfully.")


@router.get("/sessions")
def list_sessions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False), RefreshToken.expires_at > now)
        .order_by(RefreshToken.created_at.desc())
    ).all()
    current_sid = getattr(user, "_current_session_id", "")
    seen = set()
    sessions: List[dict] = []
    for r in rows:
        if r.session_id in seen:
            continue
        seen.add(r.session_id)
        sessions.append(
            {
                "session_id": r.session_id,
                "ip_address": r.ip_address,
                "user_agent": r.user_agent,
                "created_at": r.created_at.isoformat(),
                "expires_at": r.expires_at.isoformat(),
                "is_current": r.session_id == current_sid,
            }
        )
    return sessions


@router.delete("/sessions/{session_id}", response_model=GenericMessage)
def revoke_session(session_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.session_id == session_id)
    ).all()
    if not rows:
        raise HTTPException(status_code=404, detail="Session not found.")
    for r in rows:
        r.revoked = True
    db.commit()
    return GenericMessage(message="Session revoked.")


@router.post("/forgot-password", response_model=GenericMessage)
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    _ensure_rate_limit(request, "forgot_password")
    s = get_settings()
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        # Avoid account enumeration
        return GenericMessage(message="If an account matches that email, password reset instructions have been prepared.")

    raw_token = generate_opaque_token(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=s.reset_token_expire_minutes),
        )
    )
    db.commit()

    # In development when SMTP is unconfigured, return the token hint for local testing only
    dev_detail = None
    if s.smtp_enabled and s.smtp_host:
        try:
            from app.services.notifications import notification_service
            from app.db.models import Notification
            reset_link = f"{s.frontend_url}/reset-password?token={raw_token}"
            n = Notification(
                owner_id=user.id,
                channel="email",
                recipient=user.email,
                title="FireGuard AI — Password Reset",
                body=f"Use this link to reset your password (expires in {s.reset_token_expire_minutes} min):\n{reset_link}",
                status="queued",
            )
            db.add(n)
            db.flush()
            notification_service._send_email(n, user.email)
            db.commit()
        except Exception:
            logger.warning("Password reset email failed for %s", user.email)
    elif s.app_env.lower() != "production":
        dev_detail = {
            "note": "SMTP is not configured; returning reset token only because APP_ENV != production.",
            "reset_token": raw_token,
        }

    return GenericMessage(
        message="If an account matches that email, password reset instructions have been prepared.",
        detail=dev_detail,
    )


@router.post("/reset-password", response_model=GenericMessage)
def reset_password(payload: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    _ensure_rate_limit(request, "reset_password")
    pw_err = validate_password_strength(payload.new_password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)

    tok = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(payload.token.strip())))
    if not tok or tok.used:
        raise HTTPException(status_code=400, detail="Invalid or already used password reset token.")
    exp = tok.expires_at if tok.expires_at.tzinfo else tok.expires_at.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Password reset token has expired.")

    user = db.get(User, tok.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User account not found.")

    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    if user.status == "locked":
        user.status = "active"
    tok.used = True

    # Revoke existing sessions
    rts = db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.revoked.is_(False))).all()
    for r in rts:
        r.revoked = True
    db.commit()
    return GenericMessage(message="Password has been reset. Please log in with your new password.")


@router.get("/me")
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return serialize_user(db, user)


@router.post("/send-verification", response_model=GenericMessage)
def send_email_verification(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _ensure_rate_limit(request, "verify_email")
    if user.email_verified:
        return GenericMessage(message="Email is already verified.")
    s = get_settings()
    raw_token = generate_opaque_token(32)
    db.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
    )
    db.commit()

    dev_detail = None
    if s.smtp_enabled and s.smtp_host:
        try:
            from app.services.notifications import notification_service
            from app.db.models import Notification
            verify_link = f"{s.frontend_url.rstrip('/')}/verify-email?token={raw_token}"
            n = Notification(
                owner_id=user.id,
                channel="email",
                recipient=user.email,
                title="FireGuard AI — Verify Your Email",
                body=f"Verify your email address by opening:\n{verify_link}",
                status="queued",
            )
            db.add(n)
            db.flush()
            notification_service._send_email(n, user.email)
            db.commit()
        except Exception:
            logger.warning("Verification email failed for %s", user.email)
    elif s.app_env.lower() != "production":
        dev_detail = {
            "note": "SMTP is not configured; returning verification token only because APP_ENV != production.",
            "verification_token": raw_token,
        }

    return GenericMessage(message="Verification email prepared.", detail=dev_detail)


@router.post("/verify-email", response_model=GenericMessage)
def verify_email(payload: VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    _ensure_rate_limit(request, "verify_email")
    tok = db.scalar(select(EmailVerificationToken).where(EmailVerificationToken.token_hash == hash_token(payload.token.strip())))
    if not tok or tok.used:
        raise HTTPException(status_code=400, detail="Invalid or already used verification token.")
    exp = tok.expires_at if tok.expires_at.tzinfo else tok.expires_at.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Verification token has expired.")
    user = db.get(User, tok.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    user.email_verified = True
    tok.used = True
    db.commit()
    return GenericMessage(message="Email verified successfully.")
