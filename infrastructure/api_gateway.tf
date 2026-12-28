resource "aws_api_gateway_rest_api" "snapshare" {
  name        = "snapshare-api"
  description = "SnapShare serverless image upload API"

  binary_media_types = [
    "image/jpeg",
    "image/jpg",
    "image/png",
    "application/octet-stream",
    "*/*",
  ]

  tags = {
    Project = "SnapShare"
  }
}

# GET / (optional lightweight browser demo page)
resource "aws_api_gateway_method" "root_get" {
  rest_api_id   = aws_api_gateway_rest_api.snapshare.id
  resource_id   = aws_api_gateway_rest_api.snapshare.root_resource_id
  http_method   = "GET"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "root_get" {
  rest_api_id             = aws_api_gateway_rest_api.snapshare.id
  resource_id             = aws_api_gateway_rest_api.snapshare.root_resource_id
  http_method             = aws_api_gateway_method.root_get.http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.snapshare.invoke_arn
}

# GET /health
resource "aws_api_gateway_resource" "health" {
  rest_api_id = aws_api_gateway_rest_api.snapshare.id
  parent_id   = aws_api_gateway_rest_api.snapshare.root_resource_id
  path_part   = "health"
}

resource "aws_api_gateway_method" "health_get" {
  rest_api_id   = aws_api_gateway_rest_api.snapshare.id
  resource_id   = aws_api_gateway_resource.health.id
  http_method   = "GET"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "health_get" {
  rest_api_id             = aws_api_gateway_rest_api.snapshare.id
  resource_id             = aws_api_gateway_resource.health.id
  http_method             = aws_api_gateway_method.health_get.http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.snapshare.invoke_arn
}

# POST /upload
resource "aws_api_gateway_resource" "upload" {
  rest_api_id = aws_api_gateway_rest_api.snapshare.id
  parent_id   = aws_api_gateway_rest_api.snapshare.root_resource_id
  path_part   = "upload"
}

resource "aws_api_gateway_method" "upload_post" {
  rest_api_id   = aws_api_gateway_rest_api.snapshare.id
  resource_id   = aws_api_gateway_resource.upload.id
  http_method   = "POST"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "upload_post" {
  rest_api_id             = aws_api_gateway_rest_api.snapshare.id
  resource_id             = aws_api_gateway_resource.upload.id
  http_method             = aws_api_gateway_method.upload_post.http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.snapshare.invoke_arn
}

# GET /images/{image_id}/{variant}
resource "aws_api_gateway_resource" "images" {
  rest_api_id = aws_api_gateway_rest_api.snapshare.id
  parent_id   = aws_api_gateway_rest_api.snapshare.root_resource_id
  path_part   = "images"
}

resource "aws_api_gateway_resource" "image_id" {
  rest_api_id = aws_api_gateway_rest_api.snapshare.id
  parent_id   = aws_api_gateway_resource.images.id
  path_part   = "{image_id}"
}

resource "aws_api_gateway_resource" "variant" {
  rest_api_id = aws_api_gateway_rest_api.snapshare.id
  parent_id   = aws_api_gateway_resource.image_id.id
  path_part   = "{variant}"
}

resource "aws_api_gateway_method" "image_get" {
  rest_api_id   = aws_api_gateway_rest_api.snapshare.id
  resource_id   = aws_api_gateway_resource.variant.id
  http_method   = "GET"
  authorization = "NONE"

  request_parameters = {
    "method.request.path.image_id" = true
    "method.request.path.variant"  = true
  }
}

resource "aws_api_gateway_integration" "image_get" {
  rest_api_id             = aws_api_gateway_rest_api.snapshare.id
  resource_id             = aws_api_gateway_resource.variant.id
  http_method             = aws_api_gateway_method.image_get.http_method
  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.snapshare.invoke_arn
}

resource "aws_api_gateway_deployment" "snapshare" {
  rest_api_id = aws_api_gateway_rest_api.snapshare.id

  triggers = {
    redeployment = sha1(jsonencode([
      aws_api_gateway_rest_api.snapshare.binary_media_types,
      aws_api_gateway_method.root_get.id,
      aws_api_gateway_integration.root_get.id,
      aws_api_gateway_resource.health.id,
      aws_api_gateway_method.health_get.id,
      aws_api_gateway_integration.health_get.id,
      aws_api_gateway_resource.upload.id,
      aws_api_gateway_method.upload_post.id,
      aws_api_gateway_integration.upload_post.id,
      aws_api_gateway_resource.images.id,
      aws_api_gateway_resource.image_id.id,
      aws_api_gateway_resource.variant.id,
      aws_api_gateway_method.image_get.id,
      aws_api_gateway_integration.image_get.id,
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "snapshare" {
  deployment_id = aws_api_gateway_deployment.snapshare.id
  rest_api_id   = aws_api_gateway_rest_api.snapshare.id
  stage_name    = var.api_stage_name
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowExecutionFromAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.snapshare.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.snapshare.execution_arn}/*/*"
}
