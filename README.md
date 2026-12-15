# ACET-CloudScale — AI-Driven Campus Compute & Lab Portal Orchestrator

**ACET-CloudScale** is a production-grade, high-availability campus compute platform designed for **Akshaya College of Engineering and Technology (ACET)**. It orchestrates isolated student lab containers and online coding exams behind a zero-downtime Layer-7 load balancer, paired with an autonomous AI predictive scaling and self-healing controller.

---

## System Architecture

```mermaid
flowchart TB
    Students["Students & Faculty<br/>(500+ Concurrent Exam Logins)"] -->|"HTTP / Port 80"| LB["Nginx Layer-7 Load Balancer<br/>(least_conn · Rate Limiting · Active Health Checks)"]

    LB -->|"/"| FE["React + Vite + Tailwind<br/>Live Ops & Campus Command Center"]
    LB -->|"/api/*"| BE1["FastAPI Backend #1<br/>(backend-1)"]
    LB -->|"/api/*"| BE2["FastAPI Backend #2<br/>(backend-2)"]
    LB -->|"/api/*"| BE3["FastAPI Backend #3<br/>(backend-3)"]
    LB -.->|"Dynamic Scale-Out"| BEN["FastAPI Replicas #4..6<br/>(backend-4..6)"]

    BE1 & BE2 & BE3 --> PG[("PostgreSQL 16<br/>Lab Bookings, Exams, Audit Logs")]
    BE1 & BE2 & BE3 --> RD[("Redis 7.4<br/>Distributed Session Cache")]

    BE1 & BE2 & BE3 & LB -->|"/metrics"| PROM["Prometheus<br/>(5s Scrape Interval)"]
    PROM -->|"PromQL Metrics every 10s"| AI["AI Predictive & Self-Healing Engine<br/>(EWMA + OLS Surge Forecast + Gemini LLM RCA)"]

    AI -->|"Auto-Scale / Restart Nodes"| ORCH["Docker Engine API / Kubernetes API"]
    AI -->|"Dynamic Upstream Weights & Reload"| LB
    AI -->|"Store Predictions & RCA"| PG
```

---

## Repository Layout

| Directory / File | Purpose |
| :--- | :--- |
| `/backend` | FastAPI Campus Lab & Exam Portal (`/api/labs/launch`, `/api/exam/submit`, `/api/metrics`, `/api/dashboard/telemetry`, `/health`, `/metrics`), SQLAlchemy asyncpg + Redis + CPU/RAM workload simulator |
| `/frontend` | React (Vite + Tailwind CSS) UI featuring **Student/Faculty Lab Portal** and **Admin DevOps & AI Telemetry** command center |
| `/load-balancer` | Nginx Reverse Proxy & Layer-7 Load Balancer (`nginx.conf`, `lb_controller.py`) with 2s active health probes, `least_conn` routing, rate limiting, and zero-downtime `nginx -s reload` |
| `/ai-engine` | Autonomous AI controller scraping Prometheus every 10s, forecasting 60s RPS surges, running Gemini API / heuristic RCA, healing crashed nodes, and scaling replicas |
| `/k8s` | Production Kubernetes manifests (`namespace.yaml`, `rbac.yaml`, `deployment.yaml`, `service.yaml`, `ingress-lb.yaml`, `hpa.yaml`, `prometheus-config.yaml`) |
| `/infra-aws` | Terraform AWS IaC (`main.tf`, `variables.tf`, `outputs.tf`) provisioning VPC, ALB, ASG, EKS cluster, and CloudWatch/SNS alarms |
| `/scripts` | `deploy-local.sh` / `deploy-local.ps1` (one-command build & health check) and `simulate-exam-spike.sh` / `simulate-exam-spike.ps1` / `simulate_exam_spike.py` (500-student async load test) |
| `/tests` | Automated unit & integration tests (`test_backend_api.py`, `test_ai_engine.py`, `test_lb_controller.py`) |
| `/prometheus` | Prometheus configuration with DNS service discovery for dynamic backend scaling |
| `/postgres` | Idempotent PostgreSQL schema initialization |

---

## Step-by-Step Live Demo Guide

