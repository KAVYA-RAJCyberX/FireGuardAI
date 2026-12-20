# Start FireGuard AI publicly over HTTPS with a free Cloudflare Quick Tunnel
# Serves the built React frontend + FastAPI backend + WebSockets + MJPEG from one origin (:8000)
# No credit card, no account required. Stays online while this PC stays running.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# Check cloudflared
$cfLocal = "$Root\tools\cloudflared.exe"
$cf = Get-Command cloudflared -ErrorAction SilentlyContinue
if (Test-Path $cfLocal) {
    $cfExe = $cfLocal
} elseif ($cf) {
    $cfExe = $cf.Source
} elseif (Test-Path "C:\Program Files (x86)\cloudflared\cloudflared.exe") {
    $cfExe = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
} else {
    Write-Host "Downloading official Cloudflare Tunnel binary..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path "$Root\tools" | Out-Null
    Invoke-WebRequest -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $cfLocal -UseBasicParsing
    $cfExe = $cfLocal
}

if (-not $cfExe) {
    throw "cloudflared installation not found. Reopen PowerShell and retry."
}

# Build frontend if dist missing
if (-not (Test-Path "$Root\frontend\dist\index.html")) {
    Write-Host "Building frontend..." -ForegroundColor Cyan
    Push-Location "$Root\frontend"
    npm run build
    Pop-Location
}

Write-Host "Starting FireGuard AI backend + built SPA on http://127.0.0.1:8000 ..." -ForegroundColor Green
$env:PYTHONPATH = "$Root\backend"
$env:SERVE_FRONTEND_DIST = "true"
Start-Process -FilePath "$Root\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory "$Root\backend" `
    -WindowStyle Minimized

Start-Sleep -Seconds 6
Write-Host "Starting free Cloudflare HTTPS Tunnel (Ctrl+C to stop)..." -ForegroundColor Cyan
& $cfExe tunnel --url http://127.0.0.1:8000
