# ==============================================================================
# NEXUS — AWS ECS Fargate Cluster, Task Definitions & Services
# ==============================================================================

# ECR Repositories
resource "aws_ecr_repository" "backend" {
  name                 = "${var.project_name}-backend"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Name = "${var.project_name}-backend-ecr"
  }
}

resource "aws_ecr_repository" "frontend" {
  name                 = "${var.project_name}-frontend"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Name = "${var.project_name}-frontend-ecr"
  }
}

# ECS Fargate Cluster
resource "aws_ecs_cluster" "nexus_cluster" {
  name = "${var.project_name}-${var.environment}-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-cluster"
  }
}

# --- Task Definition 1: Backend API Service ---
resource "aws_ecs_task_definition" "backend_api" {
  family                   = "${var.project_name}-${var.environment}-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.api_cpu
  memory                   = var.api_memory
  execution_role_arn       = aws_iam_role.ecs_execution_role.arn
  task_role_arn            = aws_iam_role.ecs_task_role.arn

  container_definitions = jsonencode([
    {
      name      = "nexus-api"
      image     = "${aws_ecr_repository.backend.repository_url}:${var.backend_image_tag}"
      essential = true

      portMappings = [
        {
          containerPort = 8000
          hostPort      = 8000
          protocol      = "tcp"
        }
      ]

      environment = [
        { name = "APP_ENV", value = "production" },
        { name = "DEBUG", value = "false" },
        { name = "LOG_LEVEL", value = "INFO" },
        { name = "BACKEND_HOST", value = "0.0.0.0" },
        { name = "BACKEND_PORT", value = "8000" },
        { name = "CONTINUOUS_SCHEDULER_AUTOSTART", value = "false" }, # Dedicated worker handles scheduler
        { name = "CONTINUOUS_SCHEDULER_ENABLED", value = "false" },
        { name = "WEB_CONCURRENCY", value = "2" }
      ]

      secrets = [
        {
          name      = "SECRET_KEY"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:SECRET_KEY::"
        },
        {
          name      = "AUTH_JWT_SECRET"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:AUTH_JWT_SECRET::"
        },
        {
          name      = "METRICS_AUTH_TOKEN"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:METRICS_AUTH_TOKEN::"
        },
        {
          name      = "DATABASE_URL"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:DATABASE_URL::"
        },
        {
          name      = "REDIS_URL"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:REDIS_URL::"
        },
        {
          name      = "NEXUS_KMS_PROVIDER"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:NEXUS_KMS_PROVIDER::"
        },
        {
          name      = "AWS_KMS_KEY_ARN"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:AWS_KMS_KEY_ARN::"
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ecs_api.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "api"
        }
      }

      healthCheck = {
        command     = ["CMD-SHELL", "curl -f http://localhost:8000/api/health/live || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 15
      }
    }
  ])

  tags = {
    Name = "${var.project_name}-${var.environment}-api-task"
  }
}

# --- Task Definition 2: Dedicated Background Scheduler Worker ---
resource "aws_ecs_task_definition" "scheduler_worker" {
  family                   = "${var.project_name}-${var.environment}-scheduler"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.scheduler_cpu
  memory                   = var.scheduler_memory
  execution_role_arn       = aws_iam_role.ecs_execution_role.arn
  task_role_arn            = aws_iam_role.ecs_task_role.arn

  container_definitions = jsonencode([
    {
      name      = "nexus-scheduler"
      image     = "${aws_ecr_repository.backend.repository_url}:${var.backend_image_tag}"
      essential = true
      command   = ["python", "-m", "app.scheduler_runner"]

      environment = [
        { name = "APP_ENV", value = "production" },
        { name = "DEBUG", value = "false" },
        { name = "LOG_LEVEL", value = "INFO" },
        { name = "CONTINUOUS_SCHEDULER_ENABLED", value = "true" },
        { name = "CONTINUOUS_SCHEDULER_AUTOSTART", value = "true" },
        { name = "CONTINUOUS_SCHEDULER_INTERVAL_SECONDS", value = "60" }
      ]

      secrets = [
        {
          name      = "SECRET_KEY"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:SECRET_KEY::"
        },
        {
          name      = "AUTH_JWT_SECRET"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:AUTH_JWT_SECRET::"
        },
        {
          name      = "DATABASE_URL"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:DATABASE_URL::"
        },
        {
          name      = "REDIS_URL"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:REDIS_URL::"
        },
        {
          name      = "NEXUS_KMS_PROVIDER"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:NEXUS_KMS_PROVIDER::"
        },
        {
          name      = "AWS_KMS_KEY_ARN"
          valueFrom = "${aws_secretsmanager_secret.nexus_production_secrets.arn}:AWS_KMS_KEY_ARN::"
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ecs_scheduler.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "scheduler"
        }
      }

      healthCheck = {
        command     = ["CMD", "python", "-m", "app.scheduler_health"]
        interval    = 30
        timeout     = 10
        retries     = 3
        startPeriod = 20
      }
    }
  ])

  tags = {
    Name = "${var.project_name}-${var.environment}-scheduler-task"
  }
}

# --- Task Definition 3: Frontend Web SPA ---
resource "aws_ecs_task_definition" "frontend_web" {
  family                   = "${var.project_name}-${var.environment}-web"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.ecs_execution_role.arn
  task_role_arn            = aws_iam_role.ecs_task_role.arn

  container_definitions = jsonencode([
    {
      name      = "nexus-web"
      image     = "${aws_ecr_repository.frontend.repository_url}:${var.frontend_image_tag}"
      essential = true

      portMappings = [
        {
          containerPort = 3000
          hostPort      = 3000
          protocol      = "tcp"
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ecs_web.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "web"
        }
      }

      healthCheck = {
        command     = ["CMD-SHELL", "wget -qO- http://localhost:3000/nginx-health || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 5
      }
    }
  ])

  tags = {
    Name = "${var.project_name}-${var.environment}-web-task"
  }
}

# ==============================================================================
# ECS Services
# ==============================================================================

# 1. API Service (Load balanced across 2 tasks)
resource "aws_ecs_service" "api" {
  name            = "${var.project_name}-${var.environment}-api-service"
  cluster         = aws_ecs_cluster.nexus_cluster.id
  task_definition = aws_ecs_task_definition.backend_api.arn
  desired_count   = var.api_desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "nexus-api"
    container_port   = 8000
  }

  deployment_controller {
    type = "ECS"
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-api-service"
  }
}

# 2. Dedicated Scheduler Worker Service (Single instance for concurrency safety)
resource "aws_ecs_service" "scheduler" {
  name            = "${var.project_name}-${var.environment}-scheduler-service"
  cluster         = aws_ecs_cluster.nexus_cluster.id
  task_definition = aws_ecs_task_definition.scheduler_worker.arn
  desired_count   = 1 # Strict single instance for deterministic scheduled ticks
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = false
  }

  deployment_controller {
    type = "ECS"
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-scheduler-service"
  }
}

# 3. Frontend Web Service
resource "aws_ecs_service" "frontend" {
  name            = "${var.project_name}-${var.environment}-web-service"
  cluster         = aws_ecs_cluster.nexus_cluster.id
  task_definition = aws_ecs_task_definition.frontend_web.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.frontend.arn
    container_name   = "nexus-web"
    container_port   = 3000
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-web-service"
  }
}

