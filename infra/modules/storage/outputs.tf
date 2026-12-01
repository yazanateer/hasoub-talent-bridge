output "cv_bucket_name" {
  description = "Name of the CV bucket, for candidate-service's OBJECT_STORE_BUCKET."
  value       = aws_s3_bucket.cv.id
}

output "cv_bucket_arn" {
  description = "ARN of the CV bucket, for candidate-service's task role."
  value       = aws_s3_bucket.cv.arn
}

output "spa_bucket_name" {
  description = "Name of the SPA bucket, for the frontend deploy."
  value       = aws_s3_bucket.spa.id
}

output "spa_bucket_arn" {
  description = "ARN of the SPA bucket, for the edge module's bucket policy and the deploy role."
  value       = aws_s3_bucket.spa.arn
}

output "spa_bucket_regional_domain_name" {
  description = "Regional domain name of the SPA bucket, CloudFront's origin."
  value       = aws_s3_bucket.spa.bucket_regional_domain_name
}
