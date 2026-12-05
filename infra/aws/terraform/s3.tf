# ==============================================================================
# NEXUS — AWS S3 Storage for Tenant Datasets and Pulse Reports
# ==============================================================================

# S3 Bucket for Tenant Datasets, Uploads, and Generated Pulse PDF Reports
resource "aws_s3_bucket" "nexus_storage" {
  bucket        = "${var.project_name}-${var.environment}-storage-${data.aws_caller_identity.current.account_id}"
  force_destroy = false # Protect against accidental loss

  tags = {
    Name        = "${var.project_name}-${var.environment}-storage"
    Description = "Storage for customer CSV datasets and Pulse executive PDF reports"
  }
}

# Strict Block of All Public Access
resource "aws_s3_bucket_public_access_block" "nexus_storage_public_block" {
  bucket = aws_s3_bucket.nexus_storage.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# KMS Server-Side Encryption
resource "aws_s3_bucket_server_side_encryption_configuration" "nexus_storage_encryption" {
  bucket = aws_s3_bucket.nexus_storage.id

  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.nexus_master_key.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

# Object Versioning for Disaster Recovery
resource "aws_s3_bucket_versioning" "nexus_storage_versioning" {
  bucket = aws_s3_bucket.nexus_storage.id
  versioning_configuration {
    status = "Enabled"
  }
}

# Lifecycle Configuration (Archive temporary exports after 30 days)
resource "aws_s3_bucket_lifecycle_configuration" "nexus_storage_lifecycle" {
  bucket = aws_s3_bucket.nexus_storage.id

  rule {
    id     = "expire-temporary-reports"
    status = "Enabled"

    filter {
      prefix = "reports/temp/"
    }

    expiration {
      days = 30
    }
  }
}

