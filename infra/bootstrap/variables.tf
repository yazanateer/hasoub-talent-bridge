variable "region" {
  description = "AWS region of the Environment (design Open Question 2)."
  type        = string
}

variable "environment" {
  description = "Environment name, used in resource names and tags."
  type        = string
  default     = "dev"
}

variable "github_repository" {
  description = "The only repository whose workflows may assume the deploy role, as owner/name."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "github_repository must be owner/name, for example yazanateer/hasoub-talent-bridge."
  }
}

variable "github_branch" {
  description = "The branch whose workflow runs may assume the deploy role."
  type        = string
  default     = "main"
}

variable "github_environment" {
  description = "The GitHub environment (with its manual approval) whose jobs may assume the deploy role."
  type        = string
  default     = "dev"
}

variable "state_bucket_name" {
  description = "Globally unique name of the Terraform state bucket. An input, never committed (requirement 1.7)."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.state_bucket_name))
    error_message = "state_bucket_name must be a valid S3 bucket name: 3 to 63 lowercase letters, digits, dots and hyphens."
  }
}

variable "state_noncurrent_version_days" {
  description = "Days an earlier state version is kept so it can be recovered (requirement 1.5)."
  type        = number
  default     = 90
}

variable "create_github_oidc_provider" {
  description = "Create the account's GitHub OIDC provider. Set to false when the account already has one; there can be only one per account."
  type        = bool
  default     = true
}
