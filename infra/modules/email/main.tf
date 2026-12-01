# The Environment's email sending (design: SesEmailSender; requirement 4.2).
#
# One SES identity for the sender and one configuration set every message names
# (SES_CONFIGURATION_SET). Bounces and complaints put an address on the account's
# suppression list, so SES stops sending to it. A new account starts in the SES
# sandbox: until production access is granted, mail reaches verified addresses and the
# mailbox simulator only.

locals {
  name     = "hasoub-${var.environment}"
  identity = var.verify_domain ? split("@", var.sender_address)[1] : var.sender_address
}

resource "aws_sesv2_configuration_set" "this" {
  configuration_set_name = local.name

  reputation_options {
    reputation_metrics_enabled = true
  }

  sending_options {
    sending_enabled = true
  }

  suppression_options {
    suppressed_reasons = ["BOUNCE", "COMPLAINT"]
  }

  delivery_options {
    tls_policy = "REQUIRE"
  }
}

resource "aws_sesv2_email_identity" "sender" {
  email_identity         = local.identity
  configuration_set_name = aws_sesv2_configuration_set.this.configuration_set_name
}
