# FireGuard AI — Commercial CCTV Fire Detection Platform

A complete, functional, secure, lightweight commercial fire detection platform connecting CCTV/RTSP/ONVIF IP cameras, compatible Wi-Fi RTSP cameras, USB webcams, and laptop cameras to your trained **YOLO26** fire & smoke detection model (`models/fire/best.pt`).

---

## Architecture Overview

- **Frontend (`frontend/`)**: React + Vite + TypeScript + Tailwind CSS + Lucide icons. Dark navy/charcoal sidebar with clean white content surfaces, red confirmed-fire alert banners, Web Audio API audible siren, and responsive public, user, and administrator portals.
- **Backend (`backend/`)**: FastAPI REST API + authenticated WebSockets (`/ws/alerts`) + SQLAlchemy ORM (SQLite default, PostgreSQL ready) + Alembic migrations.
- **AI Engine (`backend/app/services/yolo_engine.py`)**: Real Ultralytics YOLO26 loader pointing to `models/fire/best.pt` (copied from your supplied `firesmokeyolo26s (1).pt`, original preserved intact). Automatically selects CUDA GPU when available with CPU fallback and reports VRAM usage. **Never silently substitutes an unrelated pretrained model** if weights are missing.
- **Camera Engine (`backend/app/services/camera_manager.py`)**: OpenCV USB/laptop webcam discovery, ONVIF WS-Discovery on the authorized local LAN, isolated per-camera worker threads with exponential backoff reconnect, and short-lived single-camera token MJPEG streaming.
- **Local Camera Agent (`agent/agent.py`)**: Standalone lightweight Python agent for remote customer sites that discovers local USB/ONVIF devices, captures streams, runs optional local YOLO26 edge inference, and communicates outbound over authenticated `X-Agent-Key` HTTP/HTTPS.
- **Security**: Argon2id password hashing, JWT access tokens, refresh-token rotation with reuse detection & session family revocation, Fernet-encrypted camera credentials at rest (never returned in API responses or logs), automatic secret redaction in logs, sliding-window rate limiting, login lockout, RBAC, backend-enforced camera quotas, and strict tenant isolation.

> **Compatibility & Safety Notice**
> - Supports standard **RTSP**, **ONVIF WS-Discovery**, **HTTP MJPEG**, and local **USB/UVC webcams**. Universal compatibility with proprietary Bluetooth or closed cloud-only Wi-Fi cameras is **not** claimed; use manual RTSP/ONVIF connection where supported.
> - Model confidence scores represent neural-network prediction likelihood, **not** guaranteed detection accuracy.
> - Muting an alarm silences audible notifications **without** disabling fire detection.
> - A delivered notification does **not** prove that a human operator has responded.

---

## Verified Local Environment & Model Inspection

- **OS**: Windows 11 (10.0.26300)
- **CPU / RAM**: Intel Core i7-12650H (10C/16T), 15.7 GB RAM
- **GPU**: NVIDIA GeForce RTX 3050 Laptop GPU (4 GB VRAM, CUDA 13.2 via PyTorch `2.16.0+cu132`)
- **Model Checkpoint**: `firesmokeyolo26s (1).pt` (20.3 MB) copied to `models/fire/best.pt`
  - Task: `detect`
  - Classes: `{0: 'fire', 1: 'other', 2: 'smoke'}`
  - Reference `train_args`: `model=yolo26s.pt`, `imgsz=640`, `epochs=100`
  - **Note**: The training command is NOT executed at runtime. FireGuard AI runs live inference only.

---

## Quick Start (Windows)

```powershell
.\scripts\setup_windows.ps1
.\scripts\start_dev.ps1
```

Open:
- Web UI: `http://localhost:5173`
- Backend API Docs: `http://127.0.0.1:8000/docs`

On first launch, no administrator password is hardcoded. Either:
1. Open `http://localhost:5173/setup-admin` to complete the **one-time Administrator Setup**, or
2. Set `ADMIN_BOOTSTRAP_EMAIL` and `ADMIN_BOOTSTRAP_PASSWORD` in `.env` before starting the backend.

## Quick Start (Linux)

```bash
chmod +x scripts/setup_linux.sh
./scripts/setup_linux.sh
cd backend && ../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
# In a second terminal:
cd frontend && npm run dev
```

