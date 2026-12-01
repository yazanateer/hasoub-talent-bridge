terraform {
  # 1.11 for the secrets module's write-only attributes; 1.10 for S3 state locking.
  required_version = ">= 1.11"

  # State in the bootstrap bucket (infra/bootstrap), encrypted and versioned, with S3
  # lock files so a second apply waits for the first (1.3, 1.5). The bucket and region
  # are given at init, never written here (1.7):
  #   terraform init -backend-config="bucket=$TF_STATE_BUCKET" -backend-config="region=$AWS_REGION"
  backend "s3" {
    key          = "envs/dev/terraform.tfstate"
    encrypt      = true
    use_lockfile = true
  }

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
