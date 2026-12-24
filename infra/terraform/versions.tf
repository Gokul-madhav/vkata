# Vakta pilot on AWS: one server (ADR 0003). Steps for the owner: docs/runbooks/deploy.md.
terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  # Terraform's memory of what it made. Kept in S3 so it survives a lost laptop.
  # Filled in on first use: terraform init -backend-config=backend.hcl (see backend.hcl.example).
  backend "s3" {}
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project     = "vakta"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  name    = "vakta-${var.environment}"
  account = data.aws_caller_identity.current.account_id
  # Bucket names are shared by the whole world, so the account number is added.
  data_bucket   = "vakta-${var.environment}-data-${local.account}"
  backup_bucket = "vakta-${var.environment}-backups-${local.account}"
  ssm_path      = "/vakta/${var.environment}"
}
