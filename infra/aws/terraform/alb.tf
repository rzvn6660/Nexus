# ==============================================================================
# NEXUS — AWS Application Load Balancer & Ingress Configuration
# ==============================================================================

# Application Load Balancer in Public Subnets
resource "aws_lb" "nexus_alb" {
  name               = "${var.project_name}-${var.environment}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id

  enable_deletion_protection = true # Protect against accidental deletion
  drop_invalid_header_fields = true # OWASP security hardening

  tags = {
    Name = "${var.project_name}-${var.environment}-alb"
  }
}

# --- Target Group for Backend API ---
resource "aws_lb_target_group" "api" {
  name        = "${var.project_name}-${var.environment}-api-tg"
  port        = 8000
  protocol    = "HTTP"
  vpc_id      = aws_vpc.nexus_vpc.id
  target_type = "ip"

  health_check {
    enabled             = true
    path                = "/api/health/ready"
    protocol            = "HTTP"
    port                = "8000"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
    matcher             = "200"
  }

  deregistration_delay = 30

  tags = {
    Name = "${var.project_name}-${var.environment}-api-tg"
  }
}

# --- Target Group for Frontend SPA ---
resource "aws_lb_target_group" "frontend" {
  name        = "${var.project_name}-${var.environment}-web-tg"
  port        = 3000
  protocol    = "HTTP"
  vpc_id      = aws_vpc.nexus_vpc.id
  target_type = "ip"

  health_check {
    enabled             = true
    path                = "/nginx-health"
    protocol            = "HTTP"
    port                = "3000"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
    matcher             = "200"
  }

  deregistration_delay = 15

  tags = {
    Name = "${var.project_name}-${var.environment}-web-tg"
  }
}

# --- HTTP Port 80 Listener (Always Redirects to HTTPS Port 443) ---
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.nexus_alb.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type = "redirect"

    redirect {
      port        = "443"
      protocol    = "HTTPS"
      status_code = "HTTP_301"
    }
  }
}

# --- HTTPS Port 443 Listener ---
resource "aws_lb_listener" "https" {
  count             = var.acm_certificate_arn != "" ? 1 : 0
  load_balancer_arn = aws_lb.nexus_alb.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.acm_certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.frontend.arn
  }
}

# --- Routing Rule: Forward /api/* and /openapi.json to Backend API ---
resource "aws_lb_listener_rule" "api_routing" {
  count        = var.acm_certificate_arn != "" ? 1 : 0
  listener_arn = aws_lb_listener.https[0].arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }

  condition {
    path_pattern {
      values = ["/api/*", "/docs", "/redoc", "/openapi.json"]
    }
  }
}

