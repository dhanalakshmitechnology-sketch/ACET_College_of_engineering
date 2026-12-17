#!/usr/bin/env bash
# ==============================================================================
# ACET-CloudScale | One-Command AWS EKS Deployment Script (AWS CloudShell / Linux)
# ==============================================================================
set -euo pipefail

AWS_REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
CLUSTER_NAME="${CLUSTER_NAME:-acet-cloudscale}"
TF_VERSION="1.9.8"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INFRA_DIR="$ROOT_DIR/infra-aws"
K8S_DIR="$ROOT_DIR/k8s"

echo "================================================================="
echo " ACET-CloudScale | AWS EKS Live Cloud Deployment"
echo "================================================================="

# 1. Verify AWS Identity
echo "[1/6] Checking AWS identity..."
aws sts get-caller-identity >/dev/null

# 2. Ensure Terraform is available (helpful in AWS CloudShell)
if ! command -v terraform >/dev/null 2>&1; then
  echo "[2/6] Installing Terraform v${TF_VERSION} into \$HOME/.local/bin..."
  mkdir -p "$HOME/.local/bin"
  curl -fsSL "https://releases.hashicorp.com/terraform/${TF_VERSION}/terraform_${TF_VERSION}_linux_amd64.zip" -o /tmp/terraform.zip
  unzip -qo /tmp/terraform.zip -d "$HOME/.local/bin"
  rm -f /tmp/terraform.zip
  export PATH="$HOME/.local/bin:$PATH"
else
  echo "[2/6] Using existing $(terraform version | head -n 1)"
fi

# 3. Provision AWS VPC, ALB, ASG, EKS & CloudWatch
echo "[3/6] Applying Terraform infrastructure in $AWS_REGION..."
cd "$INFRA_DIR"
terraform init -upgrade
terraform apply -auto-approve \
  -var="aws_region=$AWS_REGION" \
  -var="project_name=$CLUSTER_NAME"

# 4. Configure kubectl for EKS
echo "[4/6] Configuring kubectl for EKS cluster '$CLUSTER_NAME'..."
aws eks update-kubeconfig --region "$AWS_REGION" --name "$CLUSTER_NAME"

# 5. Install NGINX Ingress Controller for AWS
echo "[5/6] Installing NGINX Ingress Controller..."
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/controller-v1.11.3/deploy/static/provider/aws/deploy.yaml
kubectl rollout status deployment/ingress-nginx-controller -n ingress-nginx --timeout=240s

# 6. Deploy ACET-CloudScale Kubernetes Workloads
echo "[6/6] Deploying ACET-CloudScale manifests to EKS..."
kubectl apply -f "$K8S_DIR/namespace.yaml"
kubectl apply -f "$K8S_DIR/rbac.yaml"

# Optional private GHCR pull secret if GHCR_USER and GHCR_TOKEN are exported
if [ -n "${GHCR_USER:-}" ] && [ -n "${GHCR_TOKEN:-}" ]; then
  kubectl create secret docker-registry ghcr-secret \
    --namespace acet-cloudscale \
    --docker-server=ghcr.io \
    --docker-username="$GHCR_USER" \
    --docker-password="$GHCR_TOKEN" \
    --dry-run=client -o yaml | kubectl apply -f -
  kubectl patch serviceaccount default -n acet-cloudscale \
    -p '{"imagePullSecrets":[{"name":"ghcr-secret"}]}'
  kubectl patch serviceaccount acet-ai-engine-sa -n acet-cloudscale \
    -p '{"imagePullSecrets":[{"name":"ghcr-secret"}]}'
fi

kubectl apply -f "$K8S_DIR/deployment.yaml"
kubectl apply -f "$K8S_DIR/service.yaml"
kubectl apply -f "$K8S_DIR/prometheus-config.yaml"
kubectl apply -f "$K8S_DIR/hpa.yaml"
kubectl apply -f "$K8S_DIR/ingress-lb.yaml"

echo "[INFO] Waiting for ACET-CloudScale pods to become ready..."
kubectl rollout status statefulset/postgres -n acet-cloudscale --timeout=240s
kubectl rollout status deployment/acet-backend -n acet-cloudscale --timeout=240s
kubectl rollout status deployment/acet-frontend -n acet-cloudscale --timeout=180s
kubectl rollout status deployment/acet-ai-engine -n acet-cloudscale --timeout=180s

ELB_HOST="$(kubectl get svc ingress-nginx-controller -n ingress-nginx -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')"
echo ""
echo "================================================================="
echo " ACET-CloudScale is LIVE on AWS EKS!"
echo "   Public URL : http://${ELB_HOST}"
echo "================================================================="
