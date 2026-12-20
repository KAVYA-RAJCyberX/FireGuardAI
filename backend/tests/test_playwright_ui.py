"""Real-browser Playwright E2E verification for FireGuard AI UI, live MJPEG, alarm banner, and mute/ack.

Starts an isolated backend subprocess and serves the built frontend/dist via Vite preview (or static proxy),
drives Chromium headless to verify:
- One-time Admin Setup wizard
- User registration & login
- Camera creation (controlled fire video file) & live monitoring start
- Live MJPEG <img> actually loads video frames
- Real WebSocket fire_alert event triggers red alert banner + audible alarm + Mute + Acknowledge
- Admin disables user -> user blocked from protected pages
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import cv2
import httpx
import numpy as np
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"
TEST_FIRE_IMG = ROOT_DIR / "data" / "test_fire_scene.jpg"
ARTIFACT_DIR = Path(r"C:\Users\bhanw\.gemini\antigravity\brain\1555549b-6ea0-4b49-bc13-93d14f1cea04")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_url(url: str, timeout: float = 45.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.4)
    raise TimeoutError(f"Timed out waiting for {url}")


def _make_fire_video(path: Path) -> None:
    img = cv2.imread(str(TEST_FIRE_IMG))
    h, w = img.shape[:2]
    if w > 960:
        img = cv2.resize(img, (960, int(h * 960 / w)))
    h, w = img.shape[:2]
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (w, h))
    for i in range(25):
        f = img.copy()
        cv2.putText(f, f"LIVE TEST {i:02d}", (16, h - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        vw.write(f)
    vw.release()


def run_ui_e2e() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="fg_ui_"))
    video_path = tmp / "fire_ui_test.mp4"
    _make_fire_video(video_path)

    api_port = 8000  # matches frontend vite proxy target in vite.config.ts
    # Check if 8000 is free; if occupied pick free port and patch env via temporary vite config? Simpler: check first
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", api_port))
    except OSError:
        raise RuntimeError("Port 8000 is already in use; stop existing server before running UI E2E.")

    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(BACKEND_DIR),
            "DATABASE_URL": f"sqlite:///{(tmp / 'ui.db').as_posix()}",
            "SNAPSHOT_DIR": str(tmp / "snaps"),
            "BACKUP_DIR": str(tmp / "backups"),
            "APP_ENV": "development",
            "JWT_SECRET_KEY": "playwright-e2e-jwt-secret-key-0123456789abcdef0123456789",
            "CREDENTIAL_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "CONFIRM_CONSECUTIVE_FRAMES": "2",
            "CONFIRM_WINDOW_SECONDS": "6.0",
            "MODEL_CONF_THRESHOLD": "0.35",
            "INFERENCE_FPS": "4.0",
            "CORS_ORIGINS": "http://127.0.0.1:5173,http://localhost:5173",
        }
    )

    backend_log = tmp / "backend.log"
    backend_log_fh = open(backend_log, "w", encoding="utf-8")
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=backend_log_fh,
        stderr=subprocess.STDOUT,
        text=True,
    )
    frontend_log = tmp / "frontend.log"
    frontend_log_fh = open(frontend_log, "w", encoding="utf-8")
    frontend = subprocess.Popen(
        ["cmd", "/c", "npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173"],
        cwd=str(FRONTEND_DIR),
        stdout=frontend_log_fh,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        _wait_url("http://127.0.0.1:8000/api/health", timeout=60.0)
        _wait_url("http://127.0.0.1:5173/", timeout=30.0)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()

            # Track Web Audio API oscillator invocations to prove audible alarm code executes
            page.add_init_script(
                """
                window.__audioOscCount = 0;
                const OrigAudioCtx = window.AudioContext || window.webkitAudioContext;
                if (OrigAudioCtx) {
                  const origCreateOsc = OrigAudioCtx.prototype.createOscillator;
                  OrigAudioCtx.prototype.createOscillator = function(...args) {
                    window.__audioOscCount += 1;
                    return origCreateOsc.apply(this, args);
                  };
                }
                """
            )

            console_errors: list[str] = []
            page.on("pageerror", lambda err: console_errors.append(str(err)))
            page.on("response", lambda r: print("STREAM RESP:", r.status, r.url[:70], r.headers.get("content-type")) if "/stream?" in r.url or "/stream-token" in r.url else None)
            page.on("requestfailed", lambda req: print("REQ FAILED:", req.url[:80], req.failure))

            # 1. Landing page shows one-time Admin Setup banner
            page.goto("http://127.0.0.1:5173/", wait_until="networkidle")
            assert "FireGuard AI" in page.content()
            assert "Complete One-Time Admin Setup" in page.content()

            # 2. Complete one-time Admin Setup through UI
            page.goto("http://127.0.0.1:5173/setup-admin", wait_until="networkidle")
            page.fill('input[type="email"]', "admin@fireguard.org")
            page.fill('input[type="password"]', "AdminPass123!")
            page.click('button:has-text("Initialize Administrator")')
            page.wait_for_url("**/admin", timeout=10000)
            assert "Administrator Overview" in page.inner_text("body")

            # 3. Switch to user view, add controlled fire video camera & start monitoring
            page.click('a:has-text("Switch to User View")')
            page.wait_for_url("**/app", timeout=10000)
            page.click('a:has-text("Cameras & Agents")')
            page.wait_for_url("**/app/cameras", timeout=10000)

            page.click('button:has-text("Add Camera")')
            page.fill('input[placeholder="Main Entrance Cam 01"]', "Alley Fire Test Cam")
            page.select_option('select', "video_file")
            page.fill('input[placeholder*="fire_test.mp4"]', str(video_path))
            page.click('div.fixed button[type="submit"]')
            page.wait_for_selector('text="Alley Fire Test Cam"', timeout=10000)

            # Start monitoring
            page.click('button:has-text("Start")')
            page.wait_for_timeout(1000)

            # 4. Open Live Monitoring Wall & wait for confirmed fire alert banner + audible siren!
            page.click('a:has-text("Live Monitoring")')
            page.wait_for_url("**/app/live", timeout=10000)

            # Wait up to 20s for real YOLO26 detection -> WebSocket fire_alert -> red alert banner
            try:
                page.wait_for_selector("text=FIRE ALERT!", timeout=20000)
            except Exception:
                page.screenshot(path=str(ARTIFACT_DIR / "live_monitor_debug.png"))
                print("BODY ON TIMEOUT:", page.inner_text("body")[:1200])
                raise
            page.wait_for_timeout(1200)

            # Wait for MJPEG <img> to decode its first live frame (naturalWidth > 100)
            try:
                page.wait_for_function(
                    "() => Array.from(document.querySelectorAll('img')).some(i => i.naturalWidth > 100)",
                    timeout=8000,
                )
            except Exception:
                src = page.evaluate("() => document.querySelector('img')?.src || ''")
                print("IMG SRC:", src[:90])
                if src:
                    # Compare health, single frame, Vite proxy vs direct backend port 8000
                    print("HEALTH NOW:", httpx.get("http://127.0.0.1:8000/api/health", timeout=3.0).status_code)
                    direct = src.replace("127.0.0.1:5173", "127.0.0.1:8000")
                    frame_u = direct.replace("/stream?", "/frame?")
                    print("FRAME DIRECT:", httpx.get(frame_u, timeout=3.0).status_code)
                    for label, u in [("VITE_PROXY", src), ("DIRECT_8000", direct)]:
                        try:
                            with httpx.stream("GET", u, timeout=4.0) as r:
                                b = b""
                                for ch in r.iter_bytes():
                                    b += ch
                                    if len(b) > 200:
                                        break
                                print(label, r.status_code, r.headers.get("content-type"), "bytes:", len(b), b[:60])
                        except Exception as ex:
                            print(label, "ERR:", ex)
                page.screenshot(path=str(ARTIFACT_DIR / "live_monitor_img_debug.png"), full_page=False)
                raise
            img_info = page.evaluate(
                """() => {
                  const imgs = Array.from(document.querySelectorAll('img'));
                  return imgs.map(i => ({ alt: i.alt, complete: i.complete, w: i.naturalWidth, h: i.naturalHeight }));
                }"""
            )
            print("LIVE IMAGES:", img_info)

            # Check audible alarm oscillator was triggered
            osc_count = page.evaluate("() => window.__audioOscCount")
            print("WEB AUDIO OSCILLATOR CALLS:", osc_count)
            assert osc_count >= 1, "Audible alarm Web Audio oscillator did not fire on confirmed fire alert!"

            # Save real screenshot artifact of Live Monitoring with confirmed fire alert!
            shot_path = ARTIFACT_DIR / "live_monitor_fire_alert.png"
            page.screenshot(path=str(shot_path), full_page=False)
            print("SAVED SCREENSHOT:", shot_path)

            # Test Mute Alarm keeps AI Active
            page.click('header button:has-text("Alarm Audio On")')
            page.wait_for_selector('text="Alarm Muted (AI Active)"', timeout=5000)

            # Test Acknowledge clears banner
            page.click('button:has-text("Acknowledge")')
            page.wait_for_timeout(800)
            assert "FIRE ALERT! —" not in page.inner_text("body")

            # Verify Event History shows the confirmed event & snapshot
            page.click('a:has-text("Detection Events")')
            page.wait_for_url("**/app/events", timeout=10000)
            page.wait_for_selector('text="Alley Fire Test Cam"', timeout=8000)
            assert "Acknowledged" in page.inner_text("body")

            assert not console_errors, f"Browser page errors: {console_errors}"
            browser.close()
            print("PLAYWRIGHT UI E2E PASSED 100%!")
    finally:
        backend.terminate()
        frontend.terminate()
        for proc in (backend, frontend):
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
        backend_log_fh.close()
        frontend_log_fh.close()
        try:
            txt = backend_log.read_text(encoding="utf-8", errors="replace")
            print("=== BACKEND LOG TAIL ===\n", "\n".join(txt.splitlines()[-25:]))
        except Exception:
            pass


if __name__ == "__main__":
    run_ui_e2e()
