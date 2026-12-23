"""Production-readiness test suite: unit, smoke, auth-every-endpoint, regression, DB restore, and YOLO26 evals."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

_TMP = Path(tempfile.mkdtemp(prefix="fg_prod_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'prod.db').as_posix()}"
os.environ["SNAPSHOT_DIR"] = str(_TMP / "snaps")
os.environ["BACKUP_DIR"] = str(_TMP / "backups")
os.environ["APP_ENV"] = "development"
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "300"

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.logging import redact_secrets
from app.core.security import (
    SlidingWindowRateLimiter,
    decrypt_secret,
    encrypt_secret,
    mask_stream_url,
    validate_password_strength,
)
from app.db.database import Base, SessionLocal, engine
from app.db.init_db import init_db
from app.db.models import User
from app.main import app
from app.services.notifications import NotificationService
from app.services.system_ops import create_database_backup, restore_database_backup
from app.services.yolo_engine import InferenceConfig, YOLOFireEngine, yolo_engine


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    db = SessionLocal()
    try:
        init_db(db)
    finally:
        db.close()
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# 1. Unit Tests
# ---------------------------------------------------------------------------
def test_unit_security_and_validation_helpers():
    assert validate_password_strength("short") is not None
    assert validate_password_strength("alllowercase1") is not None
    assert validate_password_strength("NoDigitsHere") is not None
    assert validate_password_strength("ValidPass123!") is None

    ct = encrypt_secret("SuperSecret#99")
    assert ct and ct != "SuperSecret#99"
    assert decrypt_secret(ct) == "SuperSecret#99"

    assert mask_stream_url("rtsp://admin:Pass@123@10.0.0.5:554/s1") == "rtsp://***:***@10.0.0.5:554/s1"
    assert "Pass123" not in redact_secrets("password=Pass123 rtsp://u:Pass123@1.2.3.4/s")

    rl = SlidingWindowRateLimiter()
    assert rl.allow("k", 2, 60) is True
    assert rl.allow("k", 2, 60) is True
    assert rl.allow("k", 2, 60) is False

    url, topic = NotificationService.validate_ntfy_config("https://ntfy.sh/", "fireguard-abc123")
    assert url == "https://ntfy.sh"
    assert topic == "fireguard-abc123"


# ---------------------------------------------------------------------------
# 2. Smoke Tests (Health, Performance Headers, Cache Headers, SEO/OG Assets)
# ---------------------------------------------------------------------------
def test_smoke_health_headers_and_seo_assets(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert "X-Process-Time-Ms" in r.headers
    assert r.headers.get("Cache-Control") == "no-store"
    body = r.json()
    assert body["status"] == "ok"
    assert "performance" in body
    assert body["performance"]["total_requests"] >= 1

    pub_dir = ROOT_DIR / "frontend" / "public"
    for fname in ("robots.txt", "sitemap.xml", "favicon.svg", "og-image.svg"):
        p = pub_dir / fname
        assert p.exists() and p.stat().st_size > 20, f"Missing SEO/OG asset: {p}"


# ---------------------------------------------------------------------------
# 3. Auth Check on EVERY Protected Endpoint
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/auth/me"),
        ("GET", "/api/auth/sessions"),
        ("POST", "/api/auth/send-verification"),
        ("GET", "/api/user/dashboard"),
        ("PUT", "/api/user/profile"),
        ("DELETE", "/api/user/account"),
        ("GET", "/api/cameras"),
        ("POST", "/api/cameras"),
        ("POST", "/api/cameras/discover"),
        ("GET", "/api/events"),
        ("GET", "/api/notifications"),
        ("GET", "/api/notifications/preferences"),
        ("GET", "/api/notifications/devices"),
        ("GET", "/api/agents"),
        ("GET", "/api/analytics/summary"),
        ("GET", "/api/admin/overview"),
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/system-health"),
        ("GET", "/api/admin/audit-logs"),
        ("GET", "/api/admin/model-config"),
        ("POST", "/api/admin/backup"),
    ],
)
def test_auth_required_on_every_protected_endpoint(client, method, path):
    resp = client.request(method, path)
    assert resp.status_code in (401, 403), f"{method} {path} returned {resp.status_code} without auth"


# ---------------------------------------------------------------------------
# 4. Regression Tests: Password Reset, Email Verification, Analytics, Delete Account
# ---------------------------------------------------------------------------
def test_regression_password_reset_email_verify_analytics_and_account_delete(client):
    # Setup admin once
    client.post(
        "/api/auth/setup-admin",
        json={"email": "admin@fireguard.org", "full_name": "Admin", "password": "AdminPassword123!"},
    )
    reg = client.post(
        "/api/auth/register",
        json={"email": "flow@example.com", "full_name": "Flow User", "company_name": "Co", "password": "UserPass123!"},
    )
    assert reg.status_code == 201
    tok = reg.json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # Email verification flow
    assert client.get("/api/auth/me", headers=hdr).json()["email_verified"] is False
    sv = client.post("/api/auth/send-verification", headers=hdr)
    assert sv.status_code == 200
    v_token = sv.json()["detail"]["verification_token"]
    ve = client.post("/api/auth/verify-email", json={"token": v_token})
    assert ve.status_code == 200
    assert client.get("/api/auth/me", headers=hdr).json()["email_verified"] is True

    # Password reset flow
    fp = client.post("/api/auth/forgot-password", json={"email": "flow@example.com"})
    assert fp.status_code == 200
    r_token = fp.json()["detail"]["reset_token"]
    rp = client.post("/api/auth/reset-password", json={"token": r_token, "new_password": "NewUserPass456!"})
    assert rp.status_code == 200
    assert client.post("/api/auth/login", json={"email": "flow@example.com", "password": "UserPass123!"}).status_code == 401
    login2 = client.post("/api/auth/login", json={"email": "flow@example.com", "password": "NewUserPass456!"})
    assert login2.status_code == 200
    hdr2 = {"Authorization": f"Bearer {login2.json()['access_token']}"}

    # Add camera with XSS/injection-like string (stored safely, no crash)
    cam = client.post(
        "/api/cameras",
        headers=hdr2,
        json={"name": "<script>alert(1)</script> '; DROP TABLE users;--", "location": "Lab", "camera_type": "webcam", "device_index": 0},
    )
    assert cam.status_code == 201

    # Analytics summary
    an = client.get("/api/analytics/summary?days=7", headers=hdr2)
    assert an.status_code == 200
    assert len(an.json()["daily_events"]) == 7

    # Account deletion (wrong password blocked, right password deletes)
    bad_del = client.request("DELETE", "/api/user/account", headers=hdr2, json={"password": "WrongPassword1!"})
    assert bad_del.status_code == 400
    ok_del = client.request("DELETE", "/api/user/account", headers=hdr2, json={"password": "NewUserPass456!"})
    assert ok_del.status_code == 200
    assert client.post("/api/auth/login", json={"email": "flow@example.com", "password": "NewUserPass456!"}).status_code == 401


# ---------------------------------------------------------------------------
# 5. Actual Database Backup & Restore Verification
# ---------------------------------------------------------------------------
def test_database_backup_and_actual_restore(client):
    reg = client.post(
        "/api/auth/register",
        json={"email": "restore_check@example.com", "full_name": "Restore User", "company_name": "Co", "password": "UserPass123!"},
    )
    assert reg.status_code == 201

    b = create_database_backup()
    assert b["status"] == "created"
    fname = b["filename"]

    # Mutate DB: delete the user directly
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="restore_check@example.com").first()
        assert u is not None
        db.delete(u)
        db.commit()
        assert db.query(User).filter_by(email="restore_check@example.com").first() is None
    finally:
        db.close()

    # Dispose engine connections, restore from backup, and verify user is back!
    engine.dispose()
    res = restore_database_backup(fname)
    assert res["status"] == "restored"

    db2 = SessionLocal()
    try:
        u_after = db2.query(User).filter_by(email="restore_check@example.com").first()
        assert u_after is not None, "Restored database did not recover the backed-up user!"
    finally:
        db2.close()


# ---------------------------------------------------------------------------
# 6. Model Evals (Positive Fire Scene, Negative Blank Scene, Missing Fallback)
# ---------------------------------------------------------------------------
def test_yolo26_model_evals_and_missing_fallback():
    assert yolo_engine.load_model() is True

    # Positive eval on controlled fire image
    fire_img_path = ROOT_DIR / "data" / "test_fire_scene.jpg"
    if fire_img_path.exists():
        img = cv2.imread(str(fire_img_path))
        res = yolo_engine.infer(img, conf_override=0.25)
        fire_boxes = [d for d in res.detections if d.label == "fire"]
        assert len(fire_boxes) >= 1, f"Expected fire detection on {fire_img_path.name}"
        b = fire_boxes[0].bbox
        assert b[2] > b[0] and b[3] > b[1]
        assert 0.25 <= fire_boxes[0].confidence <= 1.0

    # Negative eval on solid dark frame -> 0 false positive fire detections
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    neg = yolo_engine.infer(blank, conf_override=0.25)
    assert [d for d in neg.detections if d.label == "fire"] == []

    # Missing model fallback: cleanly reports missing without faking another model
    bad_eng = YOLOFireEngine()
    bad_eng.update_config(InferenceConfig(model_path="models/fire/nonexistent.pt"), reload_if_changed=True)
    assert bad_eng.status_snapshot()["status"] == "missing"
