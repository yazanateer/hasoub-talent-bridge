variable "environment" {
  description = "Environment name, used in resource names (for example \"dev\")."
  type        = string
}

variable "password_min_length" {
  description = "Minimum password length. Must not exceed identity-service's AUTH_PASSWORD_MIN_LENGTH (12), or the pool refuses passwords identity accepted."
  type        = number
  default     = 12

  validation {
    condition     = var.password_min_length >= 8 && var.password_min_length <= 99
    error_message = "password_min_length must be 8 to 99."
  }
}
