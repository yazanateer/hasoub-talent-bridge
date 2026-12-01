# The Environment's database (design: Database; requirements 3.5 to 3.9, 3.12).
#
# One PostgreSQL 17 instance. The five Service databases and roles are not created
# here but by infra/scripts/db-bootstrap.sql, run once by a Platform_Maintainer, so no
# Service password ever enters the Terraform state.

locals {
  name = "hasoub-${var.environment}"
}

resource "aws_db_subnet_group" "this" {
  name        = local.name
  description = "Subnets of the ${var.environment} database"
  subnet_ids  = var.subnet_ids
}

resource "aws_db_parameter_group" "this" {
  name        = "${local.name}-postgres${var.engine_version}"
  family      = "postgres${var.engine_version}"
  description = "PostgreSQL settings of the ${var.environment} database"

  # Unencrypted connections are refused (requirement 3.7).
  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_db_instance" "this" {
  identifier     = local.name
  engine         = "postgres"
  engine_version = var.engine_version
  instance_class = var.instance_class

  # Encrypted at rest (3.6), not public (3.5), backed up daily (3.8, 3.9).
  allocated_storage = var.allocated_storage_gb
  storage_type      = "gp3"
  storage_encrypted = true
  kms_key_id        = var.kms_key_arn

  username                      = var.master_username
  manage_master_user_password   = true
  master_user_secret_kms_key_id = var.kms_key_arn

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [var.security_group_id]
  publicly_accessible    = false
  parameter_group_name   = aws_db_parameter_group.this.name
  ca_cert_identifier     = "rds-ca-rsa2048-g1"
  multi_az               = false

  backup_retention_period = var.backup_retention_days
  backup_window           = var.backup_window
  maintenance_window      = var.maintenance_window
  copy_tags_to_snapshot   = true

  auto_minor_version_upgrade  = true
  allow_major_version_upgrade = false
  apply_immediately           = false

  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${local.name}-final"
}

# Backup and failure events to the monitoring topic (requirement 3.12).
resource "aws_db_event_subscription" "this" {
  name             = "${local.name}-database"
  sns_topic        = var.event_topic_arn
  source_type      = "db-instance"
  source_ids       = [aws_db_instance.this.identifier]
  event_categories = ["backup", "failure"]
}
