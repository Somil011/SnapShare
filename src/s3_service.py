"""Amazon S3 storage operations for SnapShare.

Stores original and thumbnail objects under:
    sessions/<session_hash>/originals/<image_id>
    sessions/<session_hash>/thumbnails/<image_id>

On real AWS, no custom endpoint is set and Boto3 uses the Lambda
execution role automatically. On LocalStack, AWS_ENDPOINT_URL (or
S3_ENDPOINT_URL) routes requests to the local emulator.
"""

import logging
import os

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

ALLOWED_VARIANTS = ("original", "thumbnail")


class StorageError(RuntimeError):
    """Raised when an S3 operation fails."""


def get_bucket_name() -> str:
    """Return the S3 bucket name injected by Terraform via environment variable."""
    bucket = os.environ.get("BUCKET_NAME", "").strip()
    if not bucket:
        raise StorageError("BUCKET_NAME environment variable is not set.")
    return bucket


def create_s3_client():
    """Create a Boto3 S3 client compatible with both LocalStack and real AWS."""
    endpoint_url = (
        os.environ.get("S3_ENDPOINT_URL", "").strip()
        or os.environ.get("AWS_ENDPOINT_URL", "").strip()
        or None
    )
    region = os.environ.get("AWS_REGION", "us-east-1")

    config = Config(
        s3={"addressing_style": "path" if endpoint_url else "auto"},
        retries={"max_attempts": 3, "mode": "standard"},
    )

    if endpoint_url:
        return boto3.client("s3", region_name=region, endpoint_url=endpoint_url, config=config)
    return boto3.client("s3", region_name=region, config=config)


def build_object_key(session_hash: str, variant: str, image_id: str) -> str:
    """Build the private internal S3 key for an image variant."""
    if variant not in ALLOWED_VARIANTS:
        raise ValueError(f"Unsupported image variant: {variant}")
    folder = "originals" if variant == "original" else "thumbnails"
    return f"sessions/{session_hash}/{folder}/{image_id}"


def store_image_pair(
    s3_client,
    bucket_name: str,
    session_hash: str,
    image_id: str,
    original_bytes: bytes,
    thumbnail_bytes: bytes,
    content_type: str,
) -> None:
    """Upload the original image and its thumbnail to S3.

    If uploading the thumbnail fails after the original succeeds, the
    original object is deleted as best-effort cleanup so no orphan stays behind.
    """
    original_key = build_object_key(session_hash, "original", image_id)
    thumbnail_key = build_object_key(session_hash, "thumbnail", image_id)

    try:
        s3_client.put_object(
            Bucket=bucket_name,
            Key=original_key,
            Body=original_bytes,
            ContentType=content_type,
        )
    except ClientError as exc:
        logger.error("Failed to store original image in S3: %s", exc.response.get("Error", {}).get("Code"))
        raise StorageError("Failed to store original image.") from exc

    try:
        s3_client.put_object(
            Bucket=bucket_name,
            Key=thumbnail_key,
            Body=thumbnail_bytes,
            ContentType=content_type,
        )
    except ClientError as exc:
        logger.error("Failed to store thumbnail in S3; cleaning up original.")
        try:
            s3_client.delete_object(Bucket=bucket_name, Key=original_key)
        except ClientError:
            logger.warning("Best-effort cleanup failed for orphaned original image.")
        raise StorageError("Failed to store thumbnail image.") from exc


def fetch_image(
    s3_client,
    bucket_name: str,
    session_hash: str,
    variant: str,
    image_id: str,
) -> tuple[bytes, str] | None:
    """Fetch an image belonging to the given session hash.

    Returns (image_bytes, content_type) if found, or None if missing.
    """
    key = build_object_key(session_hash, variant, image_id)
    try:
        response = s3_client.get_object(Bucket=bucket_name, Key=key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("NoSuchKey", "404", "NotFound"):
            return None
        logger.error("Failed to retrieve image from S3: %s", code)
        raise StorageError("Failed to retrieve image.") from exc

    data = response["Body"].read()
    content_type = response.get("ContentType", "application/octet-stream")
    return data, content_type
