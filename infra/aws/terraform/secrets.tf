# ==============================================================================
# NEXUS — AWS Secrets Manager for Production Credentials
# ==============================================================================

# Random secure secret key for session signing
resource "random_password" "app_secret_key" {
  length  = 64
  special = false
}

# Random secure JWT secret for access tokens
resource "random_password" "jwt_secret" {
  length  = 64
  special = false
}

# Random secure Prometheus scraper token
resource "random_password" "metrics_token" {
  length  = 32
  special = false
}

# AWS Secrets Manager Secret Container
resource "aws_secretsmanager_secret" "nexus_production_secrets" {
  name                    = "${var.project_name}/${var.environment}/credentials"
  description             = "NEXUS Production Runtime Secrets (Database, JWT, Redis, Providers)"
  kms_key_id              = aws_kms_key.nexus_master_key.arn
  recovery_window_in_days = 7

  tags = {
    Name = "${var.project_name}-${var.environment}-secrets"
  }
}

# Secret Values Payload
resource "aws_secretsmanager_secret_version" "nexus_production_secrets_val" {
  secret_id = aws_secretsmanager_secret.nexus_production_secrets.id

  secret_string = jsonencode({
    APP_ENV            = "production"
    DEBUG              = "false"
    SECRET_KEY         = random_password.app_secret_key.result
    AUTH_JWT_SECRET    = random_password.jwt_secret.result
    METRICS_AUTH_TOKEN = random_password.metrics_token.result
    POSTGRES_USER      = var.db_username
    POSTGRES_PASSWORD  = random_password.db_password.result
    DATABASE_URL       = "postgresql+psycopg://${var.db_username}:${random_password.db_password.result}@${aws_db_instance.nexus_postgres.endpoint}/${var.db_name}?sslmode=require"
    REDIS_URL          = "rediss://:${random_password.redis_auth_token.result}@${aws_elasticache_replication_group.nexus_redis.primary_endpoint_address}:6379/0"
    REDIS_AUTH_TOKEN   = random_password.redis_auth_token.result
    REDIS_FAIL_CLOSED  = "true"
    REDIS_REQUIRED     = "true"
    NEXUS_KMS_PROVIDER = "aws"
    AWS_KMS_KEY_ARN    = aws_kms_key.nexus_master_key.arn
    AWS_DEFAULT_REGION = var.aws_region
    S3_STORAGE_BUCKET  = aws_s3_bucket.nexus_storage.bucket
  })
}

