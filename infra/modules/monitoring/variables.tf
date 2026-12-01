variable "environment" {
  description = "Environment name, named in every alarm (for example \"dev\")."
  type        = string
}

variable "alert_emails" {
  description = "Who is alerted (Open Question 8). Each address confirms its subscription from the email AWS sends."
  type        = list(string)

  validation {
    condition     = length(var.alert_emails) > 0
    error_message = "At least one alert address is needed."
  }
}

variable "load_balancer_arn_suffix" {
  description = "The edge module's load_balancer_arn_suffix."
  type        = string
}

variable "services" {
  description = "Each Service with a public route: its name for alarm text, its log group, and its target group's ARN suffix."
  type = map(object({
    service                 = string
    log_group_name          = string
    target_group_arn_suffix = string
  }))
}

variable "dlqs" {
  description = "Each DLQ: its queue name, the owning Service and the log group of the Worker that consumes the queue."
  type = map(object({
    queue_name     = string
    service        = string
    log_group_name = string
  }))
}

variable "db_instance_id" {
  description = "The database module's instance_id, for the backup and failure events."
  type        = string
}

variable "budget_monthly_usd" {
  description = "The monthly budget the cost alert is measured against (Open Question 1)."
  type        = number
}

variable "budget_alert_percent" {
  description = "Percent of the budget at which the cost alert fires (NFR 3.2)."
  type        = number
  default     = 80
}

variable "error_rate_percent" {
  description = "5xx share of a Service's requests that alerts when held for 10 minutes (7.2; threshold to confirm)."
  type        = number
  default     = 5
}
