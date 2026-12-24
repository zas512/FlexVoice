# FlexVoice local development bootstrap.
# Starts Postgres + Redis, applies migrations, seeds, and runs the API with reload.
#
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\dev.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# 1. Ensure infra containers
Step "Starting Postgres and Redis (docker compose)"
docker compose up -d postgres redis

# 2. Wait for Postgres
Step "Waiting for Postgres to accept connections"
$dbUrl = if ($env:PRISMA_DATABASE_URL) { $env:PRISMA_DATABASE_URL } else { "postgresql://flexvoice:flexvoice123@localhost:5434/flexvoice_db" }
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    & ".venv\Scripts\python.exe" -c "import socket; socket.create_connection(('localhost',5434),2).close()" 2>$null
    if ($LASTEXITCODE -eq 0) { $ok = $true; break }
    Start-Sleep -Seconds 2
}
if (-not $ok) { Write-Error "Postgres did not become reachable on :5434"; exit 1 }

# 3. Generate client + apply migrations
Step "prisma generate"
& ".venv\Scripts\prisma.exe" generate
if ($LASTEXITCODE -ne 0) { Write-Error "prisma generate failed"; exit 1 }

Step "prisma migrate deploy"
& ".venv\Scripts\prisma.exe" migrate deploy --schema prisma/schema.prisma
if ($LASTEXITCODE -ne 0) { Write-Error "prisma migrate deploy failed"; exit 1 }

# 4. Seed
Step "Seeding database"
& ".venv\Scripts\python.exe" prisma/seed.py
if ($LASTEXITCODE -ne 0) { Write-Error "seed failed"; exit 1 }

# 5. Run the API
Step "Starting FastAPI at http://localhost:8000"
& ".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
