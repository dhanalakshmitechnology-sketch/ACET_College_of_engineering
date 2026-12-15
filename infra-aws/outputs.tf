# ==============================================================================
# ACET-CloudScale | AWS Terraform Outputs
# ==============================================================================

output "vpc_id" {
  description = "ID of the ACET-CloudScale VPC"
  value       = aws_vpc.main.id
}

output "alb_dns_name" {
  description = "Public DNS endpoint of the Application Load Balancer"
  value       = aws_lb.campus_alb.dns_name
}

output "eks_cluster_name" {
  description = "Name of the Amazon EKS cluster"
  value       = aws_eks_cluster.campus_eks.name
}

output "eks_cluster_endpoint" {
  description = "Kubernetes API server endpoint for EKS"
  value       = aws_eks_cluster.campus_eks.endpoint
}

output "autoscaling_group_name" {
  description = "EC2 Auto Scaling Group name"
  value       = aws_autoscaling_group.campus_asg.name
}

output "sns_alerts_topic_arn" {
  description = "SNS Topic ARN for CloudWatch operational alarms"
  value       = aws_sns_topic.ops_alerts.arn
}
