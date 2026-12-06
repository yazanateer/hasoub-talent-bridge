# Every Service_Credential's name in SSM Parameter Store (design: Secrets;
# requirements 5.1, 5.2, 1.7).
#
# Terraform creates each name as a SecureString holding a placeholder, through the
# write-only value_wo attribute: the provider then keeps no value in the state, not
# even after a Platform_Maintainer writes the real one with `aws ssm put-parameter`.
# (A plain `value` with ignore_changes would not do: every refresh copies the current
# value into the state.) value_wo_version stays 1, so Terraform never writes again.
#
# Paths:
#   /hasoub/<env>/<service>/<SETTING>  read by that Service only
#   /hasoub/<env>/shared/<NAME>        one internal key, read by the Services that
#                                      present or check it
# The Services refuse to start outside APP_ENV=dev while a credential they use still
# holds the placeholder (backend/shared/shared/config/placeholders.py, whose test
# checks it equals the value below).

locals {
  placeholder = "unset-written-by-terraform-set-the-real-value"
}

locals {
  prefix = "/hasoub/${var.environment}"

  # Credentials of one Service only. SENTRY_DSN starts as "disabled", which the
  # Services read as "no error tracking", so an unset DSN cannot stop a start.
  own = {
    identity    = ["DATABASE_URL", "AUTH_JWT_SECRET", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SENTRY_DSN"]
    candidate   = ["DATABASE_URL", "INTERNAL_CALLBACK_SIGNING_KEY", "SENTRY_DSN"]
    job         = ["DATABASE_URL", "SENTRY_DSN"]
    application = ["DATABASE_URL", "SENTRY_DSN"]
    ai-matching = ["DATABASE_URL", "JOB_ALERT_LINK_SECRET", "SENTRY_DSN"]
  }

  # Internal keys, each named after the setting of the Service that checks it.
  shared = [
    "IDENTITY_INTERNAL_API_KEY",
    "APPLICATION_INTERNAL_API_KEY",
    "JOB_INTERNAL_API_KEY",
    "CANDIDATE_INTERNAL_SERVICE_KEY",
    "INTERNAL_AI_NOTES_TOKEN",
    "JOB_NORMALIZATION_INTERNAL_API_KEY",
  ]

  # The environment variable each Service reads, and the shared key behind it. The
  # names differ where a caller's setting is named after the target.
  uses_shared = {
    identity = {
      IDENTITY_INTERNAL_API_KEY = "IDENTITY_INTERNAL_API_KEY"
    }
    candidate = {
      IDENTITY_INTERNAL_API_KEY    = "IDENTITY_INTERNAL_API_KEY"
      APPLICATION_INTERNAL_API_KEY = "APPLICATION_INTERNAL_API_KEY"
      INTERNAL_SERVICE_KEY         = "CANDIDATE_INTERNAL_SERVICE_KEY"
      INTERNAL_AI_NOTES_TOKEN      = "INTERNAL_AI_NOTES_TOKEN"
    }
    job = {
      IDENTITY_INTERNAL_API_KEY          = "IDENTITY_INTERNAL_API_KEY"
      JOB_INTERNAL_API_KEY               = "JOB_INTERNAL_API_KEY"
      APPLICATION_INTERNAL_API_KEY       = "APPLICATION_INTERNAL_API_KEY"
      JOB_NORMALIZATION_INTERNAL_API_KEY = "JOB_NORMALIZATION_INTERNAL_API_KEY"
    }
    application = {
      IDENTITY_INTERNAL_API_KEY    = "IDENTITY_INTERNAL_API_KEY"
      JOB_INTERNAL_API_KEY         = "JOB_INTERNAL_API_KEY"
      CANDIDATE_INTERNAL_KEY       = "CANDIDATE_INTERNAL_SERVICE_KEY"
      APPLICATION_INTERNAL_API_KEY = "APPLICATION_INTERNAL_API_KEY"
    }
    ai-matching = {
      IDENTITY_INTERNAL_API_KEY            = "IDENTITY_INTERNAL_API_KEY"
      APPLICATION_SERVICE_INTERNAL_API_KEY = "APPLICATION_INTERNAL_API_KEY"
      JOB_SERVICE_INTERNAL_API_KEY         = "JOB_INTERNAL_API_KEY"
      INTERNAL_SERVICE_KEY                 = "CANDIDATE_INTERNAL_SERVICE_KEY"
      INTERNAL_AI_NOTES_TOKEN              = "INTERNAL_AI_NOTES_TOKEN"
      JOB_NORMALIZATION_INTERNAL_API_KEY   = "JOB_NORMALIZATION_INTERNAL_API_KEY"
    }
  }

  parameters = merge(
    merge([
      for service, settings in local.own : {
        for setting in settings : "${local.prefix}/${service}/${setting}" => {
          service     = service
          placeholder = setting == "SENTRY_DSN" ? "disabled" : local.placeholder
        }
      }
    ]...),
    {
      for name in local.shared : "${local.prefix}/shared/${name}" => {
        service     = "shared"
        placeholder = local.placeholder
      }
    },
  )
}

resource "aws_kms_key" "this" {
  description             = "Encrypts the hasoub ${var.environment} Service_Credentials in SSM"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

resource "aws_kms_alias" "this" {
  name          = "alias/hasoub-${var.environment}-secrets"
  target_key_id = aws_kms_key.this.key_id
}

resource "aws_ssm_parameter" "this" {
  for_each = local.parameters

  name             = each.key
  description      = "Set with aws ssm put-parameter --overwrite; Terraform holds no value"
  type             = "SecureString"
  key_id           = aws_kms_key.this.arn
  tier             = "Standard"
  value_wo         = each.value.placeholder
  value_wo_version = 1

  tags = {
    Service = each.value.service
  }
}
