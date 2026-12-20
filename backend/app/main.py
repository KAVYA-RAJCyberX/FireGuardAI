"""FastAPI application entrypoint for FireGuard AI."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api import admin, agents, auth, cameras, events, notifications, user, ws
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.database import SessionLocal, get_db
from app.db.init_db import init_db
from app.db.models import ModelConfiguration
from app.services.camera_manager import camera_manager
from app.services.notifications import ws_manager
from app.services.yolo_engine import InferenceConfig, yolo_engine

logger = logging.getLogger(__name__)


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
    app.include_router(ws.router)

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
