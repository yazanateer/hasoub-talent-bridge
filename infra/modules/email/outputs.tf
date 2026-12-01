output "sender_address" {
  description = "SES_SENDER_ADDRESS for every Service that sends email."
  value       = var.sender_address
}

output "configuration_set_name" {
  description = "SES_CONFIGURATION_SET for every Service that sends email."
  value       = aws_sesv2_configuration_set.this.configuration_set_name
}

output "identity_arn" {
  description = "ARN of the sender identity, for the task roles' ses:SendEmail permission."
  value       = aws_sesv2_email_identity.sender.arn
}

output "configuration_set_arn" {
  description = "ARN of the configuration set, also needed in the ses:SendEmail permission."
  value       = aws_sesv2_configuration_set.this.arn
}

output "dkim_cname_records" {
  description = "With verify_domain, the three CNAME records to add to the domain's DNS: name => value. Empty for a single address."
  value = var.verify_domain ? {
    for token in aws_sesv2_email_identity.sender.dkim_signing_attributes[0].tokens :
    "${token}._domainkey.${local.identity}" => "${token}.dkim.amazonses.com"
  } : {}
}
