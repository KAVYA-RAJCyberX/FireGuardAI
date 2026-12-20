"""Live & E2E verification suite for TEST 6, 7, 8, 11, 13, 16, and 17.

Run with:
    $env:PYTHONPATH = "backend"
    .\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_e2e_live.py -v
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import httpx
import numpy as np
import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

FFMPEG_PATH = shutil.which("ffmpeg") or r"C:\Users\bhanw\Downloads\ffmpeg-9.1-essentials_build\ffmpeg\bin\ffmpeg.exe"
TEST_FIRE_IMG = ROOT_DIR / "data" / "test_fire_scene.jpg"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_health(base_url: str, timeout: float = 45.0) -> dict:
    deadline = time.monotonic() + timeout
    last_err = None
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=3.0)
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            last_err = exc
        time.sleep(0.5)
    raise TimeoutError(f"Backend did not become healthy at {base_url}: {last_err}")


def _make_looping_video(out_path: Path, image_path: Path | None = None, frames: int = 30) -> Path:
    if image_path and image_path.exists():
        img = cv2.imread(str(image_path))
        if img is not None:
            h, w = img.shape[:2]
            if w > 960:
                img = cv2.resize(img, (960, int(h * 960 / w)))
        else:
            img = None
    else:
        img = None

    if img is None:
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.circle(img, (320, 260), 80, (0, 120, 255), -1)
        cv2.circle(img, (320, 260), 40, (0, 230, 255), -1)

    h, w = img.shape[:2]
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(out_path), fourcc, 10.0, (w, h))
    for i in range(frames):
        # Tiny brightness shimmer so frames differ slightly like a real CCTV feed
        f = img.copy()
        cv2.putText(f, f"FRAME {i:03d}", (16, h - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        vw.write(f)
    vw.release()
    return out_path


class _MJPEGHandler(BaseHTTPRequestHandler):
    jpeg_bytes: bytes = b""

    def log_message(self, format, *args):  # silence test logs
        return

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=mjpegframe")
        self.end_headers()
        try:
            for _ in range(40):
                self.wfile.write(
                    b"--mjpegframe\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(self.jpeg_bytes)).encode()
                    + b"\r\n\r\n"
                    + self.jpeg_bytes
                    + b"\r\n"
                )
                self.wfile.flush()
                time.sleep(0.08)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# TEST 6: Real USB / Laptop Webcam Discovery & Live Capture
# ---------------------------------------------------------------------------
def test_06_real_webcam_discovery_and_capture():
    from app.services.camera_manager import discover_local_webcams

    found = discover_local_webcams(max_index=2)
    assert len(found) >= 1, "No physical local webcam detected on this host."
    cam0 = found[0]
    assert cam0["device_index"] == 0
    assert cam0["status"] == "available"

    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if hasattr(cv2, "CAP_DSHOW") else cv2.VideoCapture(0)
    try:
        assert cap.isOpened()
        ok, frame = cap.read()
        assert ok and frame is not None and frame.shape[0] > 0 and frame.shape[1] > 0
    finally:
        cap.release()


# ---------------------------------------------------------------------------
# TEST 7: RTSP URL credential handling & auth-failure classification
# ---------------------------------------------------------------------------
def test_07_rtsp_credential_building_and_auth_error_detection():
    from app.services.camera_manager import _looks_like_auth_error, build_authenticated_source

    src = build_authenticated_source(
        camera_type="rtsp",
        url="rtsp://192.168.1.50:554/stream1",
        device_index=None,
        username="cctv admin",
        password="p@ss:word/123",
    )
    assert src == "rtsp://cctv%20admin:p%40ss%3Aword%2F123@192.168.1.50:554/stream1"
    assert _looks_like_auth_error("RTSP 401 Unauthorized") is True
    assert _looks_like_auth_error("403 Forbidden") is True
    assert _looks_like_auth_error("Connection timed out") is False


# ---------------------------------------------------------------------------
# TEST 13: FCM HTTP v1 payload construction, send, error & retry (mocked transport)
# ---------------------------------------------------------------------------
def test_13_fcm_http_v1_send_error_and_retry(tmp_path: Path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.database import Base
    from app.db.models import Notification, Role, User
    from app.services.notifications import NotificationService

    sa_file = tmp_path / "dummy_sa.json"
    sa_file.write_text("{}", encoding="utf-8")

    eng = create_engine(f"sqlite:///{(tmp_path / 'fcm.db').as_posix()}")
    Base.metadata.create_all(eng)
    DB = sessionmaker(bind=eng)
    db = DB()
    role = Role(name="user", description="u")
    db.add(role)
    db.flush()
    user = User(role_id=role.id, email="ops@example.com", full_name="Ops", password_hash="x", status="active")
    db.add(user)
    db.flush()
    note = Notification(
        owner_id=user.id,
        channel="push_fcm",
        recipient="android:OpsPhone",
        title="FIRE ALERT!",
        body="Confirmed fire",
        status="queued",
    )
    db.add(note)
    db.commit()

    svc = NotificationService()

    fake_settings = MagicMock(
        fcm_enabled=True,
        fcm_project_id="fireguard-demo-proj",
        fcm_service_account_path=str(sa_file),
        notification_max_retries=3,
    )
    fake_creds = MagicMock(token="ya29.fake-access-token")
    mock_ok = MagicMock(ok=True, status_code=200, text="{}")
    mock_fail = MagicMock(ok=False, status_code=503, text="Service Unavailable")

    with (
        patch("app.services.notifications.get_settings", return_value=fake_settings),
        patch("google.oauth2.service_account.Credentials.from_service_account_file", return_value=fake_creds),
        patch("app.services.notifications.requests.post", side_effect=[mock_fail, mock_ok]) as mock_post,
    ):
        svc._send_fcm(note, "device-fcm-token-123456", event_id=42, camera_id=7)
        assert note.status == "failed"
        assert "503" in (note.last_error or "")
        assert note.attempts == 1

        # Second attempt (retry) succeeds
        svc._send_fcm(note, "device-fcm-token-123456", event_id=42, camera_id=7)
        assert note.status == "sent"
        assert note.sent_at is not None
        assert note.last_error is None
        assert note.attempts == 2

        # Verify exact FCM HTTP v1 URL, Authorization header, and high-priority payload
        sent_url = mock_post.call_args.args[0]
        sent_json = mock_post.call_args.kwargs["json"]
        sent_headers = mock_post.call_args.kwargs["headers"]
        assert sent_url == "https://fcm.googleapis.com/v1/projects/fireguard-demo-proj/messages:send"
        assert sent_headers["Authorization"] == "Bearer ya29.fake-access-token"
        assert sent_json["message"]["token"] == "device-fcm-token-123456"
        assert sent_json["message"]["android"]["priority"] == "HIGH"
        assert sent_json["message"]["data"]["event_id"] == "42"
    db.close()


# ---------------------------------------------------------------------------
# TEST 8, 11, 16, 17: Real Uvicorn subprocess — MJPEG, Fire Video Detection,
# Camera Disconnect Isolation, and Full Backend Restart Recovery
# ---------------------------------------------------------------------------
def test_08_11_16_17_live_subprocess_mjpeg_detection_isolation_and_restart(tmp_path: Path):
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    db_path = tmp_path / "live.db"
    snap_dir = tmp_path / "snaps"
    backup_dir = tmp_path / "backups"
    video_path = _make_looping_video(tmp_path / "fire_test.mp4", TEST_FIRE_IMG if TEST_FIRE_IMG.exists() else None, frames=25)

    # Start a tiny local HTTP MJPEG test stream server too
    img = cv2.imread(str(TEST_FIRE_IMG)) if TEST_FIRE_IMG.exists() else np.full((320, 480, 3), 50, dtype=np.uint8)
    ok_j, jbuf = cv2.imencode(".jpg", img)
    assert ok_j
    _MJPEGHandler.jpeg_bytes = jbuf.tobytes()
    mjpeg_port = _free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", mjpeg_port), _MJPEGHandler)
    t_http = threading.Thread(target=httpd.serve_forever, daemon=True)
    t_http.start()

    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(BACKEND_DIR),
            "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
            "SNAPSHOT_DIR": str(snap_dir),
            "BACKUP_DIR": str(backup_dir),
            "APP_ENV": "development",
            "JWT_SECRET_KEY": "live-test-jwt-secret-key-please-keep-long-enough-1234567890",
            "CREDENTIAL_ENCRYPTION_KEY": __import__("cryptography.fernet").fernet.Fernet.generate_key().decode(),
            "CAMERA_RECONNECT_MAX_RETRIES": "2",
            "CAMERA_RECONNECT_BASE_DELAY": "0.5",
            "CONFIRM_CONSECUTIVE_FRAMES": "2",
            "CONFIRM_WINDOW_SECONDS": "6.0",
            "MODEL_CONF_THRESHOLD": "0.25",
            "INFERENCE_FPS": "4.0",
            "AUTH_RATE_LIMIT_PER_MINUTE": "200",
        }
    )

    def start_server() -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    proc = start_server()
    try:
        health = _wait_health(base, timeout=60.0)
        assert health["model_status"] == "ready", health
        assert health["database"] == "connected"

        # Create admin & customer user
        r_admin = httpx.post(
            f"{base}/api/auth/setup-admin",
            json={"email": "admin@fireguard.org", "full_name": "Admin", "password": "AdminPassword123!"},
            timeout=10.0,
        )
        assert r_admin.status_code == 201, r_admin.text
        admin_tok = r_admin.json()["access_token"]

        r_user = httpx.post(
            f"{base}/api/auth/register",
            json={"email": "live@example.com", "full_name": "Live Tester", "company_name": "Site 1", "password": "UserPassword123!"},
            timeout=10.0,
        )
        assert r_user.status_code == 201
        user_id = r_user.json()["user"]["id"]
        user_tok = r_user.json()["access_token"]
        u_hdr = {"Authorization": f"Bearer {user_tok}"}
        a_hdr = {"Authorization": f"Bearer {admin_tok}"}

        # Increase camera limit to 4 for isolation test
        assert httpx.put(f"{base}/api/admin/users/{user_id}/limits", headers=a_hdr, json={"max_cameras": 4}).status_code == 200

        # Add Camera 1: Controlled fire video file (loops continuously)
        c_good = httpx.post(
            f"{base}/api/cameras",
            headers=u_hdr,
            json={"name": "Fire Test Video", "location": "Lab", "camera_type": "video_file", "connection_url": str(video_path), "target_fps": 4.0},
            timeout=10.0,
        ).json()
        # Add Camera 2: Broken/unreachable RTSP URL (will fail and retry)
        c_bad = httpx.post(
            f"{base}/api/cameras",
            headers=u_hdr,
            json={"name": "Dead RTSP Cam", "location": "Garage", "camera_type": "rtsp", "connection_url": "rtsp://127.0.0.1:1/nonexistent"},
            timeout=10.0,
        ).json()
        # Add Camera 3: Real local HTTP MJPEG stream
        c_mjpeg = httpx.post(
            f"{base}/api/cameras",
            headers=u_hdr,
            json={"name": "Local MJPEG Stream", "location": "Corridor", "camera_type": "http_mjpeg", "connection_url": f"http://127.0.0.1:{mjpeg_port}/video"},
            timeout=10.0,
        ).json()

        # Start all 3 concurrently
        assert httpx.post(f"{base}/api/cameras/{c_good['id']}/start", headers=u_hdr, timeout=10.0).status_code == 200
        assert httpx.post(f"{base}/api/cameras/{c_bad['id']}/start", headers=u_hdr, timeout=10.0).status_code == 200
        assert httpx.post(f"{base}/api/cameras/{c_mjpeg['id']}/start", headers=u_hdr, timeout=10.0).status_code == 200

        # Wait for streams + YOLO26 inference + dead cam failure (poll up to 18s)
        deadline = time.monotonic() + 18.0
        cams = {}
        while time.monotonic() < deadline:
            cams = {c["id"]: c for c in httpx.get(f"{base}/api/cameras", headers=u_hdr, timeout=10.0).json()}
            evs = httpx.get(f"{base}/api/events", headers=u_hdr, timeout=10.0).json()
            if (
                cams[c_good["id"]]["connection_status"] == "connected"
                and cams[c_good["id"]]["ai_active"] is True
                and cams[c_mjpeg["id"]]["connection_status"] == "connected"
                and cams[c_bad["id"]]["connection_status"] in ("stream_unavailable", "reconnecting", "disconnected")
                and len(evs) >= 1
            ):
                break
            time.sleep(0.8)

        # TEST 16: Dead camera fails without stopping healthy cameras!
        assert cams[c_good["id"]]["connection_status"] == "connected", cams[c_good["id"]]
        assert cams[c_good["id"]]["ai_active"] is True
        assert cams[c_mjpeg["id"]]["connection_status"] == "connected", cams[c_mjpeg["id"]]
        assert cams[c_bad["id"]]["connection_status"] in ("stream_unavailable", "reconnecting", "disconnected"), cams[c_bad["id"]]

        # TEST 8: Live MJPEG streaming endpoint returns valid multipart JPEG bytes
        st_res = httpx.post(f"{base}/api/cameras/{c_good['id']}/stream-token", headers=u_hdr, timeout=10.0).json()
        with httpx.stream("GET", f"{base}{st_res['stream_url']}", timeout=10.0) as resp:
            assert resp.status_code == 200
            assert "multipart/x-mixed-replace" in resp.headers.get("content-type", "")
            raw = b""
            for chunk in resp.iter_bytes():
                raw += chunk
                if b"\xff\xd9" in raw and len(raw) > 2000:
                    break
            assert b"--frame" in raw
            assert b"\xff\xd8\xff" in raw  # JPEG magic header
            assert b"\xff\xd9" in raw      # JPEG EOI marker

        # TEST 11: Real YOLO26 fire detection on controlled test fire image/video
        events_before = httpx.get(f"{base}/api/events", headers=u_hdr, timeout=10.0).json()
        if TEST_FIRE_IMG.exists():
            # Record whether the model confirmed fire on the generated scene
            assert len(events_before) >= 1, (
                f"Expected YOLO26 to detect fire on {TEST_FIRE_IMG.name}; got cam state={cams[c_good['id']]}"
            )
            assert events_before[0]["status"] in ("confirmed", "cleared")
            assert events_before[0]["label"] == "fire"
            assert events_before[0]["snapshot_filename"] is not None
            snap_file = snap_dir / events_before[0]["snapshot_filename"]
            assert snap_file.exists() and snap_file.stat().st_size > 1000

        # TEST 17: Kill backend and restart against SAME database + encryption key!
        proc.terminate()
        try:
            proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)

        proc = start_server()
        health2 = _wait_health(base, timeout=60.0)
        assert health2["model_status"] == "ready"

        # Existing user can still log in after restart
        r_login2 = httpx.post(
            f"{base}/api/auth/login",
            json={"email": "live@example.com", "password": "UserPassword123!"},
            timeout=10.0,
        )
        assert r_login2.status_code == 200
        u_hdr2 = {"Authorization": f"Bearer {r_login2.json()['access_token']}"}

        # Give startup recovery 5s to automatically resume monitoring_desired=True camera
        time.sleep(5.0)
        cams_after = {c["id"]: c for c in httpx.get(f"{base}/api/cameras", headers=u_hdr2, timeout=10.0).json()}
        assert cams_after[c_good["id"]]["monitoring_desired"] is True
        assert cams_after[c_good["id"]]["connection_status"] == "connected", cams_after[c_good["id"]]
        assert cams_after[c_good["id"]]["ai_active"] is True

        # Events persisted across restart (and recovered workers may record new confirmed events)
        events_after = httpx.get(f"{base}/api/events", headers=u_hdr2, timeout=10.0).json()
        ids_before = {e["id"] for e in events_before}
        ids_after = {e["id"] for e in events_after}
        assert ids_before.issubset(ids_after), f"Lost events across restart: {ids_before - ids_after}"
    finally:
        httpd.shutdown()
        proc.terminate()
        try:
            proc.wait(timeout=8.0)
        except subprocess.TimeoutExpired:
            proc.kill()
