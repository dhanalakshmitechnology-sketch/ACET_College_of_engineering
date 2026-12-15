# ==============================================================================
# ACET-CloudScale | Windows PowerShell Cluster Deployment & Health Verification
# ==============================================================================
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RootDir

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " ACET-CloudScale | Autonomous Campus Compute Orchestrator" -ForegroundColor Cyan
Write-Host " Akshaya College of Engineering and Technology" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker is required but was not found in PATH. Please start Docker Desktop."
    exit 1
}

if (-not (Test-Path ".env")) {
    Write-Host "[INFO] Creating .env from .env.example..." -ForegroundColor Yellow
    Copy-Item ".env.example" ".env"
}

Write-Host "[STEP 1/3] Building images and launching multi-node cluster..." -ForegroundColor Green
docker compose up --build -d
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[STEP 2/3] Waiting for Load Balancer, Backend Replicas, Prometheus, and AI Engine..." -ForegroundColor Green
$MaxWait = 90
$Elapsed = 0
$Healthy = $false

while ($Elapsed -lt $MaxWait) {
    try {
        $h1 = Invoke-RestMethod -Uri "http://localhost/health" -TimeoutSec 2
        $h2 = Invoke-RestMethod -Uri "http://localhost:9091/status" -TimeoutSec 2
        $h3 = Invoke-RestMethod -Uri "http://localhost:9100/health" -TimeoutSec 2
        $h4 = Invoke-WebRequest -Uri "http://localhost:9090/-/healthy" -UseBasicParsing -TimeoutSec 2
        if ($h1.status -eq "healthy" -and $h2.healthy_count -ge 1 -and $h3.status -eq "healthy" -and $h4.StatusCode -eq 200) {
            $Healthy = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 3
        $Elapsed += 3
        Write-Host -NoNewline "."
    }
}
Write-Host ""

if (-not $Healthy) {
    Write-Error "Cluster failed to become healthy within ${MaxWait}s."
    docker compose ps
    exit 1
}

Write-Host "[STEP 3/3] Verifying Layer-7 Load Balancing across backend replicas..." -ForegroundColor Green
1..6 | ForEach-Object {
    $resp = Invoke-RestMethod -Uri "http://localhost/health" -TimeoutSec 3
    Write-Host ("  Probe #{0} served by: {1}" -f $_, $resp.node_id)
}

Write-Host ""
Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " Cluster UP and Verified!" -ForegroundColor Green
Write-Host "   Portal & Live Ops UI : http://localhost"
Write-Host "   Load Balancer Status : http://localhost:9091/status"
Write-Host "   Prometheus Metrics   : http://localhost:9090"
Write-Host "   AI Engine Telemetry  : http://localhost:9100/status"
Write-Host "=================================================================" -ForegroundColor Cyan