### 1. Configure Environment
```bash
cp .env.example .env
# Optional: Add your GEMINI_API_KEY in .env to enable Gemini LLM Root Cause Analysis
```

### 2. Launch the Multi-Node Cluster (One Command)
**Linux / macOS:**
```bash
chmod +x scripts/deploy-local.sh scripts/simulate-exam-spike.sh
./scripts/deploy-local.sh
```
**Windows PowerShell:**
```powershell
.\scripts\deploy-local.ps1
```
Or directly with Docker Compose:
```bash
docker compose up --build -d
```

Open the portal in your browser:
- **Campus Lab Portal & Live Ops Command Center:** `http://localhost`
- **Nginx Load Balancer Control API:** `http://localhost:9091/status`
- **Prometheus:** `http://localhost:9090`
- **AI Engine Status:** `http://localhost:9100/status`

### 3. Verify Zero-Downtime Failover Live
1. Open the **DevOps & AI Telemetry** tab in `http://localhost`. Note `3/3` healthy backend nodes (`backend-1`, `backend-2`, `backend-3`).
2. Kill one backend container while sending requests:
   ```bash
   docker kill acet-backend-2
   ```
3. Immediately launch labs or submit exams in the **Student / Faculty Portal** tab. Nginx routes 100% of traffic to `backend-1` and `backend-3` with **zero failed requests**.
4. Within ~10–15 seconds, the **AI Predictive & Self-Healing Engine** detects `backend-2` down in Prometheus, diagnoses the outage, restarts `acet-backend-2` via the Docker Engine API, restores it in the Nginx pool, and logs the incident in the **Auto-Remediation Audit Log**.

### 4. Trigger the 500-Student Exam-Day Spike
```bash
# Linux / macOS
./scripts/simulate-exam-spike.sh

# Windows PowerShell
.\scripts\simulate-exam-spike.ps1
```

### 5. Run Automated Unit & Integration Tests
```bash
python -m pip install -r backend/requirements.txt -r ai-engine/requirements.txt -r tests/requirements-test.txt
pytest tests/ -v
```
Watch the Live Ops Command Center as:
1. RPS surges across `backend-1..3` and P95 latency / CPU saturation rises.
2. The AI time-series detector computes a rising anomaly score and 60s RPS forecast.
3. The AI Engine autonomously spawns `backend-4` (and `backend-5` if needed), waits for `/health`, updates Nginx upstream weights dynamically, and logs the Root-Cause Analysis.
4. Once the spike finishes, the AI Engine gracefully drains and scales in extra replicas after the cooldown period.

---

## CI/CD & Cloud Container Registry
Every push to `main` triggers [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) to:
1. Run `pytest tests/ -v`, compile all Python services, build the React/Vite frontend, validate `infra-aws/` Terraform, and validate `docker-compose.yml`.
2. Build and publish container images to GitHub Container Registry (`ghcr.io`):
   - `ghcr.io/dhanalakshmitechnology-sketch/acet-cloudscale-backend:latest`
   - `ghcr.io/dhanalakshmitechnology-sketch/acet-cloudscale-frontend:latest`
   - `ghcr.io/dhanalakshmitechnology-sketch/acet-cloudscale-load-balancer:latest`
   - `ghcr.io/dhanalakshmitechnology-sketch/acet-cloudscale-ai-engine:latest`

## Kubernetes Deployment
```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/rbac.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml
kubectl apply -f k8s/prometheus-config.yaml
kubectl apply -f k8s/hpa.yaml
kubectl apply -f k8s/ingress-lb.yaml
```

## AWS Terraform & EKS Deployment
### One-Command Deploy (Recommended via AWS CloudShell)
Open **AWS CloudShell** in your AWS Console and run:
```bash
git clone https://github.com/dhanalakshmitechnology-sketch/ACET_College_of_engineering.git
cd ACET_College_of_engineering
chmod +x scripts/deploy-aws-eks.sh
./scripts/deploy-aws-eks.sh
```
*(If your GHCR packages are private, export `GHCR_USER` and `GHCR_TOKEN` before running, or set the 4 packages to Public on GitHub.)*

### Manual Terraform Apply
```bash
cd infra-aws
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```
