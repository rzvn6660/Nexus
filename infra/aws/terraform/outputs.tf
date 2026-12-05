# ==============================================================================
# NEXUS — AWS Infrastructure Outputs (Controlled-Beta)
# ==============================================================================

output "vpc_id" {
  description = "ID of the NEXUS VPC"
  value       = aws_vpc.nexus_vpc.id
}

output "alb_dns_name" {
  description = "Public DNS name of the Application Load Balancer"
  value       = aws_lb.nexus_alb.dns_name
}

output "rds_endpoint" {
  description = "Connection endpoint for RDS PostgreSQL 16"
  value       = aws_db_instance.nexus_postgres.endpoint
}

output "redis_primary_endpoint" {
  description = "Connection endpoint for ElastiCache Redis 7"
  value       = aws_elasticache_replication_group.nexus_redis.primary_endpoint_address
}

output "kms_key_arn" {
  description = "ARN of the AWS KMS Customer Managed Master Key"
  value       = aws_kms_key.nexus_master_key.arn
}

output "s3_storage_bucket" {
  description = "Name of the S3 tenant assets storage bucket"
  value       = aws_s3_bucket.nexus_storage.bucket
}

output "secrets_manager_secret_arn" {
  description = "ARN of the AWS Secrets Manager production credentials container"
  value       = aws_secretsmanager_secret.nexus_production_secrets.arn
}

output "ecr_backend_url" {
  description = "ECR repository URL for backend container image"
  value       = aws_ecr_repository.backend.repository_url
}

output "ecr_frontend_url" {
  description = "ECR repository URL for frontend container image"
  value       = aws_ecr_repository.frontend.repository_url
}

