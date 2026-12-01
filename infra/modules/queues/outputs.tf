output "queue_urls" {
  description = "URL of each queue, by key: QUEUE_URL for application and ai-matching-parse, MATCH_QUEUE_URL for ai-matching-match."
  value       = { for k, q in aws_sqs_queue.this : k => q.url }
}

output "queue_arns" {
  description = "ARN of each queue, by key, for the task and Worker roles."
  value       = { for k, q in aws_sqs_queue.this : k => q.arn }
}

output "dlq_names" {
  description = "Name of each DLQ, by key, for the DLQ alarms."
  value       = { for k, q in aws_sqs_queue.dlq : k => q.name }
}

output "dlq_arns" {
  description = "ARN of each DLQ, by key."
  value       = { for k, q in aws_sqs_queue.dlq : k => q.arn }
}

output "max_receive_count" {
  description = "Receives before the DLQ; the value for QUEUE_MAX_ATTEMPTS."
  value       = var.max_receive_count
}
