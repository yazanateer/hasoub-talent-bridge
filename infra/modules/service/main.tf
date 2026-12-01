# One ECS service: a Service, or a Worker running its Service's image with another
# command (design: Service runtime; requirements 2.3, 2.4, 2.7, 4.7, 5.2, 5.7, 7.1,
# NFR 1.4, NFR 2.1).
#
# A Service registers in the Cloud Map namespace for internal calls and, with a
# public_route, in a target group checked on /health/ready. A Worker has neither: it
# serves no HTTP, so ECS replaces it when its process exits.
#
# Terraform registers the first task definition; each deploy registers its own
# revision with the commit SHA and updates the service (design: Pipeline), so the
# service ignores later task definition and desired count changes.

data "aws_region" "current" {}

locals {
  full_name      = "hasoub-${var.environment}-${var.name}"
  is_service     = var.port != null
  repository_url = var.create_repository ? aws_ecr_repository.this[0].repository_url : var.repository_url
  repository_arn = var.create_repository ? aws_ecr_repository.this[0].arn : var.repository_arn
  container_name = var.name
}

# --- Image repository -------------------------------------------------------------

resource "aws_ecr_repository" "this" {
  count = var.create_repository ? 1 : 0

  name                 = "hasoub-${var.environment}/${var.name}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }

  tags = {
    Service = var.service
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  count = var.create_repository ? 1 : 0

  repository = aws_ecr_repository.this[0].name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 30 images, for rollback"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 30
      }
      action = { type = "expire" }
    }]
  })
}

# --- Logs -------------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "this" {
  name              = "/hasoub/${var.environment}/${var.name}"
  retention_in_days = var.log_retention_days

  tags = {
    Service = var.service
  }
}

# --- Roles ------------------------------------------------------------------------

data "aws_iam_policy_document" "assume_ecs_tasks" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Execution role: what ECS itself needs to start the task.
resource "aws_iam_role" "execution" {
  name               = "${local.full_name}-execution"
  assume_role_policy = data.aws_iam_policy_document.assume_ecs_tasks.json

  tags = {
    Service = var.service
  }
}

data "aws_iam_policy_document" "execution" {
  statement {
    sid       = "EcrToken"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid       = "PullOwnImage"
    actions   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = [local.repository_arn]
  }

  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.this.arn}:*"]
  }

  # Only this Service's parameters and the shared keys it uses (5.2).
  dynamic "statement" {
    for_each = length(var.secrets) > 0 ? [1] : []

    content {
      sid       = "ReadOwnSecrets"
      actions   = ["ssm:GetParameters"]
      resources = sort(distinct(values(var.secrets)))
    }
  }

  dynamic "statement" {
    for_each = length(var.secrets) > 0 ? [1] : []

    content {
      sid       = "DecryptOwnSecrets"
      actions   = ["kms:Decrypt"]
      resources = [var.secrets_kms_key_arn]

      condition {
        test     = "StringEquals"
        variable = "kms:ViaService"
        values   = ["ssm.${data.aws_region.current.region}.amazonaws.com"]
      }
    }
  }
}

resource "aws_iam_role_policy" "execution" {
  name   = "start-task"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution.json
}

# Task role: what the Service's own code may call.
resource "aws_iam_role" "task" {
  name               = "${local.full_name}-task"
  assume_role_policy = data.aws_iam_policy_document.assume_ecs_tasks.json

  tags = {
    Service = var.service
  }
}

data "aws_iam_policy_document" "task" {
  # ECS Exec through Session Manager, the Platform_Maintainer's access path (NFR 1.4).
  statement {
    sid = "EcsExec"
    actions = [
      "ssmmessages:CreateControlChannel",
      "ssmmessages:CreateDataChannel",
      "ssmmessages:OpenControlChannel",
      "ssmmessages:OpenDataChannel",
    ]
    resources = ["*"]
  }

  dynamic "statement" {
    for_each = var.iam_statements

    content {
      sid       = statement.value.sid
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_iam_role_policy" "task" {
  name   = "service"
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

# --- Task definition --------------------------------------------------------------

resource "aws_ecs_task_definition" "this" {
  family                   = local.full_name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([
    merge(
      {
        name      = local.container_name
        image     = "${local.repository_url}:${var.image_tag}"
        essential = true

        environment = [for k in sort(keys(var.environment_variables)) : { name = k, value = var.environment_variables[k] }]
        secrets     = [for k in sort(keys(var.secrets)) : { name = k, valueFrom = var.secrets[k] }]

        portMappings = local.is_service ? [{ containerPort = var.port, protocol = "tcp" }] : []

        # Lets ECS Exec sessions and the container's own signals behave.
        linuxParameters = { initProcessEnabled = true }

        logConfiguration = {
          logDriver = "awslogs"
          options = {
            awslogs-group         = aws_cloudwatch_log_group.this.name
            awslogs-region        = data.aws_region.current.region
            awslogs-stream-prefix = var.name
          }
        }
      },
      # Only a Worker overrides the image's command.
      { for key, value in { command = var.command } : key => value if value != null },
    )
  ])

  tags = {
    Service = var.service
  }
}

# --- Registration -----------------------------------------------------------------

resource "aws_service_discovery_service" "this" {
  count = var.namespace_id == null ? 0 : 1

  name = var.name

  dns_config {
    namespace_id   = var.namespace_id
    routing_policy = "MULTIVALUE"

    dns_records {
      type = "A"
      ttl  = 10
    }
  }

  health_check_custom_config {}

  tags = {
    Service = var.service
  }
}

resource "aws_lb_target_group" "this" {
  count = var.public_route == null ? 0 : 1

  name                 = substr("hasoub-${var.environment}-${var.name}", 0, 32)
  port                 = var.port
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

  tags = {
    Service = var.service
  }
}

# --- Service ----------------------------------------------------------------------

resource "aws_ecs_service" "this" {
  name                   = local.full_name
  cluster                = var.cluster_arn
  task_definition        = aws_ecs_task_definition.this.arn
  desired_count          = var.desired_count
  launch_type            = "FARGATE"
  platform_version       = "LATEST"
  enable_execute_command = true
  propagate_tags         = "SERVICE"

  # A new task must become ready, or ECS rolls back to the previous task definition
  # (2.4, 2.7, NFR 2.1).
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  health_check_grace_period_seconds  = var.public_route == null ? null : var.health_check_grace_seconds

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  # Public IP for AWS APIs, Bedrock, Sentry and Google without a NAT gateway; the
  # security group still accepts nothing from the internet (network module).
  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = [var.security_group_id]
    assign_public_ip = true
  }

  dynamic "load_balancer" {
    for_each = aws_lb_target_group.this

    content {
      target_group_arn = load_balancer.value.arn
      container_name   = local.container_name
      container_port   = var.port
    }
  }

  dynamic "service_registries" {
    for_each = aws_service_discovery_service.this

    content {
      registry_arn = service_registries.value.arn
    }
  }

  tags = {
    Service = var.service
  }

  lifecycle {
    ignore_changes = [task_definition, desired_count]
  }
}
