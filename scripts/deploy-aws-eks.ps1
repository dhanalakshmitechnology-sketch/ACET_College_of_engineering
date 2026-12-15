# ==============================================================================
# ACET-CloudScale | End-to-End AWS EKS + ALB Cloud Deployment Script
# ==============================================================================
param(
    [string]$AwsRegion = "ap-south-1",
    [string]$ClusterName = "acet-cloudscale"
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$InfraDir = Join-Path $RootDir "infra-aws"
$K8sDir = Join-Path $RootDir "k8s"

Write-Host "[1/5] Verifying AWS CLI credentials..." -ForegroundColor Cyan
aws sts get-caller-identity | Out-Host
if ($LASTEXITCODE -ne 0) {
    Write-Error "AWS CLI is not authenticated. Run 'aws configure' first."
    exit 1
}

Write-Host "[2/5] Provisioning AWS VPC, ALB, ASG, EKS & CloudWatch via Terraform..." -ForegroundColor Cyan
Push-Location $InfraDir
try {
    terraform init
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    terraform apply -auto-approve -var="aws_region=$AwsRegion" -var="project_name=$ClusterName"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "[3/5] Updating kubeconfig for EKS cluster '$ClusterName'..." -ForegroundColor Cyan
aws eks update-kubeconfig --region $AwsRegion --name $ClusterName
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[4/5] Installing NGINX Ingress Controller for AWS..." -ForegroundColor Cyan
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/controller-v1.11.3/deploy/static/provider/aws/deploy.yaml
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
kubectl rollout status deployment/ingress-nginx-controller -n ingress-nginx --timeout=180s

Write-Host "[5/5] Deploying ACET-CloudScale Kubernetes manifests..." -ForegroundColor Cyan
kubectl apply -f (Join-Path $K8sDir "namespace.yaml")
kubectl apply -f (Join-Path $K8sDir "rbac.yaml")
kubectl apply -f (Join-Path $K8sDir "deployment.yaml")
kubectl apply -f (Join-Path $K8sDir "service.yaml")
kubectl apply -f (Join-Path $K8sDir "prometheus-config.yaml")
kubectl apply -f (Join-Path $K8sDir "hpa.yaml")
kubectl apply -f (Join-Path $K8sDir "ingress-lb.yaml")

Write-Host "Waiting for backend & frontend pods..." -ForegroundColor Yellow
kubectl rollout status deployment/acet-backend -n acet-cloudscale --timeout=240s
kubectl rollout status deployment/acet-frontend -n acet-cloudscale --timeout=180s

$IngressHost = kubectl get svc ingress-nginx-controller -n ingress-nginx -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
Write-Host ""
Write-Host "=================================================================" -ForegroundColor Green
Write-Host " ACET-CloudScale is LIVE on AWS EKS!" -ForegroundColor Green
Write-Host "   Public URL : http://$IngressHost" -ForegroundColor Green
Write-Host "=================================================================" -ForegroundColor Green
