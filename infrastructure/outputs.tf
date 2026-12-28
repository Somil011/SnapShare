locals {
  api_base_url = (
    var.local_endpoint != null
    ? "http://${aws_api_gateway_rest_api.snapshare.id}.execute-api.localhost.localstack.cloud:4566/${aws_api_gateway_stage.snapshare.stage_name}"
    : aws_api_gateway_stage.snapshare.invoke_url
  )
}

output "bucket_name" {
  description = "Name of the SnapShare private S3 bucket."
  value       = aws_s3_bucket.images.bucket
}

output "bucket_arn" {
  description = "ARN of the SnapShare private S3 bucket."
  value       = aws_s3_bucket.images.arn
}

output "lambda_function_name" {
  description = "Name of the SnapShare Lambda function."
  value       = aws_lambda_function.snapshare.function_name
}

output "api_gateway_id" {
  description = "ID of the SnapShare API Gateway REST API."
  value       = aws_api_gateway_rest_api.snapshare.id
}

output "api_gateway_url" {
  description = "Base URL of the deployed SnapShare API."
  value       = local.api_base_url
}

output "upload_endpoint" {
  description = "POST endpoint for image uploads."
  value       = "${local.api_base_url}/upload"
}

output "health_endpoint" {
  description = "GET endpoint for health checks."
  value       = "${local.api_base_url}/health"
}

output "demo_url" {
  description = "Optional browser demo page URL."
  value       = "${local.api_base_url}/"
}
