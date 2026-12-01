# Alerts (design: Monitoring and error tracking; requirements 7.1, 7.2, 7.5, 7.6,
# 3.12, NFR 3.2).
#
# One SNS topic with an email subscription per address. It receives:
#   - a Service's healthy target count below 1 for 3 minutes (7.2);
#   - a Service's 5xx share above error_rate_percent for 10 minutes (7.2);
#   - any message on a DLQ (4.4);
#   - the database's backup and failure events, except the daily "backup started"
#     and "backup finished" notices (3.12);
#   - the AWS Budgets alert at budget_alert_percent (NFR 3.2).
# The Public_Origin's Route 53 health check alarm lives in us-east-1, where Route 53
# publishes its metrics (envs/dev/uptime.tf). Each alarm names the Environment and
# the Service and links to the log group (7.6). Alerts carry names and counts only.

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

locals {
  name   = "hasoub-${var.environment}"
  region = data.aws_region.current.region

  log_link = "https://${local.region}.console.aws.amazon.com/cloudwatch/home?region=${local.region}#logsV2:log-groups/log-group/"
}

resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  for_each = toset(var.alert_emails)

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = each.value
}

# Who may publish: the account itself, and CloudWatch, EventBridge and Budgets on
# behalf of this account only.
data "aws_iam_policy_document" "alerts" {
  statement {
    sid       = "AccountManages"
    actions   = ["SNS:GetTopicAttributes", "SNS:SetTopicAttributes", "SNS:Subscribe", "SNS:Publish", "SNS:ListSubscriptionsByTopic", "SNS:DeleteTopic"]
    resources = [aws_sns_topic.alerts.arn]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }

  statement {
    sid       = "ServicesPublish"
    actions   = ["SNS:Publish"]
    resources = [aws_sns_topic.alerts.arn]

    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com", "events.amazonaws.com", "budgets.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_sns_topic_policy" "alerts" {
  arn    = aws_sns_topic.alerts.arn
  policy = data.aws_iam_policy_document.alerts.json
}

# --- Services ---------------------------------------------------------------------

resource "aws_cloudwatch_metric_alarm" "unhealthy" {
  for_each = var.services

  alarm_name          = "${local.name}-${each.key}-no-healthy-task"
  alarm_description   = "${var.environment} / ${each.value.service}: no task has passed /health/ready for 3 minutes. Logs: ${local.log_link}${replace(each.value.log_group_name, "/", "$252F")}"
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 3
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  dimensions = {
    LoadBalancer = var.load_balancer_arn_suffix
    TargetGroup  = each.value.target_group_arn_suffix
  }
}

resource "aws_cloudwatch_metric_alarm" "errors" {
  for_each = var.services

  alarm_name          = "${local.name}-${each.key}-5xx-rate"
  alarm_description   = "${var.environment} / ${each.value.service}: more than ${var.error_rate_percent}% of requests answered 5xx for 10 minutes. Logs: ${local.log_link}${replace(each.value.log_group_name, "/", "$252F")}"
  evaluation_periods  = 2
  comparison_operator = "GreaterThanThreshold"
  threshold           = var.error_rate_percent
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  metric_query {
    id          = "rate"
    expression  = "IF(requests > 0, 100 * errors / requests, 0)"
    label       = "5xx percent"
    return_data = true
  }

  metric_query {
    id = "errors"

    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HTTPCode_Target_5XX_Count"
      stat        = "Sum"
      period      = 300

      dimensions = {
        LoadBalancer = var.load_balancer_arn_suffix
        TargetGroup  = each.value.target_group_arn_suffix
      }
    }
  }

  metric_query {
    id = "requests"

    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "RequestCount"
      stat        = "Sum"
      period      = 300

      dimensions = {
        LoadBalancer = var.load_balancer_arn_suffix
        TargetGroup  = each.value.target_group_arn_suffix
      }
    }
  }
}

# --- Queues -----------------------------------------------------------------------

resource "aws_cloudwatch_metric_alarm" "dlq" {
  for_each = var.dlqs

  alarm_name          = "${local.name}-${each.key}-dlq"
  alarm_description   = "${var.environment} / ${each.value.service}: a message failed every attempt and is on ${each.value.queue_name}. Logs: ${local.log_link}${replace(each.value.log_group_name, "/", "$252F")}"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  comparison_operator = "GreaterThanThreshold"
  threshold           = 0
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]

  dimensions = {
    QueueName = each.value.queue_name
  }
}

# --- Database ---------------------------------------------------------------------

# Backup events other than the daily start and finish notices (RDS-EVENT-0001,
# RDS-EVENT-0002), and every failure event, of this instance (3.12).
resource "aws_cloudwatch_event_rule" "database" {
  name        = "${local.name}-database-events"
  description = "${var.environment} database: backup problems and failures"

  event_pattern = jsonencode({
    source        = ["aws.rds"]
    "detail-type" = ["RDS DB Instance Event"]
    detail = {
      SourceIdentifier = [var.db_instance_id]
      "$or" = [
        { EventCategories = ["backup"], EventID = [{ "anything-but" = ["RDS-EVENT-0001", "RDS-EVENT-0002"] }] },
        { EventCategories = ["failure"] },
      ]
    }
  })
}

resource "aws_cloudwatch_event_target" "database" {
  rule = aws_cloudwatch_event_rule.database.name
  arn  = aws_sns_topic.alerts.arn

  input_transformer {
    input_paths = {
      id      = "$.detail.EventID"
      message = "$.detail.Message"
    }
    input_template = "\"${var.environment} / database ${var.db_instance_id}: <id> <message>\""
  }
}

# --- Cost ---------------------------------------------------------------------------

# The whole account's monthly cost; the Environment is meant to be the account's
# only workload. Filtering by the Environment tag needs the tag activated as a cost
# allocation tag first, by hand in the billing console.
resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_monthly_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator       = "GREATER_THAN"
    threshold                 = var.budget_alert_percent
    threshold_type            = "PERCENTAGE"
    notification_type         = "ACTUAL"
    subscriber_sns_topic_arns = [aws_sns_topic.alerts.arn]
  }
}
