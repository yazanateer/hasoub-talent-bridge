# The Environment's queues (design: Cloud implementations, SqsQueue; requirement 4.4,
# NFR 1.1).
#
# One standard queue per handler, each with its own DLQ:
#   application        application-service: nudge emails and placements
#   ai-matching-parse  ai-matching-service: Parse_Jobs (QUEUE_URL)
#   ai-matching-match  ai-matching-service: match tasks (MATCH_QUEUE_URL)
# A message that fails max_receive_count times moves to the DLQ, where an alarm
# (monitoring module) sees it. Queues are encrypted with SQS-managed keys.

locals {
  name = "hasoub-${var.environment}"
}

resource "aws_sqs_queue" "dlq" {
  for_each = var.queues

  name                      = "${local.name}-${each.key}-dlq"
  message_retention_seconds = var.dlq_retention_days * 86400
  sqs_managed_sse_enabled   = true

  tags = {
    Service = each.value.service
  }
}

resource "aws_sqs_queue" "this" {
  for_each = var.queues

  name                       = "${local.name}-${each.key}"
  visibility_timeout_seconds = each.value.visibility_timeout_seconds
  message_retention_seconds  = var.message_retention_days * 86400
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = var.max_receive_count
  })

  tags = {
    Service = each.value.service
  }
}

# Only its own queue may send to a DLQ.
resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  for_each = var.queues

  queue_url = aws_sqs_queue.dlq[each.key].id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.this[each.key].arn]
  })
}
