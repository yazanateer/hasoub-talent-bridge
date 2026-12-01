# The whole dev Environment, planned and applied against mocked AWS providers: no
# account, no credentials (infra-baseline 3.11; requirements 1.1, 1.7, 5.1).
#
# It shows that the documented inputs are enough to build every module together, and
# that no output carries a credential. The three provider tags on every resource are
# checked by tflint with ../../.tflint-tags.hcl, since a mocked provider does not merge
# default_tags.

mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }

  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn = "arn:aws:cloudfront::111111111111:distribution/EMOCK12345"
      id  = "EMOCK12345"
    }
  }

  mock_resource "aws_cloudfront_function" {
    defaults = {
      arn = "arn:aws:cloudfront::111111111111:function/mock"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:eu-central-1:111111111111:log-group:/hasoub/mock"
    }
  }

  mock_resource "aws_cognito_user_pool" {
    defaults = {
      arn = "arn:aws:cognito-idp:eu-central-1:111111111111:userpool/eu-central-1_MockPool1"
      id  = "eu-central-1_MockPool1"
    }
  }

  mock_resource "aws_ecr_repository" {
    defaults = {
      arn = "arn:aws:ecr:eu-central-1:111111111111:repository/hasoub-dev/mock"
    }
  }

  mock_resource "aws_ecs_cluster" {
    defaults = {
      arn = "arn:aws:ecs:eu-central-1:111111111111:cluster/hasoub-dev"
    }
  }

  mock_resource "aws_ecs_task_definition" {
    defaults = {
      arn = "arn:aws:ecs:eu-central-1:111111111111:task-definition/hasoub-dev-mock:1"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::111111111111:role/hasoub-dev-mock"
    }
  }

  mock_resource "aws_kms_key" {
    defaults = {
      arn = "arn:aws:kms:eu-central-1:111111111111:key/00000000-0000-0000-0000-000000000000"
    }
  }

  mock_resource "aws_lb" {
    defaults = {
      arn = "arn:aws:elasticloadbalancing:eu-central-1:111111111111:loadbalancer/app/hasoub-dev/0123456789abcdef"
    }
  }

  mock_resource "aws_lb_listener" {
    defaults = {
      arn = "arn:aws:elasticloadbalancing:eu-central-1:111111111111:listener/app/hasoub-dev/0123456789abcdef/0123456789abcdef"
    }
  }

  mock_resource "aws_lb_target_group" {
    defaults = {
      arn = "arn:aws:elasticloadbalancing:eu-central-1:111111111111:targetgroup/hasoub-dev-mock/0123456789abcdef"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::hasoub-dev-mock"
    }
  }

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:eu-central-1:111111111111:hasoub-dev-alerts"
    }
  }

  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:eu-central-1:111111111111:hasoub-dev-mock"
    }
  }

  mock_resource "aws_ssm_parameter" {
    defaults = {
      arn = "arn:aws:ssm:eu-central-1:111111111111:parameter/hasoub/dev/mock"
    }
  }

  mock_resource "aws_service_discovery_service" {
    defaults = {
      arn = "arn:aws:servicediscovery:eu-central-1:111111111111:service/srv-mock"
    }
  }

  mock_resource "aws_service_discovery_private_dns_namespace" {
    defaults = {
      arn = "arn:aws:servicediscovery:eu-central-1:111111111111:namespace/ns-mock"
    }
  }

  mock_resource "aws_cloudwatch_event_rule" {
    defaults = {
      arn = "arn:aws:events:eu-central-1:111111111111:rule/hasoub-dev-mock"
    }
  }

  mock_resource "aws_db_instance" {
    defaults = {
      master_user_secret = [{
        kms_key_id    = "arn:aws:kms:eu-central-1:111111111111:key/00000000-0000-0000-0000-000000000000"
        secret_arn    = "arn:aws:secretsmanager:eu-central-1:111111111111:secret:rds!db-mock"
        secret_status = "active"
      }]
    }
  }

  mock_data "aws_availability_zones" {
    defaults = {
      names = ["eu-central-1a", "eu-central-1b", "eu-central-1c"]
    }
  }

  mock_data "aws_region" {
    defaults = {
      region = "eu-central-1"
    }
  }

  mock_data "aws_partition" {
    defaults = {
      partition = "aws"
    }
  }

  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "111111111111"
    }
  }
}

