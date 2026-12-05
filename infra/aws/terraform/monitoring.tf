# ==============================================================================
# NEXUS — AWS CloudWatch Logs, Alarms & Monitoring (Controlled-Beta)
# ==============================================================================

# --- CloudWatch Log Groups (30-day retention) ---
resource "aws_cloudwatch_log_group" "ecs_api" {
  name              = "/ecs/${var.project_name}-${var.environment}-api"
  retention_in_days = 30

  tags = {
    Name = "${var.project_name}-${var.environment}-api-logs"
  }
}

resource "aws_cloudwatch_log_group" "ecs_scheduler" {
  name              = "/ecs/${var.project_name}-${var.environment}-scheduler"
  retention_in_days = 30

  tags = {
    Name = "${var.project_name}-${var.environment}-scheduler-logs"
  }
}

resource "aws_cloudwatch_log_group" "ecs_web" {
  name              = "/ecs/${var.project_name}-${var.environment}-web"
  retention_in_days = 30

  tags = {
    Name = "${var.project_name}-${var.environment}-web-logs"
  }
}

# --- SNS Topic for Operational Alerts ---
resource "aws_sns_topic" "nexus_alerts" {
  name = "${var.project_name}-${var.environment}-alerts"

  tags = {
    Name = "${var.project_name}-${var.environment}-alerts"
  }
}

# --- CloudWatch Metric Alarms ---

# 1. ALB High 5xx Error Rate Alarm (> 1% 5xx errors over 5 minutes)
resource "aws_cloudwatch_metric_alarm" "alb_5xx_errors" {
  alarm_name          = "${var.project_name}-${var.environment}-alb-high-5xx"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "HTTPCode_Target_5XX_Count"
  namespace           = "AWS/ApplicationELB"
  period              = 300
  statistic           = "Sum"
  threshold           = 10
  alarm_description   = "Triggers when ALB targets return more than 10 5XX errors within 5 minutes."
  alarm_actions       = [aws_sns_topic.nexus_alerts.arn]

  dimensions = {
    LoadBalancer = aws_lb.nexus_alb.arn_suffix
  }
}

# 2. RDS CPU Utilization Alarm (> 80% over 5 minutes)
resource "aws_cloudwatch_metric_alarm" "rds_high_cpu" {
  alarm_name          = "${var.project_name}-${var.environment}-rds-high-cpu"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "CPUUtilization"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "Triggers when RDS PostgreSQL CPU utilization exceeds 80% for 10 minutes."
  alarm_actions       = [aws_sns_topic.nexus_alerts.arn]

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.nexus_postgres.identifier
  }
}

# 3. RDS Low Free Storage Space (< 10GB remaining)
resource "aws_cloudwatch_metric_alarm" "rds_low_storage" {
  alarm_name          = "${var.project_name}-${var.environment}-rds-low-storage"
  comparison_operator = "LessThanThreshold"
  evaluation_periods  = 1
  metric_name         = "FreeStorageSpace"
  namespace           = "AWS/RDS"
  period              = 300
  statistic           = "Average"
  threshold           = 10737418240 # 10 GB in bytes
  alarm_description   = "Triggers when RDS PostgreSQL free storage drops below 10GB."
  alarm_actions       = [aws_sns_topic.nexus_alerts.arn]

  dimensions = {
    DBInstanceIdentifier = aws_db_instance.nexus_postgres.identifier
  }
}

# 4. Redis Memory Usage Alarm (> 80% of maxmemory)
resource "aws_cloudwatch_metric_alarm" "redis_high_memory" {
  alarm_name          = "${var.project_name}-${var.environment}-redis-high-memory"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "DatabaseMemoryUsagePercentage"
  namespace           = "AWS/ElastiCache"
  period              = 300
  statistic           = "Average"
  threshold           = 80
  alarm_description   = "Triggers when ElastiCache Redis memory usage exceeds 80%."
  alarm_actions       = [aws_sns_topic.nexus_alerts.arn]

  dimensions = {
    CacheClusterId = "${aws_elasticache_replication_group.nexus_redis.id}-001"
  }
}

