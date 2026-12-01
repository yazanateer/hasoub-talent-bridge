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