mock_provider "aws" {
  alias = "us_east_1"

  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }

  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn = "arn:aws:cloudfront::111111111111:distribution/EMOCK12345"
      id  = "EMOCK12345"
    }
  }

  mock_resource "aws_cloudfront_function" {
    defaults = {
      arn = "arn:aws:cloudfront::111111111111:function/mock"
    }
  }

  mock_resource "aws_cloudwatch_log_group" {
    defaults = {
      arn = "arn:aws:logs:eu-central-1:111111111111:log-group:/hasoub/mock"
    }
  }

  mock_resource "aws_cognito_user_pool" {
    defaults = {
      arn = "arn:aws:cognito-idp:eu-central-1:111111111111:userpool/eu-central-1_MockPool1"
      id  = "eu-central-1_MockPool1"
    }
  }

  mock_resource "aws_ecr_repository" {
    defaults = {
      arn = "arn:aws:ecr:eu-central-1:111111111111:repository/hasoub-dev/mock"
    }
  }

  mock_resource "aws_ecs_cluster" {
    defaults = {
      arn = "arn:aws:ecs:eu-central-1:111111111111:cluster/hasoub-dev"
    }
  }

  mock_resource "aws_ecs_task_definition" {
    defaults = {
      arn = "arn:aws:ecs:eu-central-1:111111111111:task-definition/hasoub-dev-mock:1"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::111111111111:role/hasoub-dev-mock"
    }
  }

  mock_resource "aws_kms_key" {
    defaults = {
      arn = "arn:aws:kms:eu-central-1:111111111111:key/00000000-0000-0000-0000-000000000000"
    }
  }

  mock_resource "aws_lb" {
    defaults = {
      arn = "arn:aws:elasticloadbalancing:eu-central-1:111111111111:loadbalancer/app/hasoub-dev/0123456789abcdef"
    }
  }

  mock_resource "aws_lb_listener" {
    defaults = {
      arn = "arn:aws:elasticloadbalancing:eu-central-1:111111111111:listener/app/hasoub-dev/0123456789abcdef/0123456789abcdef"
    }
  }

  mock_resource "aws_lb_target_group" {
    defaults = {
      arn = "arn:aws:elasticloadbalancing:eu-central-1:111111111111:targetgroup/hasoub-dev-mock/0123456789abcdef"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::hasoub-dev-mock"
    }
  }

  mock_resource "aws_sns_topic" {
    defaults = {
      arn = "arn:aws:sns:eu-central-1:111111111111:hasoub-dev-alerts"
    }
  }

  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:eu-central-1:111111111111:hasoub-dev-mock"
    }
  }

  mock_resource "aws_ssm_parameter" {
    defaults = {
      arn = "arn:aws:ssm:eu-central-1:111111111111:parameter/hasoub/dev/mock"
    }
  }

  mock_resource "aws_service_discovery_service" {
    defaults = {
      arn = "arn:aws:servicediscovery:eu-central-1:111111111111:service/srv-mock"
    }
  }

  mock_resource "aws_service_discovery_private_dns_namespace" {
    defaults = {
      arn = "arn:aws:servicediscovery:eu-central-1:111111111111:namespace/ns-mock"
    }
  }

  mock_resource "aws_cloudwatch_event_rule" {
    defaults = {
      arn = "arn:aws:events:eu-central-1:111111111111:rule/hasoub-dev-mock"
    }
  }

  mock_resource "aws_db_instance" {
    defaults = {
      master_user_secret = [{
        kms_key_id    = "arn:aws:kms:eu-central-1:111111111111:key/00000000-0000-0000-0000-000000000000"
        secret_arn    = "arn:aws:secretsmanager:eu-central-1:111111111111:secret:rds!db-mock"
        secret_status = "active"
      }]
    }
  }
}

# The documented inputs, as terraform.tfvars.example lists them (1.1).
variables {
  region                  = "eu-central-1"
  ses_sender              = "no-reply@example.org"
  bedrock_model_small     = "eu.anthropic.claude-haiku-model-id"
  bedrock_model_large     = "eu.anthropic.claude-sonnet-model-id"
  bedrock_embedding_model = "cohere.embed-multilingual-v3"
  alert_emails            = ["ops@example.org"]
  budget_monthly_usd      = 200
}

run "the_documented_inputs_build_the_environment" {
  command = apply

  assert {
    condition     = length(output.ecr_repositories) == 5
    error_message = "One image repository per Service."
  }

  assert {
    condition     = startswith(output.public_origin, "https://")
    error_message = "The Public_Origin is an https address (6.5)."
  }
}

run "no_output_holds_a_credential" {
  command = apply

  # Every parameter output is a name under /hasoub/dev/, never a value (1.7, 5.1).
  assert {
    condition     = length(output.parameter_names) == 20 && alltrue([for name in output.parameter_names : startswith(name, "/hasoub/dev/")])
    error_message = "parameter_names must list the 20 parameter paths and nothing else."
  }

  assert {
    condition = alltrue([
      for value in concat(output.parameter_names, values(output.ecr_repositories), [output.public_origin, output.cloudfront_distribution_id]) :
      !strcontains(value, "unset-written-by-terraform") && !strcontains(lower(value), "password")
    ])
    error_message = "No output may carry a credential or the secret store's placeholder."
  }
}
