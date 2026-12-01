# The database, and the alerts (tasks 3.3 and 3.10).

module "database" {
  source = "../../modules/database"

  environment       = var.environment
  subnet_ids        = module.network.private_subnet_ids
  security_group_id = module.network.database_security_group_id
}

module "monitoring" {
  source = "../../modules/monitoring"

  environment              = var.environment
  alert_emails             = var.alert_emails
  budget_monthly_usd       = var.budget_monthly_usd
  load_balancer_arn_suffix = module.edge.load_balancer_arn_suffix
  db_instance_id           = module.database.instance_id

  services = {
    for name, s in local.services : name => {
      service                 = s.service
      log_group_name          = module.service[name].log_group_name
      target_group_arn_suffix = module.edge.target_group_arn_suffixes[s.public_route]
    }
  }

  # A DLQ's messages come from its Service's Worker, whose log tells why they failed.
  dlqs = {
    application = {
      queue_name     = module.queues.dlq_names["application"]
      service        = "application-service"
      log_group_name = module.worker["application-worker"].log_group_name
    }
    ai-matching-parse = {
      queue_name     = module.queues.dlq_names["ai-matching-parse"]
      service        = "ai-matching-service"
      log_group_name = module.worker["ai-matching-worker"].log_group_name
    }
    ai-matching-match = {
      queue_name     = module.queues.dlq_names["ai-matching-match"]
      service        = "ai-matching-service"
      log_group_name = module.worker["ai-matching-worker"].log_group_name
    }
  }
}
