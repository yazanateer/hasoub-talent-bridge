# The service module against a mocked AWS provider: no account, no credentials
# (infra-baseline 3.11; requirements 1.6, 5.2, 5.7).

mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }

  mock_data "aws_region" {
    defaults = {
      region = "eu-central-1"
    }
  }
}

variables {
  environment           = "dev"
  name                  = "candidate"
  service               = "candidate-service"
  cluster_arn           = "arn:aws:ecs:eu-central-1:111111111111:cluster/hasoub-dev"
  port                  = 8000
  subnet_ids            = ["subnet-a", "subnet-b"]
  security_group_id     = "sg-tasks"
  namespace_id          = "ns-1"
  register_in_namespace = true
  target_group_arn      = "arn:aws:elasticloadbalancing:eu-central-1:111111111111:targetgroup/hasoub-dev-candidate/abc"
  secrets_kms_key_arn   = "arn:aws:kms:eu-central-1:111111111111:key/secrets"

  environment_variables = {
    APP_ENV = "aws-dev"
  }

  secrets = {
    DATABASE_URL = "arn:aws:ssm:eu-central-1:111111111111:parameter/hasoub/dev/candidate/DATABASE_URL"
  }
}

run "a_service_tags_everything_it_owns" {
  command = apply

  assert {
    condition = alltrue([
      aws_ecr_repository.this[0].tags["Service"] == "candidate-service",
      aws_cloudwatch_log_group.this.tags["Service"] == "candidate-service",
      aws_iam_role.execution.tags["Service"] == "candidate-service",
      aws_iam_role.task.tags["Service"] == "candidate-service",
      aws_ecs_task_definition.this.tags["Service"] == "candidate-service",
      aws_service_discovery_service.this[0].tags["Service"] == "candidate-service",
      aws_ecs_service.this.tags["Service"] == "candidate-service",
    ])
    error_message = "Every taggable resource of a Service must carry its Service tag (1.6)."
  }

  assert {
    condition     = aws_ecs_service.this.enable_execute_command && aws_ecs_service.this.deployment_circuit_breaker[0].rollback
    error_message = "ECS Exec and the circuit breaker with rollback must be on."
  }

  assert {
    condition     = one(aws_ecs_service.this.load_balancer).target_group_arn == var.target_group_arn
    error_message = "A Service with a public route registers in its target group."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.this.container_definitions)[0].secrets[0].valueFrom == var.secrets["DATABASE_URL"]
    error_message = "A secret reaches the container as an SSM reference, never as a value."
  }
}

run "a_worker_reuses_its_services_image_and_registers_nowhere" {
  command = apply

  variables {
    name                  = "application-worker"
    service               = "application-service"
    port                  = null
    namespace_id          = null
    register_in_namespace = false
    target_group_arn      = null
    create_repository     = false
    repository_url        = "111111111111.dkr.ecr.eu-central-1.amazonaws.com/hasoub-dev/application"
    repository_arn        = "arn:aws:ecr:eu-central-1:111111111111:repository/hasoub-dev/application"
    command               = ["python", "-m", "app.worker"]
  }

  assert {
    condition     = length(aws_ecr_repository.this) == 0 && length(aws_service_discovery_service.this) == 0
    error_message = "A Worker creates no repository and no Cloud Map name."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.this.container_definitions)[0].command == ["python", "-m", "app.worker"]
    error_message = "A Worker overrides the image's command."
  }

  assert {
    condition     = length(aws_ecs_service.this.load_balancer) == 0
    error_message = "A Worker is behind no load balancer."
  }

  assert {
    condition     = aws_ecs_service.this.tags["Service"] == "application-service"
    error_message = "A Worker carries its Service's tag."
  }
}
