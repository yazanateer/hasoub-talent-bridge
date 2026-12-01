output "user_pool_id" {
  description = "COGNITO_USER_POOL_ID for identity-service."
  value       = aws_cognito_user_pool.this.id
}

output "user_pool_arn" {
  description = "ARN of the pool, for identity-service's task role (the admin calls on this pool only)."
  value       = aws_cognito_user_pool.this.arn
}

output "client_id" {
  description = "COGNITO_CLIENT_ID for identity-service. The client has no secret."
  value       = aws_cognito_user_pool_client.identity.id
}

output "group_names" {
  description = "The three role groups."
  value       = sort(keys(aws_cognito_user_group.role))
}
