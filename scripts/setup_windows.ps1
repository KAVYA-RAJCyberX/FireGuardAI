# FireGuard AI — Windows Setup Script (PowerShell)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "=== FireGuard AI Windows Installer ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    Write-Host "Creating Python virtual environment..."
    python -m venv --system-site-packages .venv
}

Write-Host "Installing backend dependencies..."
& .\.venv\Scripts\pip.exe install -r backend\requirements.txt

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    $jwt = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
    $fernet = & .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    (Get-Content ".env") -replace "^JWT_SECRET_KEY=$", "JWT_SECRET_KEY=$jwt" -replace "^CREDENTIAL_ENCRYPTION_KEY=$", "CREDENTIAL_ENCRYPTION_KEY=$fernet" | Set-Content ".env"
    Write-Host "Generated .env with fresh random JWT & encryption keys." -ForegroundColor Green
}

Write-Host "Installing frontend dependencies..."
Push-Location frontend
npm install
npm run build
Pop-Location

Write-Host ""
Write-Host "Setup complete!" -ForegroundColor Green
Write-Host "Start FireGuard AI with:  .\scripts\start_dev.ps1"
Write-Host "Then open http://localhost:5173 to run the one-time Admin Setup wizard."
