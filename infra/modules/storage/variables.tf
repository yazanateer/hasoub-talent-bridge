variable "environment" {
  description = "Environment name, used in bucket names (for example \"dev\")."
  type        = string
}

variable "spa_noncurrent_version_days" {
  description = "Days an earlier SPA build is kept after a deploy replaces it, for a quick rollback."
  type        = number
  default     = 30
}
