# ==============================================================================
# ACET-CloudScale | Windows PowerShell 500-Student Exam-Day Spike Trigger
# ==============================================================================
param(
    [string]$BaseUrl = "http://localhost",
    [int]$Students = 500,
    [int]$Concurrency = 80
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PyScript = Join-Path $ScriptDir "simulate_exam_spike.py"

$PythonCmd = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $PythonCmd) {
    $PythonCmd = (Get-Command python3 -ErrorAction SilentlyContinue).Source
}
if (-not $PythonCmd) {
    Write-Error "Python 3 is required to run simulate_exam_spike.py."
    exit 1
}

$VenvDir = Join-Path $ScriptDir ".venv-loadtest"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

& $PythonCmd -c "import httpx" 2>$null
if ($LASTEXITCODE -ne 0) {
    if (-not (Test-Path $VenvPython)) {
        Write-Host "[INFO] Creating temporary virtual environment (.venv-loadtest) for httpx..." -ForegroundColor Yellow
        & $PythonCmd -m venv $VenvDir
        & (Join-Path $VenvDir "Scripts\pip.exe") install --quiet httpx
    }
    $PythonCmd = $VenvPython
}

Write-Host "[INFO] Injecting synthetic CPU pressure & running $Students-student exam surge..." -ForegroundColor Green
& $PythonCmd $PyScript --url $BaseUrl --students $Students --concurrency $Concurrency --trigger-cpu-spike
