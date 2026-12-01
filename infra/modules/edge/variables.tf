variable "environment" {
  description = "Environment name, used in resource names (for example \"dev\")."
  type        = string
}

variable "private_subnet_ids" {
  description = "The network module's private subnets, for the internal load balancer and the VPC origin."
  type        = list(string)
}

variable "alb_security_group_id" {
  description = "The network module's load balancer security group."
  type        = string
}

variable "vpc_id" {
  description = "VPC of the target groups."
  type        = string
}

variable "service_port" {
  description = "Port every Service listens on."
  type        = number
}

variable "routes" {
  description = "Public prefix (the {service} of /api/{service}/...) => the Service's name (for example candidates => candidate). Each gets a target group the Service module registers in."
  type        = map(string)

  validation {
    condition     = alltrue([for prefix in keys(var.routes) : contains(["identity", "candidates", "jobs", "applications", "ai"], prefix)])
    error_message = "Every route must be one of the prefixes functions/api-router.js knows: identity, candidates, jobs, applications, ai."
  }
}

variable "spa_bucket_name" {
  description = "The storage module's SPA bucket."
  type        = string
}

variable "spa_bucket_arn" {
  description = "ARN of the SPA bucket."
  type        = string
}

variable "spa_bucket_regional_domain_name" {
  description = "Regional domain name of the SPA bucket."
  type        = string
}

variable "price_class" {
  description = "CloudFront price class. PriceClass_100 serves from North America and Europe edges only, the cheapest."
  type        = string
  default     = "PriceClass_100"
}
