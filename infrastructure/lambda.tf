resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/snapshare-api"
  retention_in_days = var.log_retention_days

  tags = {
    Project = "SnapShare"
  }
}

resource "aws_lambda_function" "snapshare" {
  function_name    = "snapshare-api"
  role             = aws_iam_role.lambda_exec.arn
  runtime          = var.lambda_runtime
  handler          = "handler.lambda_handler"
  filename         = var.lambda_package_path
  source_code_hash = filebase64sha256(var.lambda_package_path)
  memory_size      = var.lambda_memory_size
  timeout          = var.lambda_timeout

  environment {
    variables = {
      BUCKET_NAME           = aws_s3_bucket.images.bucket
      SESSION_SECRET        = var.session_secret
      SESSION_TTL_SECONDS   = tostring(var.session_ttl_seconds)
      SESSION_COOKIE_SECURE = tostring(var.session_cookie_secure)
      DEFAULT_URL_SCHEME    = var.local_endpoint != null ? "http" : "https"
    }
  }

  tags = {
    Project = "SnapShare"
  }
}
