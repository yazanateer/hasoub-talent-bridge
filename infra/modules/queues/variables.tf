variable "environment" {
  description = "Environment name, used in queue names (for example \"dev\")."
  type        = string
}

variable "max_receive_count" {
  description = "Receives before a message moves to its DLQ. Must equal the Services' QUEUE_MAX_ATTEMPTS (default 5)."
  type        = number
  default     = 5

  validation {
    condition     = var.max_receive_count >= 1 && var.max_receive_count <= 1000
    error_message = "max_receive_count must be 1 to 1000."
  }
}

variable "queues" {
  description = <<-EOT
    The queues, keyed by a short name used in the queue's name. Each has its own DLQ.
    visibility_timeout_seconds must be longer than the slowest handler of that queue.
  EOT
  type = map(object({
    service                    = string
    visibility_timeout_seconds = number
  }))

  default = {
    application = {
      service                    = "application-service"
      visibility_timeout_seconds = 300
    }
    ai-matching-parse = {
      service                    = "ai-matching-service"
      visibility_timeout_seconds = 300
    }
    ai-matching-match = {
      service                    = "ai-matching-service"
      visibility_timeout_seconds = 300
    }
  }

  validation {
    condition = alltrue([
      for q in values(var.queues) : q.visibility_timeout_seconds >= 30 && q.visibility_timeout_seconds <= 43200
    ])
    error_message = "visibility_timeout_seconds must be 30 to 43200."
  }
}

variable "message_retention_days" {
  description = "Days a message stays on a queue before it is dropped."
  type        = number
  default     = 4
}

variable "dlq_retention_days" {
  description = "Days a failed message stays on a DLQ for inspection (14 is the SQS maximum)."
  type        = number
  default     = 14
}
