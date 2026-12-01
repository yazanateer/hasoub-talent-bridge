output "instance_id" {
  description = "Identifier of the database instance."
  value       = aws_db_instance.this.identifier
}

output "address" {
  description = "Private DNS name of the database, for each Service's DATABASE_URL."
  value       = aws_db_instance.this.address
}

output "port" {
  description = "PostgreSQL port."
  value       = aws_db_instance.this.port
}

output "master_username" {
  description = "Master user for db-bootstrap.sql."
  value       = aws_db_instance.this.username
}

output "master_secret_arn" {
  description = "ARN of the Secrets Manager secret RDS keeps the master password in. The ARN only; the value never passes through Terraform."
  value       = aws_db_instance.this.master_user_secret[0].secret_arn
}
