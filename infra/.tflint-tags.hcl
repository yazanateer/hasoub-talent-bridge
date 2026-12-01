# The tag check (infra-baseline 3.11; requirement 1.6), run on envs/dev only, with its
# modules evaluated in place: every resource that supports tags must carry the three
# tags the provider's default_tags set. The Service tag is checked by terraform test.
config {
  call_module_type = "local"
}

plugin "aws" {
  enabled = true
  version = "0.50.0"
  source  = "github.com/terraform-linters/tflint-ruleset-aws"
}

rule "aws_resource_missing_tags" {
  enabled = true
  tags    = ["Environment", "Repository", "ManagedBy"]
}
