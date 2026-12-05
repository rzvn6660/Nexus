# ==============================================================================
# NEXUS — AWS ElastiCache for Redis 7.x with TLS & Authentication
# ==============================================================================

# Random secure auth token for Redis AUTH
resource "random_password" "redis_auth_token" {
  length  = 48
  special = false # Redis auth tokens require alphanumeric strings without special shell characters
}

# Subnet Group for Redis in Private Subnets
resource "aws_elasticache_subnet_group" "nexus_redis_subnet_group" {
  name       = "${var.project_name}-${var.environment}-redis-subnet-group"
  subnet_ids = aws_subnet.private[*].id

  tags = {
    Name = "${var.project_name}-${var.environment}-redis-subnet-group"
  }
}

# Parameter Group for Redis 7.x
resource "aws_elasticache_parameter_group" "nexus_redis7_params" {
  name   = "${var.project_name}-${var.environment}-redis7-params"
  family = "redis7"

  # Enforce fail-safe memory policy (noeviction preserves rate limits & revoked token state)
  parameter {
    name  = "maxmemory-policy"
    value = "noeviction"
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-redis7-params"
  }
}

# ElastiCache Redis Replication Group
resource "aws_elasticache_replication_group" "nexus_redis" {
  replication_group_id = "${var.project_name}-${var.environment}-redis"
  description          = "NEXUS Shared Security State, Rate Limiting, and Token Revocation Cache"
  node_type            = var.redis_node_type
  port                 = 6379
  parameter_group_name = aws_elasticache_parameter_group.nexus_redis7_params.name
  subnet_group_name    = aws_elasticache_subnet_group.nexus_redis_subnet_group.name
  security_group_ids   = [aws_security_group.redis.id]

  # Security & Encryption (Phase 31B Requirements)
  at_rest_encryption_enabled = true
  kms_key_id                 = aws_kms_key.nexus_master_key.arn
  transit_encryption_enabled = true
  auth_token                 = random_password.redis_auth_token.result

  # Availability & Failover
  automatic_failover_enabled = false # Single-node for controlled-beta; set true with multi-AZ for large-scale production
  num_cache_clusters         = var.redis_num_cache_nodes
  apply_immediately          = true
  auto_minor_version_upgrade = true
  maintenance_window         = "sun:06:00-sun:07:00"

  tags = {
    Name = "${var.project_name}-${var.environment}-redis"
  }
}

