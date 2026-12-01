terraform {
  # S3 native state locking (use_lockfile) needs Terraform 1.10 or later.
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # Applied once per account by a Platform_Maintainer with their own credentials.
  # Its state is local: it creates the bucket every other state lives in. Keep the
  # resulting terraform.tfstate safe (it holds no secret), or move it into the new
  # bucket afterwards with a `backend "s3"` block and `terraform init -migrate-state`.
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
