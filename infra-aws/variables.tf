# ==============================================================================
# ACET-CloudScale | AWS Production Terraform Variables
# ==============================================================================

variable "aws_region" {
  description = "AWS region for ACET-CloudScale deployment"
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Project prefix for all AWS resources"
  type        = string
  default     = "acet-cloudscale"
}

variable "environment" {
  description = "Deployment environment (production, staging)"
  type        = string
  default     = "production"
}

variable "vpc_cidr" {
  description = "CIDR block for the campus compute VPC"
  type        = string
  default     = "10.42.0.0/16"
}

variable "availability_zones" {
  description = "Availability zones for high availability"
  type        = list(string)
  default     = ["ap-south-1a", "ap-south-1b"]
}

variable "eks_cluster_version" {
  description = "Kubernetes control plane version for EKS"
  type        = string
  default     = "1.31"
}

variable "eks_instance_types" {
  description = "EC2 instance types for EKS worker nodes"
  type        = list(string)
  default     = ["t3.medium"]
}

variable "asg_instance_type" {
  description = "EC2 instance type for ALB-backed compute Auto Scaling Group"
  type        = string
  default     = "t3.small"
}

variable "min_nodes" {
  description = "Minimum compute nodes"
  type        = number
  default     = 3
}

variable "desired_nodes" {
  description = "Initial desired compute nodes"
  type        = number
  default     = 3
}

variable "max_nodes" {
  description = "Maximum compute nodes during exam-day spikes"
  type        = number
  default     = 10
}

variable "alert_email" {
  description = "Email endpoint for CloudWatch SNS auto-remediation alerts"
  type        = string
  default     = "devops@acet.edu.in"
}
