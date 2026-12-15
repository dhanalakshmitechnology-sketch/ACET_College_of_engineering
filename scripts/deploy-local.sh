#!/usr/bin/env bash
# ==============================================================================
# ACET-CloudScale | One-Command Local Cluster Deployment & Health Verification
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "================================================================="
echo " ACET-CloudScale | Autonomous Campus Compute Orchestrator"
echo " Akshaya College of Engineering and Technology"
echo "================================================================="

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] Docker is required but not found in PATH."
  exit 1
fi

if [ ! -f ".env" ]; then
  echo "[INFO] Creating .env from .env.example..."
  cp .env.example .env
fi

echo "[STEP 1/3] Building images and launching multi-node cluster..."
docker compose up --build -d

echo "[STEP 2/3] Waiting for Load Balancer, Backend Replicas, Prometheus, and AI Engine..."
MAX_WAIT=90
ELAPSED=0
while [ "$ELAPSED" -lt "$MAX_WAIT" ]; do
  if curl -fsS "http://localhost/health" >/dev/null 2>&1 \
    && curl -fsS "http://localhost:9091/status" >/dev/null 2>&1 \
    && curl -fsS "http://localhost:9100/health" >/dev/null 2>&1 \
    && curl -fsS "http://localhost:9090/-/healthy" >/dev/null 2>&1; then
    break
  fi
  sleep 3
  ELAPSED=$((ELAPSED + 3))
  printf "."
done
echo ""

if [ "$ELAPSED" -ge "$MAX_WAIT" ]; then
  echo "[ERROR] Cluster failed to become healthy within ${MAX_WAIT}s."
  docker compose ps
  exit 1
fi

echo "[STEP 3/3] Verifying Layer-7 Load Balancing across backend replicas..."
for i in 1 2 3 4 5 6; do
  NODE=$(curl -sS http://localhost/health | python3 -c "import sys,json; print(json.load(sys.stdin)['node_id'])")
  echo "  Probe #$i served by: $NODE"
done

echo ""
echo "================================================================="
echo " Cluster UP and Verified!"
echo "   Portal & Live Ops UI : http://localhost"
echo "   Load Balancer Status : http://localhost:9091/status"
echo "   Prometheus Metrics   : http://localhost:9090"
echo "   AI Engine Telemetry  : http://localhost:9100/status"
echo "================================================================="
