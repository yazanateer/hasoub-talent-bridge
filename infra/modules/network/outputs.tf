output "vpc_id" {
  description = "ID of the VPC."
  value       = aws_vpc.this.id
}

output "public_subnet_ids" {
  description = "IDs of the two public subnets, one per availability zone."
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "IDs of the two private subnets, for the internal load balancer."
  value       = aws_subnet.private[*].id
}

output "alb_security_group_id" {
  description = "Security group of the internal load balancer (HTTP from inside the VPC only)."
  value       = aws_security_group.alb.id
}

output "task_security_group_id" {
  description = "Security group of every Service, Worker and one-off task."
  value       = aws_security_group.tasks.id
}

output "database_security_group_id" {
  description = "Security group of the database (PostgreSQL from the tasks only)."
  value       = aws_security_group.database.id
}

output "service_port" {
  description = "Port every Service listens on."
  value       = var.service_port
}

output "namespace_id" {
  description = "ID of the Cloud Map private DNS namespace."
  value       = aws_service_discovery_private_dns_namespace.this.id
}

output "namespace_name" {
  description = "Name of the Cloud Map namespace, for base URLs such as http://identity.<namespace_name>:8000."
  value       = aws_service_discovery_private_dns_namespace.this.name
}
