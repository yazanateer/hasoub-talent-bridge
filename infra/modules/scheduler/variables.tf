variable "environment" {
  description = "Environment name, used in resource names (for example \"dev\")."
  type        = string
}

variable "cluster_arn" {
  description = "ECS cluster the one-off tasks run in."
  type        = string
}

variable "subnet_ids" {
  description = "Subnets of the one-off tasks (the network module's public subnets)."
  type        = list(string)
}

variable "security_group_id" {
  description = "The network module's task security group."
  type        = string
}

variable "schedules" {
  description = "Scheduled commands, by name. Each runs `python -m app.cli <command>` as a one-off task of the Service's latest task definition."
  type = map(object({
    command                = string
    schedule_expression    = string
    task_definition_family = string
    container_name         = string
    task_role_arn          = string
    execution_role_arn     = string
  }))
}
