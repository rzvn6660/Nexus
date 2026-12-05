# ==============================================================================
# NEXUS — AWS KMS Customer-Managed Key (CMK) Configuration
# ==============================================================================

# Data source for current AWS Account ID and Caller Identity
data "aws_caller_identity" "current" {}

# Customer Managed Key for Master Key Envelope Encryption
resource "aws_kms_key" "nexus_master_key" {
  description              = "NEXUS Production Customer-Managed Key for Master Envelope Encryption"
  deletion_window_in_days  = 30
  enable_key_rotation      = true
  key_usage                = "ENCRYPT_DECRYPT"
  customer_master_key_spec = "SYMMETRIC_DEFAULT"

  policy = jsonencode({
    Version = "2012-10-17"
    Id      = "nexus-kms-key-policy"
    Statement = [
      {
        Sid    = "EnableRootAdministration"
        Effect = "Allow"
        Principal = {
          AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"
        }
        Action   = "kms:*"
        Resource = "*"
      },
      {
        Sid    = "AllowECSTaskRoleEnvelopeOperations"
        Effect = "Allow"
        Principal = {
          AWS = aws_iam_role.ecs_task_role.arn
        }
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:ReEncrypt*",
          "kms:GenerateDataKey*",
          "kms:DescribeKey"
        ]
        Resource = "*"
      },
      {
        Sid    = "AllowRDSStorageEncryption"
        Effect = "Allow"
        Principal = {
          AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"
        }
        Action = [
          "kms:CreateGrant",
          "kms:DescribeKey",
          "kms:Encrypt",
          "kms:Decrypt"
        ]
        Resource = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService" = "rds.${var.aws_region}.amazonaws.com"
          }
        }
      }
    ]
  })

  tags = {
    Name        = "${var.project_name}-${var.environment}-kms-key"
    Description = "Master Key for Data Encryption Key (DEK) Envelope Protection"
  }
}

# KMS Key Alias
resource "aws_kms_alias" "nexus_master_key_alias" {
  name          = "alias/${var.project_name}-${var.environment}-kek"
  target_key_id = aws_kms_key.nexus_master_key.key_id
}

