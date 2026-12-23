# FireGuard AI — Production Operations & Security Runbook

## 1. Rollback Plan for Bad Deploys
1. Identify the last known-good Git commit: `git log -n 5 --oneline`
2. Check out the good commit or revert:
   ```bash
   git checkout <GOOD_COMMIT_SHA>
   cd docker && docker compose up --build -d
   ```
3. If a database migration was applied, restore the pre-deploy backup:
   - **SQLite:** `python scripts/backup_db.py restore fireguard_backup_YYYYMMDD_HHMMSS.db`
   - **PostgreSQL:** `psql -U fireguard fireguard < backup_YYYY-MM-DD.sql`

## 2. Secret & Key Rotation Procedure
- **`JWT_SECRET_KEY`**: Generate a new 48-byte URL-safe secret, update `.env`, and restart the backend. All existing JWTs & sessions are immediately invalidated (users re-authenticate cleanly).
- **`CREDENTIAL_ENCRYPTION_KEY` (Fernet)**: Use `cryptography.fernet.MultiFernet([new_key, old_key])` or re-encrypt `camera_credentials` before retiring `old_key`, or ask users to re-enter camera credentials after rotation.
- **Agent API Keys**: Users or admins can immediately revoke compromised agents via **Cameras & Agents → Revoke** (`DELETE /api/agents/{id}/revoke`).
- **ntfy Topics**: Click **Generate** in **Notifications** to rotate to a new unpredictable topic and re-subscribe on your phone.

## 3. Uptime Monitoring & External Alerting
- Point an uptime monitor (e.g., UptimeRobot, Better Stack, Healthchecks.io) to:
  - `GET https://your-domain.com/api/health` (expect HTTP `200` and `"status":"ok"` + `"model_status":"ready"`).
- Alert when: HTTP != 200, latency > 3s, or `"model_status"` != `"ready"`.

## 4. Spend Caps & Billing Alerts (Cloud Hosting)
- **Oracle Cloud Always Free**: Enable **Budgets & Cost Alerts** in Oracle Billing (set a \$1/mo budget alert so any accidental paid resource triggers an email immediately).
- **Neon / Vercel / Cloudflare**: Keep billing/usage alerts enabled in each dashboard; avoid auto-scaling GPU instances without hard monthly spend limits.

## 5. Custom Domain, SSL & Email Authentication (SPF / DKIM / DMARC)
- **Domain & SSL**: Point DNS `A` record to your VPS IP and run `bash scripts/deploy_oracle.sh yourdomain.com` (Caddy automatically provisions & renews Let's Encrypt TLS + `wss://`).
- **Email Auth (when using `SMTP_ENABLED=true`)**:
  - **SPF (`TXT @`)**: `v=spf1 include:_spf.your-smtp-provider.com ~all`
  - **DKIM (`TXT selector._domainkey`)**: Add the public key CNAME/TXT provided by your SMTP provider (Google Workspace, Postmark, SES, etc.).
  - **DMARC (`TXT _dmarc`)**: `v=DMARC1; p=quarantine; rua=mailto:dmarc@yourdomain.com; adkim=s; aspf=s`
