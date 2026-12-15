#!/usr/bin/env bash
# ==============================================================================
# ACET-CloudScale | Exam-Day 500-Student Spike + Live Failover Trigger
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_URL="${1:-http://localhost}"

PYTHON_BIN="python3"
if ! command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="python"
fi

if ! "$PYTHON_BIN" -c "import httpx" >/dev/null 2>&1; then
  echo "[INFO] Installing httpx into temporary virtual environment (.venv-loadtest)..."
  "$PYTHON_BIN" -m venv "$SCRIPT_DIR/.venv-loadtest"
  "$SCRIPT_DIR/.venv-loadtest/bin/pip" install --quiet httpx
  PYTHON_BIN="$SCRIPT_DIR/.venv-loadtest/bin/python"
fi

echo "[INFO] Injecting synthetic CPU pressure & running 500-student exam surge..."
"$PYTHON_BIN" "$SCRIPT_DIR/simulate_exam_spike.py" \
  --url "$BASE_URL" \
  --students 500 \
  --concurrency 80 \
  --trigger-cpu-spike
