"""FastAPI application entrypoint for FireGuard AI."""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api import admin, agents, analytics, auth, cameras, events, notifications, user, ws
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.database import SessionLocal, get_db
from app.db.init_db import init_db
from app.db.models import ModelConfiguration
from app.services.camera_manager import camera_manager
from app.services.notifications import ws_manager
from app.services.yolo_engine import InferenceConfig, yolo_engine

logger = logging.getLogger(__name__)


class PerformanceMonitor:
    """Tracks rolling HTTP request count, 5xx errors, and latency percentiles."""

    def __init__(self, maxlen: int = 500) -> None:
        self._lock = Lock()
        self._latencies_ms: deque[float] = deque(maxlen=maxlen)
        self.total_requests: int = 0
        self.server_errors: int = 0

    def record(self, latency_ms: float, status_code: int) -> None:
        with self._lock:
            self.total_requests += 1
            if status_code >= 500:
                self.server_errors += 1
            self._latencies_ms.append(round(latency_ms, 2))

    def snapshot(self) -> dict:
        with self._lock:
            vals = sorted(self._latencies_ms)
            total = self.total_requests
            errs = self.server_errors
        if not vals:
            return {"total_requests": total, "server_errors": errs, "avg_ms": 0.0, "p95_ms": 0.0}
        p95_idx = min(len(vals) - 1, int(0.95 * len(vals)))
        return {
            "total_requests": total,
            "server_errors": errs,
            "avg_ms": round(sum(vals) / len(vals), 2),
            "p95_ms": round(vals[p95_idx], 2),
        }


perf_monitor = PerformanceMonitor()


def _sync_model_config_from_db(db: Session) -> None:
    mc = db.scalar(select(ModelConfiguration).where(ModelConfiguration.is_active.is_(True)))
    if mc:
        cfg = InferenceConfig(
            model_path=mc.model_path,
            device=mc.device,
            confidence_threshold=mc.confidence_threshold,
            iou_threshold=mc.iou_threshold,
            imgsz=mc.imgsz,
            target_classes=[c.strip().lower() for c in mc.target_classes.split(",") if c.strip()],
            alert_classes=[c.strip().lower() for c in mc.alert_classes.split(",") if c.strip()],
            inference_fps=mc.inference_fps,
            confirm_consecutive_frames=mc.confirm_consecutive_frames,
            confirm_window_seconds=mc.confirm_window_seconds,
            clear_consecutive_seconds=mc.clear_consecutive_seconds,
        )
        yolo_engine.update_config(cfg, reload_if_changed=False)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(debug=settings.debug)
    ws_manager.set_loop(asyncio.get_running_loop())

    db = SessionLocal()
    try:
        init_db(db)
        _sync_model_config_from_db(db)
    finally:
        db.close()

    # Attempt loading trained YOLO26 model (never substitutes unrelated model)
    loaded = yolo_engine.load_model()
    if loaded:
        logger.info("FireGuard AI ready with YOLO26 model at %s", yolo_engine.status_snapshot()["resolved_path"])
    else:
        logger.warning("FireGuard AI started without loaded model: %s", yolo_engine.status_snapshot()["error"])

    # Recover cameras marked monitoring_desired=True from before restart
    camera_manager.recover_monitoring()
    yield
    camera_manager.stop_all()
    logger.info("FireGuard AI shutdown complete.")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="FireGuard AI — Commercial CCTV Fire Detection Platform",
        version="1.0.0",
        description="Real-time YOLO26 CCTV fire detection platform with tenant isolation, RBAC, ONVIF/RTSP/USB camera management, local agent API, and alerting.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(user.router)
    app.include_router(cameras.router)
    app.include_router(events.router)
    app.include_router(notifications.router)
    app.include_router(agents.router)
    app.include_router(admin.router)
    app.include_router(analytics.router)
    app.include_router(ws.router)

    @app.middleware("http")
    async def observability_and_cache_middleware(request: Request, call_next):
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            dt_ms = (time.perf_counter() - t0) * 1000.0
            perf_monitor.record(dt_ms, 500)
            err_id = uuid.uuid4().hex[:8]
            logger.exception("Unhandled error [%s] on %s %s: %s", err_id, request.method, request.url.path, exc)
            return JSONResponse(
                status_code=500,
                content={"detail": f"Internal server error (reference {err_id})."},
            )
        dt_ms = (time.perf_counter() - t0) * 1000.0
        perf_monitor.record(dt_ms, response.status_code)
        response.headers["X-Process-Time-Ms"] = f"{dt_ms:.2f}"
        path = request.url.path
        if path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        elif path in ("/robots.txt", "/sitemap.xml", "/favicon.svg", "/og-image.svg"):
            response.headers.setdefault("Cache-Control", "public, max-age=3600")
        elif path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/api/health", tags=["Health"])
    def public_health(db: Session = Depends(get_db)):
        db_ok = True
        try:
            db.execute(text("SELECT 1"))
        except Exception:
            db_ok = False
        snap = yolo_engine.status_snapshot()
        return {
            "status": "ok" if db_ok else "degraded",
            "service": settings.app_name,
            "database": "connected" if db_ok else "error",
            "model_status": snap["status"],
            "model_device": snap["device_used"],
            "cuda_available": snap["gpu"]["cuda_available"],
            "performance": perf_monitor.snapshot(),
        }

    # Optional: serve built React SPA directly from FastAPI (ideal for single-port Cloudflare Tunnel)
    if os.getenv("SERVE_FRONTEND_DIST", "").lower() in ("1", "true", "yes"):
        dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith(("api/", "ws/")):
                from fastapi import HTTPException
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(dist_dir.resolve())):
                return FileResponse(str(candidate))
            index_file = dist_dir / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file))
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Frontend build not found. Run npm run build in frontend/.")

    return app


app = create_app()