## Docker Deployment (PostgreSQL Production Stack)

```bash
cp .env.example .env
# Edit .env and set strong JWT_SECRET_KEY, CREDENTIAL_ENCRYPTION_KEY, POSTGRES_PASSWORD, and CORS_ORIGINS
cd docker
docker compose up --build -d
```

- Web UI: `http://localhost:8080`
- Backend API: `http://localhost:8000`

## Local Camera Agent Setup (Remote Customer Sites)

1. Log in to the FireGuard AI web dashboard → **Cameras & Agents** → **Register Agent**.
2. Copy the one-time API key (`fga_...`).
3. On the customer PC connected to the local CCTV/USB network:
   ```bash
   cd agent
   pip install -r requirements.txt
   cp config.example.json config.json
   # Paste server_url and agent_api_key into config.json
   python agent.py --config config.json
   ```
4. Discovered devices automatically appear when clicking **Scan Cameras** in the dashboard.

## Free Cloud Deployment (Neon + Hugging Face Spaces + Vercel)

No credit card required:
- **Database**: [Neon.tech](https://neon.tech) Free PostgreSQL (persistent users, cameras, events & audit logs)
- **Backend**: [Hugging Face Spaces](https://huggingface.co/new-space) Docker SDK, CPU Basic (**2 vCPU, 16 GB RAM, \$0/mo**) using root [Dockerfile](Dockerfile)
- **Frontend**: [Vercel](https://vercel.com) Free Tier deploying `frontend/` with [vercel.json](frontend/vercel.json)

### 1. Create Neon PostgreSQL Database
1. Sign up on Neon → create project `fireguard-ai` → copy the **Connection string** (`postgresql://...sslmode=require`).
   - FireGuard AI automatically normalizes `postgres://` / `postgresql://` to `postgresql+psycopg://`.

### 2. Deploy Backend on Hugging Face Spaces
1. Create a new **Space** → SDK: **Docker** → Hardware: **CPU basic (2 vCPU · 16 GB · Free)** → Visibility: **Public** (or Private).
2. Connect/push this repository (with root `Dockerfile` listening on port `7860`).
3. In **Space Settings → Variables and secrets**, add these **Secrets**:
   - `APP_ENV` = `production`
   - `DATABASE_URL` = *(your Neon `postgresql://...` connection string)*
   - `JWT_SECRET_KEY` = *(random 48+ char URL-safe string)*
   - `CREDENTIAL_ENCRYPTION_KEY` = *(Fernet key)*
   - `CORS_ORIGINS` = `https://YOUR-VERCEL-APP.vercel.app` *(update right after Step 3)*
   - `ADMIN_BOOTSTRAP_EMAIL` = *(optional first admin email)*
   - `ADMIN_BOOTSTRAP_PASSWORD` = *(optional strong admin password)*
4. Verify `https://YOUR-USERNAME-YOUR-SPACE.hf.space/api/health` returns `"model_status":"ready"`.

### 3. Deploy Frontend on Vercel
1. Import `https://github.com/KAVYA-RAJCyberX/FireGuardAI` in Vercel.
2. Set **Root Directory** = `frontend`.
3. Add **Environment Variable**:
   - `VITE_API_ORIGIN` = `https://YOUR-USERNAME-YOUR-SPACE.hf.space` *(no trailing slash)*
4. Click **Deploy**, then copy the live `https://...vercel.app` URL back into Hugging Face's `CORS_ORIGINS` secret (and `FRONTEND_URL`).

> **Note**: Cloud backends cannot directly access local webcams (`device://0`) or private LAN RTSP cameras (`192.168.x.x`). Run `agent/agent.py` locally next to your cameras pointing `server_url` to your HF Space URL.

## Database Migrations

```powershell
cd backend
$env:PYTHONPATH = (Get-Location).Path
..\.venv\Scripts\alembic.exe upgrade head
```

## Backup & Recovery

Create a safe consistent SQLite backup from the **Admin → System Health → Backup Database** button, or via CLI:

```powershell
.\.venv\Scripts\python.exe scripts\backup_db.py backup
.\.venv\Scripts\python.exe scripts\backup_db.py restore fireguard_backup_YYYYMMDD_HHMMSS.db
```

For PostgreSQL production deployments:
```bash
pg_dump -U fireguard fireguard > fireguard_backup.sql
psql -U fireguard fireguard < fireguard_backup.sql
```

## Production Security Checklist

1. Set `APP_ENV=production` in `.env` (startup fails if `JWT_SECRET_KEY` or `CREDENTIAL_ENCRYPTION_KEY` is missing).
2. Terminate TLS/HTTPS in front of Nginx/Caddy (required for production WebSockets `wss://` and browser Notification API).
3. Configure `FCM_ENABLED=true`, `FCM_PROJECT_ID`, and `FCM_SERVICE_ACCOUNT_PATH` for Android/iOS push notifications.
4. Configure `SMTP_ENABLED=true` and SMTP credentials for email alerts and password reset emails.
5. Schedule daily backups (`scripts/backup_db.py` or `pg_dump`) to off-host storage.

---

## Automated Tests & Acceptance Status (TEST 1–20)

Run all automated suites:
```powershell
$env:PYTHONPATH = "backend"
.\.venv\Scripts\python.exe -m pytest backend\tests\test_fireguard.py -v
.\.venv\Scripts\python.exe -m pytest backend\tests\test_e2e_live.py -v
.\.venv\Scripts\python.exe backend\tests\test_playwright_ui.py
```

| Test | Description | Status |
|---|---|---|
| TEST 1 | Register normal user and log in | Verified (`test_fireguard.py`) |
| TEST 2 | Admin logs in (one-time setup) and sees registered user | Verified (`test_fireguard.py` + Playwright UI) |
| TEST 3 | Admin sets 2-camera limit | Verified (`test_fireguard.py`) |
| TEST 4 | User successfully adds 2 cameras | Verified (`test_fireguard.py`) |
| TEST 5 | User prevented from adding 3rd camera (HTTP 403) | Verified (`test_fireguard.py`) |
| TEST 6 | Connect a USB webcam | Verified on live local webcam `cam[0]` (640×480) (`test_e2e_live.py`) |
| TEST 7 | Connect an authorized RTSP CCTV camera | Credential encoding, 2s TCP pre-check, auth-error classification & live HTTP MJPEG verified (`test_e2e_live.py`); awaiting real LAN RTSP CCTV credentials |
| TEST 8 | Display live video (MJPEG + short-lived stream token) | Verified end-to-end (`multipart/x-mixed-replace`, 960×540 decoded in Chromium via Playwright) |
| TEST 9 | Actual trained YOLO26 model loads (`models/fire/best.pt`) | Verified on RTX 3050 CUDA (`{0: 'fire', 1: 'other', 2: 'smoke'}`) |
| TEST 10 | Real inference on video frames | Verified (`test_fireguard.py` + `test_e2e_live.py`) |
| TEST 11 | Confirmed fire detection & bounding boxes | Verified on controlled CCTV fire scene (`FIRE 77.6%`, `cuda:0`), looping MP4 & HTTP MJPEG -> confirmed event + snapshot JPG (`test_e2e_live.py` + Playwright) |
| TEST 12 | Audible alarm on confirmed event | Verified in Chromium Playwright (Web Audio API oscillator fired on WS `fire_alert`, Mute kept AI Active, Acknowledge cleared banner) |
| TEST 13 | Mobile push notification delivery (FCM) | Verified FCM HTTP v1 payload, auth header, 503 failure & retry via mocked transport (`test_e2e_live.py`); live Android/iOS delivery awaits Firebase credentials |
| TEST 14 | Disable user through admin dashboard | Verified (`test_fireguard.py`) |
| TEST 15 | Disabled user cannot access protected services | Verified (`test_fireguard.py`) |
| TEST 16 | One camera disconnect does not stop others | Verified live with 3 concurrent workers (dead RTSP failed in ≤2s while video & MJPEG stayed `connected` + `AI Active`) |
| TEST 17 | Restart backend & verify recovery | Verified live via real uvicorn kill & restart (auth, events, and `monitoring_desired=True` cameras recovered automatically) |
| TEST 18 | Tenant isolation & admin permissions | Verified (`test_fireguard.py`) |
| TEST 19 | Camera credentials never appear in API responses or logs | Verified (`test_fireguard.py`: Fernet encrypted + URL masked + log redactor) |
| TEST 20 | Events & audit logs persist + backup works | Verified (`test_fireguard.py` + `test_e2e_live.py`) |
