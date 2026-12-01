variable "environment" {
  description = "Environment name, used in resource names (for example \"dev\")."
  type        = string
}

variable "name" {
  description = "Name of this ECS service, and its Cloud Map name for a Service (for example \"candidate\" or \"ai-matching-worker\")."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,30}$", var.name))
    error_message = "name must be lowercase letters, digits or hyphens."
  }
}

variable "service" {
  description = "The owning Service, for the Service tag (for example \"ai-matching-service\")."
  type        = string
}

variable "cluster_arn" {
  description = "ECS cluster the service runs in."
  type        = string
}

variable "create_repository" {
  description = "Create this Service's ECR repository. False for a Worker, which runs its Service's image."
  type        = bool
  default     = true
}

variable "repository_url" {
  description = "ECR repository URL when create_repository is false (the Service module's repository_url output)."
  type        = string
  default     = null
}

variable "repository_arn" {
  description = "ECR repository ARN when create_repository is false (the Service module's repository_arn output)."
  type        = string
  default     = null
}

variable "image_tag" {
  description = "Image tag of the task definition Terraform registers. Deploys register their own revisions with the commit SHA (design: Pipeline), so Terraform ignores later task definition changes."
  type        = string
  default     = "bootstrap"
}

variable "command" {
  description = "Container command, for a Worker (for example [\"python\", \"-m\", \"app.worker\"]). Null runs the image's uvicorn command."
  type        = list(string)
  default     = null
}

variable "cpu" {
  description = "Task CPU units (256 = 0.25 vCPU)."
  type        = number
  default     = 256
}

variable "memory" {
  description = "Task memory in MiB."
  type        = number
  default     = 512
}

variable "port" {
  description = "Container port of a Service. Null for a Worker, which listens on nothing."
  type        = number
  default     = null
}

variable "environment_variables" {
  description = "Non-secret settings and Switch values."
  type        = map(string)
  default     = {}
}

variable "secrets" {
  description = "Environment variable name => SSM parameter ARN (the secrets module's service_secrets output). The execution role may read these and nothing else."
  type        = map(string)
  default     = {}
}

variable "secrets_kms_key_arn" {
  description = "KMS key the parameters are encrypted with (the secrets module's kms_key_arn)."
  type        = string
}

variable "iam_statements" {
  description = "The task role's permissions, least privilege (requirement 5.7). ECS Exec's own permissions are added by the module."
  type = list(object({
    sid       = string
    actions   = list(string)
    resources = list(string)
  }))
  default = []
}

variable "subnet_ids" {
  description = "Subnets the tasks run in (the network module's public subnets)."
  type        = list(string)
}

variable "security_group_id" {
  description = "The network module's task security group."
  type        = string
}

variable "register_in_namespace" {
  description = "Whether to register in the Cloud Map namespace so other services can reach this one by name. True for a Service, false for a Worker."
  type        = bool
  default     = false
}

variable "namespace_id" {
  description = "Cloud Map namespace a Service registers in. Required when register_in_namespace is true; null for a Worker."
  type        = string
  default     = null
}

variable "target_group_arn" {
  description = "The edge module's target group for this Service's public route. Null for a Worker or a Service with no public route."
  type        = string
  default     = null
}

variable "desired_count" {
  description = "Tasks to run. Terraform sets it at creation only; env-stop and env-start change it later."
  type        = number
  default     = 1
}

variable "log_retention_days" {
  description = "Days the log group keeps the service's logs (Open Question 11)."
  type        = number
  default     = 30
}

variable "health_check_grace_seconds" {
  description = "Seconds a new Service task has to pass /health/ready before the load balancer's checks count."
  type        = number
  default     = 120
}
