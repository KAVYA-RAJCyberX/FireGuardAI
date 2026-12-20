#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "=== FireGuard AI Linux Installer ==="

if [ ! -d ".venv" ]; then
  python3 -m venv --system-site-packages .venv
fi

.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r backend/requirements.txt

if [ ! -f ".env" ]; then
  cp .env.example .env
  JWT_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  FERNET_KEY="$(.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
  sed -i "s|^JWT_SECRET_KEY=$|JWT_SECRET_KEY=${JWT_KEY}|" .env
  sed -i "s|^CREDENTIAL_ENCRYPTION_KEY=$|CREDENTIAL_ENCRYPTION_KEY=${FERNET_KEY}|" .env
  chmod 600 .env
  echo "Generated .env with fresh random JWT & encryption keys."
fi

(cd frontend && npm install && npm run build)

echo "Setup complete!"
echo "Backend: cd backend && ../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000"
echo "Frontend dev: cd frontend && npm run dev"
