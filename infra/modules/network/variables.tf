variable "environment" {
  description = "Environment name, used in resource names and the private DNS namespace (for example \"dev\")."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,15}$", var.environment))
    error_message = "environment must be lowercase letters, digits or hyphens, 2 to 16 characters."
  }
}

variable "cidr_block" {
  description = "IPv4 range of the VPC. Each of the four subnets (two public, two private) takes one /20 of it."
  type        = string
  default     = "10.20.0.0/16"

  validation {
    condition     = try(cidrhost(var.cidr_block, 0) != "" && tonumber(split("/", var.cidr_block)[1]) <= 18, false)
    error_message = "cidr_block must be an IPv4 CIDR of /18 or larger."
  }
}

variable "service_port" {
  description = "Port every Service container listens on (uvicorn in each Dockerfile)."
  type        = number
  default     = 8000
}
