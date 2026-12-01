# Scheduled work (task 3.9; design: Scheduled work). Each Service's trigger is set to
# `scheduled` in services.tf, so its process runs no loop; these runs replace it.

module "scheduler" {
  source = "../../modules/scheduler"

  environment       = var.environment
  cluster_arn       = aws_ecs_cluster.this.arn
  subnet_ids        = module.network.public_subnet_ids
  security_group_id = module.network.task_security_group_id

  schedules = {
    candidate-reminders = {
      command                = "reminders-run"
      schedule_expression    = "rate(5 minutes)"
      task_definition_family = module.service["candidate"].task_definition_family
      container_name         = module.service["candidate"].container_name
      task_role_arn          = module.service["candidate"].task_role_arn
      execution_role_arn     = module.service["candidate"].execution_role_arn
    }
    # Every 5 minutes in the first UTC hour (task 2.10 note: referrers-and-jobs 9.2).
    job-expiry-sweep = {
      command                = "expiry-sweep-run"
      schedule_expression    = "cron(0/5 0 * * ? *)"
      task_definition_family = module.service["job"].task_definition_family
      container_name         = module.service["job"].container_name
      task_role_arn          = module.service["job"].task_role_arn
      execution_role_arn     = module.service["job"].execution_role_arn
    }
    application-sweep = {
      command                = "sweep-run"
      schedule_expression    = "rate(1 hour)"
      task_definition_family = module.service["application"].task_definition_family
      container_name         = module.service["application"].container_name
      task_role_arn          = module.service["application"].task_role_arn
      execution_role_arn     = module.service["application"].execution_role_arn
    }
  }
}
