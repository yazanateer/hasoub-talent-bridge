# The dev Environment (infra-baseline). This file holds the shared pieces the
# Services use; services.tf runs them, edge.tf is the Public_Origin, scheduler.tf the
# scheduled work, monitoring.tf the database and the alerts, uptime.tf the
# Public_Origin's health check. The S3 backend comes with task 3.11.

data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

module "network" {
  source = "../../modules/network"

  environment = var.environment
}

module "storage" {
  source = "../../modules/storage"

  environment = var.environment
}

module "queues" {
  source = "../../modules/queues"

  environment = var.environment
}

module "secrets" {
  source = "../../modules/secrets"

  environment = var.environment
}

module "identity" {
  source = "../../modules/identity"

  environment = var.environment
}

module "email" {
  source = "../../modules/email"

  environment    = var.environment
  sender_address = var.ses_sender
  verify_domain  = var.ses_verify_domain
}

resource "aws_ecs_cluster" "this" {
  name = "hasoub-${var.environment}"

  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}
