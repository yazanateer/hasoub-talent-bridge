# The internal load balancer (design: Edge; requirements 6.1 to 6.3).
#
# It sits in the private subnets with no internet address; CloudFront reaches it
# through the VPC origin. Each rule forwards to one Service's target group when the
# X-Hasoub-Service header, set by functions/api-router.js, names that Service.
# Anything else gets 403, and an Internal_Route path gets 404 even with a header, as do the
# ai-matching paths that only candidate-service may call (second rule below).
# The target groups live here, so the Service modules depend on this module and not
# the other way round.

locals {
  name   = "hasoub-${var.environment}"
  routes = sort(keys(var.routes))
}

resource "aws_lb" "this" {
  name                       = local.name
  internal                   = true
  load_balancer_type         = "application"
  security_groups            = [var.alb_security_group_id]
  subnets                    = var.private_subnet_ids
  drop_invalid_header_fields = true
  idle_timeout               = 60
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "Forbidden"
      status_code  = "403"
    }
  }
}

# Internal_Routes are never routed, whatever the header says (6.3).
resource "aws_lb_listener_rule" "internal" {
  listener_arn = aws_lb_listener.http.arn
  priority     = 1

  condition {
    path_pattern {
      values = ["/internal", "/internal/*"]
    }
  }

  action {
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "Not Found"
      status_code  = "404"
    }
  }
}

# ai-matching's contract with candidate-service is open on its own port and not under
# /internal, so it is refused here by path, as it is by the CloudFront Function: no other
# Service has a path of these names.
resource "aws_lb_listener_rule" "service_only" {
  listener_arn = aws_lb_listener.http.arn
  priority     = 2

  condition {
    path_pattern {
      values = ["/parse-jobs", "/parse-jobs/*", "/cv-versions/*", "/erasure-requests", "/erasure-requests/*"]
    }
  }

  action {
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "Not Found"
      status_code  = "404"
    }
  }
}

resource "aws_lb_target_group" "service" {
  for_each = var.routes

  name                 = substr("${local.name}-${each.value}", 0, 32)
  port                 = var.service_port
  protocol             = "HTTP"
  target_type          = "ip"
  vpc_id               = var.vpc_id
  deregistration_delay = 30

  health_check {
    path                = "/health/ready"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener_rule" "service" {
  for_each = var.routes

  listener_arn = aws_lb_listener.http.arn
  priority     = 10 + index(local.routes, each.key)

  condition {
    http_header {
      http_header_name = "X-Hasoub-Service"
      values           = [each.key]
    }
  }

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.service[each.key].arn
  }
}
