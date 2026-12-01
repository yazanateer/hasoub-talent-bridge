terraform {
  # 1.11 for the secrets module's write-only attributes. The S3 backend with
  # use_lockfile is added with the rest of the Environment (task 3.11).
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Environment = var.environment
      Repository  = var.github_repository
      ManagedBy   = "terraform"
    }
  }
}

# Route 53 publishes health check metrics in us-east-1 only, so the uptime alarm and
# its topic live there (uptime.tf).
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Environment = var.environment
      Repository  = var.github_repository
      ManagedBy   = "terraform"
    }
  }
}
