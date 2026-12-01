variable "environment" {
  description = "Environment name, used in resource names (for example \"dev\")."
  type        = string
}

variable "subnet_ids" {
  description = "Subnets of the database subnet group (the network module's public subnets; the instance is still not publicly accessible)."
  type        = list(string)

  validation {
    condition     = length(var.subnet_ids) >= 2
    error_message = "RDS needs subnets in at least two availability zones."
  }
}

variable "security_group_id" {
  description = "The network module's database security group (PostgreSQL from the tasks only)."
  type        = string
}

variable "event_topic_arn" {
  description = "SNS topic that receives the database's backup and failure events (the monitoring module's topic)."
  type        = string
}

variable "engine_version" {
  description = "PostgreSQL major version. Minor versions are upgraded automatically."
  type        = string
  default     = "17"
}

variable "instance_class" {
  description = "Instance size (design: Database)."
  type        = string
  default     = "db.t4g.micro"
}

variable "allocated_storage_gb" {
  description = "Storage size in GB (gp3)."
  type        = number
  default     = 20
}

variable "backup_retention_days" {
  description = "Days each daily backup is kept (requirement 3.9, Open Question 11)."
  type        = number
  default     = 7

  validation {
    condition     = var.backup_retention_days >= 1 && var.backup_retention_days <= 35
    error_message = "backup_retention_days must be 1 to 35; 0 would turn backups off."
  }
}

variable "backup_window" {
  description = "Daily backup window, UTC."
  type        = string
  default     = "01:00-02:00"
}

variable "maintenance_window" {
  description = "Weekly maintenance window, UTC. Must not overlap the backup window."
  type        = string
  default     = "sun:03:00-sun:04:00"
}

variable "master_username" {
  description = "Master user, used only by a Platform_Maintainer to run db-bootstrap.sql. Its password is created and kept by RDS in Secrets Manager."
  type        = string
  default     = "hasoub_admin"
}

variable "kms_key_arn" {
  description = "KMS key for storage and the master secret. Null uses the AWS-managed keys."
  type        = string
  default     = null
}
