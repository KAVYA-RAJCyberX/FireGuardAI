"""Comprehensive automated test suite for FireGuard AI covering TEST 1–20 workflows."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

# Point tests at an isolated temporary SQLite database before importing app
_TMP_DIR = Path(tempfile.mkdtemp(prefix="fireguard_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'test.db').as_posix()}"
os.environ["SNAPSHOT_DIR"] = str(_TMP_DIR / "snapshots")
os.environ["BACKUP_DIR"] = str(_TMP_DIR / "backups")
os.environ["APP_ENV"] = "development"
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "200"

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.logging import redact_secrets
from app.core.security import decrypt_secret, rate_limiter
from app.db.database import Base, SessionLocal, engine
from app.db.init_db import init_db
from app.db.models import CameraCredential, DetectionEvent, AdminActivityLog
from app.main import app
from app.services.event_manager import DetectionEventManager
from app.services.system_ops import create_database_backup
from app.services.yolo_engine import DetectionBox, InferenceConfig, YOLOFireEngine, yolo_engine


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    db = SessionLocal()
    try:
        init_db(db)
    finally:
        db.close()
    rate_limiter.clear()
    with TestClient(app) as c:
        yield c


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_00_all_required_tables_exist(client):
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    required = {
        "users",
        "roles",
        "cameras",
        "camera_credentials",
        "camera_agents",
        "detection_events",
        "notifications",
        "user_permissions",
        "user_camera_limits",
        "subscriptions",
        "device_tokens",
        "admin_activity_logs",
        "application_settings",
        "model_configurations",
        "refresh_tokens",
        "password_reset_tokens",
    }
    missing = required - tables
    assert not missing, f"Missing DB tables: {missing}"


def test_01_02_setup_admin_register_user_and_admin_visibility(client):
    # Setup status shows admin needed
    st = client.get("/api/auth/setup-status").json()
    assert st["needs_admin_setup"] is True

    # One-time admin creation succeeds
    r_admin = client.post(
        "/api/auth/setup-admin",
        json={"email": "admin@fireguard.org", "full_name": "Platform Admin", "password": "AdminPassword123!"},
    )
    assert r_admin.status_code == 201, r_admin.text
    admin_tokens = r_admin.json()
    assert admin_tokens["user"]["role"] == "admin"

    # Second setup-admin attempt MUST be blocked
    r_dup = client.post(
        "/api/auth/setup-admin",
        json={"email": "hacker@example.org", "full_name": "Bad Actor", "password": "BadPassword123!"},
    )
    assert r_dup.status_code == 403

    # TEST 1: Register normal user A and log in
    r_user = client.post(
        "/api/auth/register",
        json={
            "email": "customer_a@example.com",
            "full_name": "Customer A",
            "company_name": "Warehouse Alpha",
            "password": "UserPassword123!",
        },
    )
    assert r_user.status_code == 201, r_user.text
    user_a = r_user.json()["user"]
    assert user_a["role"] == "user"

    r_login = client.post(
        "/api/auth/login",
        json={"email": "customer_a@example.com", "password": "UserPassword123!"},
    )
    assert r_login.status_code == 200
    a_tokens = r_login.json()

    # Register user B for tenant isolation tests
    r_b = client.post(
        "/api/auth/register",
        json={
            "email": "customer_b@example.com",
            "full_name": "Customer B",
            "company_name": "Shop Beta",
            "password": "UserPassword123!",
        },
    )
    assert r_b.status_code == 201
    b_tokens = r_b.json()

    # TEST 2: Admin logs in and sees registered user
    r_users = client.get("/api/admin/users", headers=_auth(admin_tokens["access_token"]))
    assert r_users.status_code == 200
    emails = {u["email"] for u in r_users.json()}
    assert "customer_a@example.com" in emails
    assert "customer_b@example.com" in emails

    # Normal user CANNOT access admin routes
    assert client.get("/api/admin/users", headers=_auth(a_tokens["access_token"])).status_code == 403

    # Save state for subsequent tests
    client.app.state._t = {
        "admin": admin_tokens,
        "a": a_tokens,
        "b": b_tokens,
        "a_id": user_a["id"],
        "b_id": b_tokens["user"]["id"],
    }


def test_03_04_05_camera_limits_and_credential_encryption(client):
    st = client.app.state._t
    admin_hdr = _auth(st["admin"]["access_token"])
    a_hdr = _auth(st["a"]["access_token"])

    # TEST 3: Admin sets 2-camera limit for Customer A
    r_lim = client.put(
        f"/api/admin/users/{st['a_id']}/limits",
        headers=admin_hdr,
        json={"max_cameras": 2, "max_agents": 2},
    )
    assert r_lim.status_code == 200
    assert r_lim.json()["camera_limit"]["max_cameras"] == 2

    # TEST 4: User A adds 2 cameras (one USB, one RTSP with secret credentials)
    c1 = client.post(
        "/api/cameras",
        headers=a_hdr,
        json={"name": "Lobby Webcam", "location": "Ground Floor", "camera_type": "webcam", "device_index": 0},
    )
    assert c1.status_code == 201, c1.text

    c2 = client.post(
        "/api/cameras",
        headers=a_hdr,
        json={
            "name": "Warehouse RTSP 01",
            "location": "Bay 2",
            "camera_type": "rtsp",
            "connection_url": "rtsp://secretuser:SuperSecretPass99@192.168.1.50:554/stream1",
            "username": "secretuser",
            "password": "SuperSecretPass99",
        },
    )
    assert c2.status_code == 201, c2.text
    c2_json = c2.json()

    # TEST 19: Camera password & secret username MUST NEVER appear in API responses
    raw_resp = c2.text
    assert "SuperSecretPass99" not in raw_resp
    assert "secretuser" not in raw_resp
    assert c2_json["has_credentials"] is True
    assert "***:***@" in c2_json["display_source"]

    # Verify stored DB credentials are actually Fernet encrypted (not plaintext)
    db = SessionLocal()
    try:
        cred = db.query(CameraCredential).filter_by(camera_id=c2_json["id"]).first()
        assert cred is not None
        assert "SuperSecretPass99" not in (cred.encrypted_password or "")
        assert decrypt_secret(cred.encrypted_password) == "SuperSecretPass99"
    finally:
        db.close()

    # Verify log redactor strips embedded creds
    assert "SuperSecretPass99" not in redact_secrets("Error opening rtsp://admin:SuperSecretPass99@10.0.0.5:554/h264")

    # TEST 5: User A MUST be prevented from adding a 3rd camera
    c3 = client.post(
        "/api/cameras",
        headers=a_hdr,
        json={"name": "Unauthorized 3rd Cam", "location": "Roof", "camera_type": "rtsp", "connection_url": "rtsp://10.0.0.9/s1"},
    )
    assert c3.status_code == 403
    assert "limit reached" in c3.json()["detail"].lower()

    st["cam1_id"] = c1.json()["id"]
    st["cam2_id"] = c2_json["id"]


def test_18_tenant_isolation_and_stream_token_scoping(client):
    st = client.app.state._t
    a_hdr = _auth(st["a"]["access_token"])
    b_hdr = _auth(st["b"]["access_token"])

    # User B sees 0 cameras and cannot read/edit/delete User A's camera
    assert client.get("/api/cameras", headers=b_hdr).json() == []
    assert client.get(f"/api/cameras/{st['cam2_id']}", headers=b_hdr).status_code == 404
    assert client.delete(f"/api/cameras/{st['cam2_id']}", headers=b_hdr).status_code == 404
    assert client.post(f"/api/cameras/{st['cam2_id']}/stream-token", headers=b_hdr).status_code == 404

    # Stream token minted for cam1 CANNOT access cam2
    tok_res = client.post(f"/api/cameras/{st['cam1_id']}/stream-token", headers=a_hdr)
    assert tok_res.status_code == 200
    tok = tok_res.json()["stream_token"]
    assert client.get(f"/api/cameras/{st['cam1_id']}/frame?token={tok}").status_code == 200
    assert client.get(f"/api/cameras/{st['cam2_id']}/frame?token={tok}").status_code == 403


def test_refresh_token_rotation_and_reuse_detection(client):
    st = client.app.state._t
    old_refresh = st["b"]["refresh_token"]
    r1 = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert r1.status_code == 200
    new_refresh = r1.json()["refresh_token"]
    assert new_refresh != old_refresh

    # Reusing the rotated-out old refresh token MUST fail & revoke session
    r_reuse = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert r_reuse.status_code == 401
    assert "reuse" in r_reuse.json()["detail"].lower()

    # Subsequent refresh with the sibling token MUST also fail (session family revoked)
    r_after = client.post("/api/auth/refresh", json={"refresh_token": new_refresh})
    assert r_after.status_code == 401


def test_agent_lifecycle_and_revocation(client):
    st = client.app.state._t
    a_hdr = _auth(st["a"]["access_token"])

    reg = client.post("/api/agents/register", headers=a_hdr, json={"name": "Site-PC-01", "hostname": "win-cam-01"})
    assert reg.status_code == 201
    agent_id = reg.json()["agent"]["id"]
    api_key = reg.json()["api_key"]

    hb = client.post(
        "/api/agents/heartbeat",
        headers={"X-Agent-Key": api_key},
        json={"hostname": "win-cam-01", "os_info": "Windows 11", "metrics": {"cpu_percent": 12.5}},
    )
    assert hb.status_code == 200

    # Revoke agent -> further heartbeats blocked
    rev = client.delete(f"/api/agents/{agent_id}/revoke", headers=a_hdr)
    assert rev.status_code == 200
    hb2 = client.post("/api/agents/heartbeat", headers={"X-Agent-Key": api_key}, json={"hostname": "win-cam-01"})
    assert hb2.status_code == 403


def test_module_permission_enforcement(client):
    st = client.app.state._t
    admin_hdr = _auth(st["admin"]["access_token"])
    a_hdr = _auth(st["a"]["access_token"])

    # Admin disables camera_discovery for User A
    r = client.put(
        f"/api/admin/users/{st['a_id']}/permissions",
        headers=admin_hdr,
        json={"camera_discovery": False},
    )
    assert r.status_code == 200
    assert client.post("/api/cameras/discover", headers=a_hdr).status_code == 403

    # Re-enable
    client.put(
        f"/api/admin/users/{st['a_id']}/permissions",
        headers=admin_hdr,
        json={"camera_discovery": True},
    )


def test_09_10_yolo26_model_loads_and_infers_and_never_fakes_missing():
    # Missing weights MUST report 'missing', never substitute unrelated pretrained model
    missing_engine = YOLOFireEngine()
    missing_engine.update_config(InferenceConfig(model_path="models/fire/DOES_NOT_EXIST.pt"), reload_if_changed=True)
    snap_missing = missing_engine.status_snapshot()
    assert snap_missing["status"] == "missing"
    assert snap_missing["file_exists"] is False

    # TEST 9: Actual supplied trained YOLO26 model loads cleanly
    loaded = yolo_engine.load_model()
    assert loaded is True, yolo_engine.status_snapshot()
    snap = yolo_engine.status_snapshot()
    assert snap["status"] == "ready"
    assert snap["classes"] == {0: "fire", 1: "other", 2: "smoke"}

    # TEST 10: Real inference executes on a synthetic BGR frame without errors
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.circle(frame, (320, 240), 60, (0, 120, 255), -1)
    res = yolo_engine.infer(frame)
    assert res.inference_ms >= 0.0
    assert res.model_name == "best.pt"
    annotated = yolo_engine.annotate_frame(frame, res.detections, "Test Cam", True, "clear")
    assert annotated.shape == frame.shape


def test_11_13_event_manager_confirmation_and_notification_honesty(client):
    st = client.app.state._t
    em = DetectionEventManager()
    frame = np.zeros((320, 480, 3), dtype=np.uint8)
    det = [DetectionBox(label="fire", class_id=0, confidence=0.88, bbox=[100, 100, 220, 220], bbox_norm=[0.2, 0.3, 0.45, 0.7])]

    # Frame 1 -> 'detected' (NOT confirmed yet, prevents single-frame false alarms)
    s1 = em.process_detections(st["cam2_id"], st["a_id"], "Warehouse RTSP 01", "Bay 2", False, det, frame, "best.pt")
    assert s1 == "detected"

    # Frame 2 -> still 'detected'
    s2 = em.process_detections(st["cam2_id"], st["a_id"], "Warehouse RTSP 01", "Bay 2", False, det, frame, "best.pt")
    assert s2 == "detected"

    # Frame 3 -> 'confirmed' (persists event + snapshot + notifications!)
    s3 = em.process_detections(st["cam2_id"], st["a_id"], "Warehouse RTSP 01", "Bay 2", False, det, frame, "best.pt")
    assert s3 == "confirmed"

    a_hdr = _auth(st["a"]["access_token"])
    events = client.get("/api/events", headers=a_hdr).json()
    assert len(events) >= 1
    assert events[0]["status"] == "confirmed"
    assert events[0]["confidence"] == pytest.approx(0.88, abs=0.01)
    assert events[0]["snapshot_filename"] is not None

    # User A acknowledges event
    ack = client.post(
        f"/api/events/{events[0]['id']}/acknowledge",
        headers=a_hdr,
        json={"notes": "Inspected and handled"},
    )
    assert ack.status_code == 200
    assert ack.json()["acknowledged"] is True

    # Re-login User B (previous session was intentionally revoked by reuse-detection test)
    b_relogin = client.post(
        "/api/auth/login",
        json={"email": "customer_b@example.com", "password": "UserPassword123!"},
    )
    assert b_relogin.status_code == 200
    # User B CANNOT see User A's events
    assert client.get("/api/events", headers=_auth(b_relogin.json()["access_token"])).json() == []

    # Notification records exist; FCM honestly reports unconfigured when no creds supplied
    notes = client.get("/api/notifications", headers=a_hdr).json()
    assert any(n["channel"] == "browser" and n["status"] == "delivered" for n in notes)
    assert any(n["channel"] == "push_fcm" and n["status"] == "skipped_unconfigured" for n in notes)


def test_14_15_disable_user_blocks_access_preserves_data(client):
    st = client.app.state._t
    admin_hdr = _auth(st["admin"]["access_token"])
    a_hdr = _auth(st["a"]["access_token"])

    # TEST 14: Disable User A via admin API
    r_dis = client.put(
        f"/api/admin/users/{st['a_id']}/status",
        headers=admin_hdr,
        json={"status": "disabled", "reason": "Policy test"},
    )
    assert r_dis.status_code == 200
    assert r_dis.json()["status"] == "disabled"

    # TEST 15: Disabled user cannot access protected APIs or log in
    assert client.get("/api/cameras", headers=a_hdr).status_code == 403
    r_login = client.post(
        "/api/auth/login",
        json={"email": "customer_a@example.com", "password": "UserPassword123!"},
    )
    assert r_login.status_code == 403

    # Re-enable user and confirm data was NOT deleted
    client.put(f"/api/admin/users/{st['a_id']}/status", headers=admin_hdr, json={"status": "active"})
    r_login2 = client.post(
        "/api/auth/login",
        json={"email": "customer_a@example.com", "password": "UserPassword123!"},
    )
    assert r_login2.status_code == 200
    assert len(client.get("/api/cameras", headers=_auth(r_login2.json()["access_token"])).json()) == 2


def test_20_persistence_audit_logs_and_backup(client):
    # Verify audit logs and events persisted in SQLite
    db = SessionLocal()
    try:
        ev_count = db.query(DetectionEvent).count()
        audit_count = db.query(AdminActivityLog).count()
        assert ev_count >= 1
        assert audit_count >= 4
    finally:
        db.close()

    # Backup SQLite database safely
    b = create_database_backup()
    assert b["status"] == "created"
    assert Path(b["path"]).exists()


def test_ntfy_topic_validation_send_error_and_retry(client):
    from unittest.mock import MagicMock, patch

    # Re-login User A (previous session was revoked during disable/enable test)
    r_a = client.post(
        "/api/auth/login",
        json={"email": "customer_a@example.com", "password": "UserPassword123!"},
    )
    assert r_a.status_code == 200
    a_hdr = _auth(r_a.json()["access_token"])

    # Invalid URL / topic rejected
    assert client.put(
        "/api/notifications/preferences",
        headers=a_hdr,
        json={"ntfy_server_url": "ftp://bad.host"},
    ).status_code == 400
    assert client.put(
        "/api/notifications/preferences",
        headers=a_hdr,
        json={"ntfy_topic": "bad topic/with spaces!"},
    ).status_code == 400

    # Generate unpredictable topic & save preferences
    gen = client.post("/api/notifications/ntfy/generate-topic", headers=a_hdr)
    assert gen.status_code == 200
    topic = gen.json()["topic"]
    assert topic.startswith("fireguard-") and len(topic) >= 20

    saved = client.put(
        "/api/notifications/preferences",
        headers=a_hdr,
        json={"ntfy_enabled": True, "ntfy_server_url": "https://ntfy.sh/", "ntfy_topic": topic},
    )
    assert saved.status_code == 200
    assert saved.json()["ntfy_server_url"] == "https://ntfy.sh"
    assert saved.json()["ntfy_topic"] == topic

    svc = client.get("/api/notifications/service-status", headers=a_hdr).json()
    assert svc["ntfy_push"]["status"] == "active"

    # Mock ntfy POST: first fails (HTTP 502), then retry succeeds (HTTP 200)
    mock_fail = MagicMock(ok=False, status_code=502, text="Bad Gateway")
    mock_ok = MagicMock(ok=True, status_code=200, text='{"id":"abc"}')

    with patch("app.services.notifications.requests.post", side_effect=[mock_fail, mock_ok]) as mock_post:
        r_test = client.post("/api/notifications/test?channel=ntfy", headers=a_hdr)
        assert r_test.status_code == 200
        note = r_test.json()
        assert note["channel"] == "ntfy"
        assert note["status"] == "failed"
        assert "502" in (note["last_error"] or "")

        r_retry = client.post(f"/api/notifications/{note['id']}/retry", headers=a_hdr)
        assert r_retry.status_code == 200
        retried = r_retry.json()
        assert retried["status"] == "sent"
        assert retried["attempts"] == 2
        assert retried["last_error"] is None

        sent_url = mock_post.call_args.args[0]
        sent_json = mock_post.call_args.kwargs["json"]
        assert sent_url == "https://ntfy.sh/"
        assert sent_json["topic"] == topic
        assert sent_json["priority"] == 5
        assert "fire" in sent_json["tags"] or "bell" in sent_json["tags"]
