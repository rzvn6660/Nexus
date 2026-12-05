# ==============================================================================
# NEXUS — AWS RDS PostgreSQL 16 + pgvector Configuration
# ==============================================================================

# Random secure password for PostgreSQL master user
resource "random_password" "db_password" {
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

# Subnet Group for RDS in Private Subnets
resource "aws_db_subnet_group" "nexus_db_subnet_group" {
  name       = "${var.project_name}-${var.environment}-db-subnet-group"
  subnet_ids = aws_subnet.private[*].id

  tags = {
    Name = "${var.project_name}-${var.environment}-db-subnet-group"
  }
}

# Custom Parameter Group to Enable pgvector
resource "aws_db_parameter_group" "nexus_pg16_params" {
  name   = "${var.project_name}-${var.environment}-pg16-params"
  family = "postgres16"

  # Preload vector extension library for pgvector support
  parameter {
    name  = "shared_preload_libraries"
    value = "vector"
  }

  # Enforce TLS encryption on all connections
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  # Connection optimization
  parameter {
    name  = "idle_in_transaction_session_timeout"
    value = "60000" # 60 seconds
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-pg16-params"
  }
}

# PostgreSQL 16 Database Instance
resource "aws_db_instance" "nexus_postgres" {
  identifier            = "${var.project_name}-${var.environment}-db"
  engine                = "postgres"
  engine_version        = "16.1"
  instance_class        = var.db_instance_class
  allocated_storage     = var.db_allocated_storage
  max_allocated_storage = var.db_max_allocated_storage
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = aws_kms_key.nexus_master_key.arn

  db_name  = var.db_name
  username = var.db_username
  password = random_password.db_password.result
  port     = 5432

  db_subnet_group_name   = aws_db_subnet_group.nexus_db_subnet_group.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  parameter_group_name   = aws_db_parameter_group.nexus_pg16_params.name
  publicly_accessible    = false

  multi_az                  = var.db_multi_az
  backup_retention_period   = var.db_backup_retention_days
  backup_window             = "03:00-04:00" # UTC (low business traffic)
  maintenance_window        = "Sun:04:30-Sun:05:30"
  copy_tags_to_snapshot     = true
  deletion_protection       = true # Prevent accidental termination
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.project_name}-${var.environment}-db-final-snapshot"

  auto_minor_version_upgrade  = true
  allow_major_version_upgrade = false

  tags = {
    Name = "${var.project_name}-${var.environment}-db"
  }
}

