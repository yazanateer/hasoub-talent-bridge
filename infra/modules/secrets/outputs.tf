output "kms_key_arn" {
  description = "ARN of the key the parameters are encrypted with; each task execution role may decrypt with it."
  value       = aws_kms_key.this.arn
}

output "service_secrets" {
  description = "For each Service, the environment variable name and the parameter ARN it is read from: the task definition's secrets block, and the only parameters its execution role may read (5.2)."
  value = {
    for service, settings in local.own : service => merge(
      { for setting in settings : setting => aws_ssm_parameter.this["${local.prefix}/${service}/${setting}"].arn },
      { for env_name, key in local.uses_shared[service] : env_name => aws_ssm_parameter.this["${local.prefix}/shared/${key}"].arn },
    )
  }
}

output "parameter_names" {
  description = "Every parameter path, for the documented put-parameter steps."
  value       = sort(keys(aws_ssm_parameter.this))
}
