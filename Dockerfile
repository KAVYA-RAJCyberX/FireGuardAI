# FireGuard AI Backend — Hugging Face Spaces Docker Image (Free Tier: 2 vCPU / 16 GB RAM, port 7860)
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user required by Hugging Face Spaces (UID 1000)
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONPATH=/app/backend \
    PYTHONUNBUFFERED=1 \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    APP_ENV=production \
    MODEL_PATH=/app/models/fire/best.pt \
    MODEL_DEVICE=cpu \
    ENABLE_ONVIF_DISCOVERY=false \
    ENABLE_LOCAL_WEBCAM_DISCOVERY=false \
    SNAPSHOT_DIR=/app/data/snapshots \
    BACKUP_DIR=/app/data/backups \
    PORT=7860

WORKDIR /app

COPY --chown=user backend/requirements.hf.txt /app/backend/requirements.hf.txt
USER user
RUN pip install --no-cache-dir --user --upgrade pip && \
    pip install --no-cache-dir --user -r /app/backend/requirements.hf.txt

COPY --chown=user backend /app/backend
COPY --chown=user models /app/models
RUN mkdir -p /app/data/snapshots /app/data/backups /tmp/ultralytics

WORKDIR /app/backend
EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
  CMD curl -f http://localhost:${PORT:-7860}/api/health || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
