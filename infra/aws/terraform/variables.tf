# ==============================================================================
# NEXUS — AWS Infrastructure Terraform Variables (Controlled-Beta)
# ==============================================================================

variable "aws_region" {
  description = "AWS deployment region"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment name (e.g. controlled-beta, production)"
  type        = string
  default     = "controlled-beta"
}

variable "project_name" {
  description = "Project name prefix for all AWS resources"
  type        = string
  default     = "nexus"
}

# --- Network & VPC ---
variable "vpc_cidr" {
  description = "CIDR block for the NEXUS VPC"
  type        = string
  default     = "10.0.0.0/16"
}

variable "availability_zones" {
  description = "List of availability zones to distribute resources across"
  type        = list(string)
  default     = ["us-east-1a", "us-east-1b"]
}

variable "allowed_ingress_cidrs" {
  description = "CIDR blocks permitted to access the ALB (restrict to corporate VPN / beta IPs)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

# --- Domain & Ingress ---
variable "domain_name" {
  description = "Root domain name for NEXUS (e.g. nexus-beta.yourcompany.com)"
  type        = string
  default     = "nexus.internal"
}

variable "acm_certificate_arn" {
  description = "ARN of existing ACM certificate for HTTPS listener (optional, dummy if blank)"
  type        = string
  default     = ""
}

# --- RDS PostgreSQL 16 ---
variable "db_instance_class" {
  description = "RDS instance class for PostgreSQL 16"
  type        = string
  default     = "db.t4g.medium"
}

variable "db_allocated_storage" {
  description = "Allocated storage in GB for RDS"
  type        = number
  default     = 50
}

variable "db_max_allocated_storage" {
  description = "Maximum storage auto-scaling threshold in GB"
  type        = number
  default     = 200
}

variable "db_name" {
  description = "Initial database name"
  type        = string
  default     = "nexus_production_db"
}

variable "db_username" {
  description = "Master database username"
  type        = string
  default     = "nexus_master"
}

variable "db_multi_az" {
  description = "Enable Multi-AZ deployment (set false for cost-conscious controlled-beta)"
  type        = bool
  default     = false
}

variable "db_backup_retention_days" {
  description = "Automated backup retention in days (enables Point-in-Time Recovery)"
  type        = number
  default     = 7
}

# --- ElastiCache Redis ---
variable "redis_node_type" {
  description = "ElastiCache node type for Redis 7.x"
  type        = string
  default     = "cache.t4g.small"
}

variable "redis_num_cache_nodes" {
  description = "Number of cache nodes in Redis cluster"
  type        = number
  default     = 1
}

# --- ECS Fargate ---
variable "api_cpu" {
  description = "CPU units for API container (1024 = 1 vCPU)"
  type        = number
  default     = 1024
}

variable "api_memory" {
  description = "Memory in MiB for API container"
  type        = number
  default     = 2048
}

variable "api_desired_count" {
  description = "Desired number of API tasks behind ALB"
  type        = number
  default     = 2
}

variable "scheduler_cpu" {
  description = "CPU units for dedicated Scheduler worker container"
  type        = number
  default     = 512
}

variable "scheduler_memory" {
  description = "Memory in MiB for dedicated Scheduler worker container"
  type        = number
  default     = 1024
}

variable "backend_image_tag" {
  description = "Docker image tag for backend container"
  type        = string
  default     = "latest"
}

variable "frontend_image_tag" {
  description = "Docker image tag for frontend container"
  type        = string
  default     = "latest"
}

