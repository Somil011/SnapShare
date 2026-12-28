terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region  = var.aws_region
  profile = var.local_endpoint == null ? var.aws_profile : null

  s3_use_path_style           = var.local_endpoint != null
  skip_credentials_validation = var.local_endpoint != null
  skip_metadata_api_check     = var.local_endpoint != null
  skip_requesting_account_id  = var.local_endpoint != null

  endpoints {
    s3         = var.local_endpoint
    sts        = var.local_endpoint
    iam        = var.local_endpoint
    lambda     = var.local_endpoint
    apigateway = var.local_endpoint
    logs       = var.local_endpoint
  }
}
