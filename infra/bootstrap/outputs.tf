# Set these as variables of the GitHub `dev` environment (not secrets, and not
# committed: the role ARN holds the account id, requirement 1.7).

output "state_bucket_name" {
  description = "TF_STATE_BUCKET: the bucket envs/dev keeps its state in."
  value       = aws_s3_bucket.state.bucket
}

output "state_kms_key_arn" {
  description = "The key the state is encrypted with."
  value       = aws_kms_key.state.arn
}

output "github_deploy_role_arn" {
  description = "AWS_ROLE_ARN: the role the workflows assume through OIDC."
  value       = aws_iam_role.github_deploy.arn
}

output "region" {
  description = "AWS_REGION of the Environment."
  value       = var.region
}
