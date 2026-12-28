resource "aws_s3_bucket" "images" {
  bucket_prefix = "snapshare-images-"

  tags = {
    Name    = "SnapShare Images"
    Project = "SnapShare"
  }
}

resource "aws_s3_bucket_public_access_block" "images" {
  bucket = aws_s3_bucket.images.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "images" {
  bucket = aws_s3_bucket.images.id

  rule {
    id     = "expire-uploaded-images"
    status = "Enabled"

    filter {
      prefix = "sessions/"
    }

    expiration {
      days = var.retention_days
    }
  }
}
