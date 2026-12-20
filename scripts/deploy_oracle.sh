#!/usr/bin/env bash
# =====================================================================
# FireGuard AI — One-Command Oracle Cloud Always Free (Ubuntu) Deployer
#
# Usage (with domain + automatic free HTTPS via Caddy):
#   bash scripts/deploy_oracle.sh fireguard.yourdomain.com
#
# Usage (without domain yet — exposes HTTP on port 8080):
#   bash scripts/deploy_oracle.sh
# =====================================================================
set -euo pipefail

DOMAIN="${1:-}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "=== FireGuard AI — Oracle Cloud Deployment ==="

# 1. Install Docker if missing
if ! command -v docker >/dev/null 2>&1; then
  echo "Installing Docker..."
  curl -fsSL https://get.docker.com | sh
  sudo usermod -aG docker "$USER" || true
fi

# 2. Open OS firewall ports (Oracle Ubuntu images block 80/443/8080 by default in iptables!)
echo "Configuring OS firewall rules (80, 443${DOMAIN:+, Caddy HTTPS})..."
if command -v iptables >/dev/null 2>&1; then
  if [ -n "$DOMAIN" ]; then
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT || true
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT || true
  else
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8080 -j ACCEPT || true
  fi
  if command -v netfilter-persistent >/dev/null 2>&1; then
    sudo netfilter-persistent save || true
  fi
fi

# 3. Generate strong secrets in docker/.env once (never overwritten)
ENV_FILE="$ROOT/docker/.env"
if [ ! -f "$ENV_FILE" ]; then
  echo "Generating strong production secrets in docker/.env..."
  PG_PASS="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  JWT_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  FERNET_KEY="$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"

  if [ -n "$DOMAIN" ]; then
    PUBLIC_URL="https://${DOMAIN}"
    BIND="127.0.0.1:8080"
  else
    PUBLIC_IP="$(curl -s https://api.ipify.org || echo 'localhost')"
    PUBLIC_URL="http://${PUBLIC_IP}:8080"
    BIND="0.0.0.0:8080"
  fi

  cat > "$ENV_FILE" <<EOF
POSTGRES_PASSWORD=${PG_PASS}
JWT_SECRET_KEY=${JWT_KEY}
CREDENTIAL_ENCRYPTION_KEY=${FERNET_KEY}
CORS_ORIGINS=${PUBLIC_URL}
FRONTEND_URL=${PUBLIC_URL}
FRONTEND_BIND=${BIND}
MODEL_DEVICE=cpu

# Optional: auto-bootstrap first admin account once on startup
# (or leave empty and use /setup-admin in your browser)
ADMIN_BOOTSTRAP_EMAIL=
ADMIN_BOOTSTRAP_PASSWORD=

# Optional: Firebase Cloud Messaging (Android/iOS push)
FCM_ENABLED=false
FCM_PROJECT_ID=
FCM_SERVICE_ACCOUNT_PATH=

# Optional: SMTP Email alerts & password reset emails
SMTP_ENABLED=false
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
EOF
  chmod 600 "$ENV_FILE"
  echo "Created $ENV_FILE (permissions 600)."
fi

# 4. Build and launch PostgreSQL + FastAPI/YOLO26 + Nginx/React
echo "Building and starting Docker Compose stack..."
cd "$ROOT/docker"
sudo docker compose up --build -d

# 5. Optional free HTTPS with Caddy when a domain is provided
if [ -n "$DOMAIN" ]; then
  echo "Configuring Caddy free HTTPS for ${DOMAIN}..."
  if ! command -v caddy >/dev/null 2>&1; then
    sudo apt-get update -y
    sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
    sudo apt-get update -y
    sudo apt-get install -y caddy
  fi
  sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
${DOMAIN} {
    reverse_proxy 127.0.0.1:8080 {
        flush_interval -1
    }
}
EOF
  sudo systemctl enable --now caddy
  sudo systemctl reload caddy
  echo ""
  echo "Deployment complete!"
  echo "  Open: https://${DOMAIN}/setup-admin"
  echo "  Health: https://${DOMAIN}/api/health"
else
  PUBLIC_IP="$(curl -s https://api.ipify.org || echo 'YOUR_ORACLE_PUBLIC_IP')"
  echo ""
  echo "Deployment complete!"
  echo "  Open: http://${PUBLIC_IP}:8080/setup-admin"
  echo "  Health: http://${PUBLIC_IP}:8080/api/health"
  echo "  Tip: Once you have a domain, re-run: bash scripts/deploy_oracle.sh yourdomain.com"
fi
echo ""
echo "Check logs with:  cd $ROOT/docker && sudo docker compose logs -f backend"
