output "service_name" {
  description = "Name of the ECS service."
  value       = aws_ecs_service.this.name
}

output "repository_url" {
  description = "ECR repository URL, for the pipeline's pushes and for this Service's Workers."
  value       = local.repository_url
}

output "repository_arn" {
  description = "ECR repository ARN, for this Service's Workers' pull permission."
  value       = local.repository_arn
}

output "task_definition_family" {
  description = "Task definition family, which the pipeline registers new revisions in and the schedules run."
  value       = aws_ecs_task_definition.this.family
}

output "task_definition_arn" {
  description = "ARN of the task definition Terraform registered."
  value       = aws_ecs_task_definition.this.arn
}

output "container_name" {
  description = "Name of the container, for command overrides (migrations, scheduled commands)."
  value       = local.container_name
}

output "execution_role_arn" {
  description = "Execution role, which the scheduler and the pipeline pass when they run a task."
  value       = aws_iam_role.execution.arn
}

output "task_role_arn" {
  description = "Task role, which the scheduler and the pipeline pass when they run a task."
  value       = aws_iam_role.task.arn
}

output "log_group_name" {
  description = "Log group of the service, for alarm descriptions."
  value       = aws_cloudwatch_log_group.this.name
}

output "target_group_arn" {
  description = "Target group for the edge module's load balancer rule. Null without a public route."
  value       = one(aws_lb_target_group.this[*].arn)
}

output "public_route" {
  description = "The public prefix the edge module routes to this target group."
  value       = var.public_route
}
