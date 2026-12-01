# Scheduled work (design: Scheduled work; requirement 4.6).
#
# EventBridge Scheduler calls ECS RunTask through its universal target, with the task
# definition named by family only, so each run uses the Service's latest ACTIVE
# revision: the one the pipeline registered for the current deploy. The command
# override runs `python -m app.cli <command>`, which works once under an advisory
# lock and exits 3 when another run holds it. Times are UTC.

data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_region" "current" {}

locals {
  name           = "hasoub-${var.environment}"
  task_def_arn   = "arn:${data.aws_partition.current.partition}:ecs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:task-definition"
  run_task_arn   = "arn:${data.aws_partition.current.partition}:scheduler:::aws-sdk:ecs:runTask"
  task_role_arns = distinct(flatten([for s in values(var.schedules) : [s.task_role_arn, s.execution_role_arn]]))
}

resource "aws_scheduler_schedule_group" "this" {
  name = local.name
}

# --- The role Scheduler runs the tasks with -----------------------------------------

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

data "aws_iam_policy_document" "run_tasks" {
  statement {
    sid       = "RunScheduledTasks"
    actions   = ["ecs:RunTask"]
    resources = [for s in values(var.schedules) : "${local.task_def_arn}/${s.task_definition_family}:*"]

    condition {
      test     = "ArnEquals"
      variable = "ecs:cluster"
      values   = [var.cluster_arn]
    }
  }

  statement {
    sid       = "PassTheirRoles"
    actions   = ["iam:PassRole"]
    resources = local.task_role_arns

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs-tasks.amazonaws.com"]
    }
  }

  statement {
    sid       = "TagTheTasks"
    actions   = ["ecs:TagResource"]
    resources = ["arn:${data.aws_partition.current.partition}:ecs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:task/*"]

    condition {
      test     = "StringEquals"
      variable = "ecs:CreateAction"
      values   = ["RunTask"]
    }
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "run-scheduled-tasks"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.run_tasks.json
}

# --- The schedules ------------------------------------------------------------------

resource "aws_scheduler_schedule" "this" {
  for_each = var.schedules

  name                         = each.key
  group_name                   = aws_scheduler_schedule_group.this.name
  description                  = "python -m app.cli ${each.value.command} (${each.value.task_definition_family})"
  schedule_expression          = each.value.schedule_expression
  schedule_expression_timezone = "UTC"
  state                        = "ENABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = local.run_task_arn
    role_arn = aws_iam_role.scheduler.arn

    # The RunTask request. A family without a revision is the latest ACTIVE one.
    input = jsonencode({
      Cluster         = var.cluster_arn
      TaskDefinition  = each.value.task_definition_family
      LaunchType      = "FARGATE"
      PlatformVersion = "LATEST"
      Count           = 1
      StartedBy       = "scheduler/${each.key}"
      PropagateTags   = "TASK_DEFINITION"
      NetworkConfiguration = {
        AwsvpcConfiguration = {
          Subnets        = var.subnet_ids
          SecurityGroups = [var.security_group_id]
          AssignPublicIp = "ENABLED"
        }
      }
      Overrides = {
        ContainerOverrides = [{
          Name    = each.value.container_name
          Command = ["python", "-m", "app.cli", each.value.command]
        }]
      }
    })

    # A missed run is not worth catching up: the next one comes within the hour.
    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 300
    }
  }
}
