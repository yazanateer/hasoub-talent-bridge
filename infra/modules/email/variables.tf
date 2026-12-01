variable "environment" {
  description = "Environment name, used in resource names (for example \"dev\")."
  type        = string
}

variable "sender_address" {
  description = "SES_SENDER_ADDRESS: the From address of every email (Open Question 5). An address the team controls."
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.sender_address))
    error_message = "sender_address must be an email address."
  }
}

variable "verify_domain" {
  description = "Verify the sender's whole domain (Easy DKIM; the DNS records are outputs) instead of the single address (a confirmation link sent to it)."
  type        = bool
  default     = false
}
