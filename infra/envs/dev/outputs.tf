output "ecr_repositories" {
  description = "ECR repository URL of each Service, for the pipeline."
  value       = { for k, s in module.service : k => s.repository_url }
}

output "parameter_names" {
  description = "Every SSM parameter a Platform_Maintainer fills in with aws ssm put-parameter."
  value       = module.secrets.parameter_names
}
