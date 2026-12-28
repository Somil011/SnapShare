variable "aws_region" {
  description = "AWS region for all SnapShare resources."
  type        = string
  default     = "us-east-1"
}

variable "aws_profile" {
  description = "AWS CLI profile to use when deploying to real AWS (leave null for LocalStack)."
  type        = string
  default     = null
}

variable "local_endpoint" {
  description = "LocalStack endpoint URL. Set to null to deploy to real AWS."
  type        = string
  default     = "http://localhost:4566"
}

variable "api_stage_name" {
  description = "API Gateway deployment stage name."
  type        = string
  default     = "dev"
}

variable "lambda_package_path" {
  description = "Path to the built Linux-compatible Lambda deployment ZIP."
  type        = string
  default     = "../build/lambda.zip"
}

variable "lambda_runtime" {
  description = "AWS Lambda Python runtime."
  type        = string
  default     = "python3.12"
}

variable "lambda_memory_size" {
  description = "Lambda memory size in MB."
  type        = number
  default     = 512
}

variable "lambda_timeout" {
  description = "Lambda timeout in seconds."
  type        = number
  default     = 15
}

variable "session_secret" {
  description = "Secret key used to sign anonymous session cookies (passed via TF_VAR_session_secret)."
  type        = string
  sensitive   = true
}

variable "session_ttl_seconds" {
  description = "Session lifetime in seconds (default 24 hours)."
  type        = number
  default     = 86400
}

variable "session_cookie_secure" {
  description = "Set Secure attribute on session cookie (false for local HTTP, true for real AWS HTTPS)."
  type        = bool
  default     = false
}

variable "retention_days" {
  description = "Number of days to keep uploaded images and thumbnails in S3 before automatic expiration."
  type        = number
  default     = 30
}

variable "log_retention_days" {
  description = "Number of days to retain Lambda CloudWatch logs."
  type        = number
  default     = 14
}
