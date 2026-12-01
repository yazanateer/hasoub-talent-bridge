# The Environment's Cognito user pool (design: CognitoAuthProvider, task 2.8 note;
# requirement 4.1).
#
# Cognito holds users, passwords and groups; identity-service keeps issuing its own
# tokens and sends every email itself. What CognitoAuthProvider assumes:
#   - the username is identity's account id, with email as a plain attribute;
#   - users are created only by the admin API (no self sign-up), with no message;
#   - one group per Role: HL_Admin, Candidate, Referrer;
#   - an app client with no secret that allows ADMIN_USER_PASSWORD_AUTH;
#   - a password policy no stricter than identity's own: a length, no classes.

locals {
  name = "hasoub-${var.environment}"
  groups = {
    HL_Admin  = "Hasoub staff"
    Candidate = "Community candidates"
    Referrer  = "Referring engineers"
  }
}

resource "aws_cognito_user_pool" "this" {
  name                = local.name
  deletion_protection = "ACTIVE"
  mfa_configuration   = "OFF"

  username_configuration {
    case_sensitive = false
  }

  password_policy {
    minimum_length                   = var.password_min_length
    require_lowercase                = false
    require_uppercase                = false
    require_numbers                  = false
    require_symbols                  = false
    temporary_password_validity_days = 7
  }

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  # Identity sends password resets itself; Cognito sends nothing.
  account_recovery_setting {
    recovery_mechanism {
      name     = "admin_only"
      priority = 1
    }
  }

  tags = {
    Service = "identity-service"
  }
}

resource "aws_cognito_user_group" "role" {
  for_each = local.groups

  name         = each.key
  description  = each.value
  user_pool_id = aws_cognito_user_pool.this.id
}

resource "aws_cognito_user_pool_client" "identity" {
  name         = "${local.name}-identity-service"
  user_pool_id = aws_cognito_user_pool.this.id

  generate_secret                      = false
  explicit_auth_flows                  = ["ALLOW_ADMIN_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors        = "ENABLED"
  enable_token_revocation              = true
  allowed_oauth_flows_user_pool_client = false
}
