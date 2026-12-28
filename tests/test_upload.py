"""Unit tests for src/handler.py and src/s3_service.py using a mocked S3 client."""

import base64
from io import BytesIO
import json
from pathlib import Path
import sys

from botocore.exceptions import ClientError
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import handler  # noqa: E402
from s3_service import StorageError, store_image_pair  # noqa: E402


class FakeS3Client:
    """Minimal in-memory S3 mock supporting put_object, get_object, and delete_object."""

    def __init__(self, fail_on_thumbnail: bool = False):
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}
        self.fail_on_thumbnail = fail_on_thumbnail
        self.deleted_keys: list[str] = []

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str):
        if self.fail_on_thumbnail and "/thumbnails/" in Key:
            raise ClientError(
                {"Error": {"Code": "InternalError", "Message": "Simulated failure"}},
                "PutObject",
            )
        self.objects[(Bucket, Key)] = (Body, ContentType)

    def get_object(self, Bucket: str, Key: str):
        if (Bucket, Key) not in self.objects:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "Not found"}},
                "GetObject",
            )
        data, content_type = self.objects[(Bucket, Key)]
        return {"Body": BytesIO(data), "ContentType": content_type}

    def delete_object(self, Bucket: str, Key: str):
        self.deleted_keys.append(Key)
        self.objects.pop((Bucket, Key), None)


def _jpeg_bytes(size: tuple[int, int] = (640, 480)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, (40, 160, 90)).save(buf, format="JPEG")
    return buf.getvalue()


def _upload_event(raw: bytes, cookie: str | None = None) -> dict:
    headers = {"Content-Type": "image/jpeg", "Host": "example.test", "X-Forwarded-Proto": "https"}
    if cookie:
        headers["Cookie"] = cookie
    return {
        "httpMethod": "POST",
        "path": "/upload",
        "headers": headers,
        "requestContext": {"stage": "dev"},
        "body": base64.b64encode(raw).decode("ascii"),
        "isBase64Encoded": True,
    }


def _get_image_event(image_id: str, variant: str, cookie: str | None = None) -> dict:
    headers = {"Host": "example.test"}
    if cookie:
        headers["Cookie"] = cookie
    return {
        "httpMethod": "GET",
        "path": f"/images/{image_id}/{variant}",
        "pathParameters": {"image_id": image_id, "variant": variant},
        "headers": headers,
        "requestContext": {"stage": "dev"},
    }


def _extract_cookie_pair(set_cookie_header: str) -> str:
    return set_cookie_header.split(";", 1)[0]


@pytest.fixture
def mock_env(monkeypatch):
    monkeypatch.setenv("BUCKET_NAME", "snapshare-unit-test-bucket")
    monkeypatch.setenv("SESSION_SECRET", "unit-test-signing-secret")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    fake_s3 = FakeS3Client()
    monkeypatch.setattr(handler, "_S3_CLIENT", fake_s3)
    return fake_s3


def test_upload_and_retrieve_with_same_session(mock_env):
    raw = _jpeg_bytes()
    resp = handler.lambda_handler(_upload_event(raw))
    assert resp["statusCode"] == 201

    body = json.loads(resp["body"])
    image_id = body["image_id"]
    cookie_pair = _extract_cookie_pair(resp["headers"]["Set-Cookie"])

    assert body["original_url"] == f"https://example.test/dev/images/{image_id}/original"
    assert body["thumbnail_url"] == f"https://example.test/dev/images/{image_id}/thumbnail"
    assert body["thumbnail_width"] <= 300
    assert body["thumbnail_height"] <= 300

    orig_resp = handler.lambda_handler(_get_image_event(image_id, "original", cookie=cookie_pair))
    assert orig_resp["statusCode"] == 200
    assert orig_resp["headers"]["Cache-Control"] == "private, no-store"
    assert orig_resp["isBase64Encoded"] is True
    assert base64.b64decode(orig_resp["body"]) == raw

    thumb_resp = handler.lambda_handler(_get_image_event(image_id, "thumbnail", cookie=cookie_pair))
    assert thumb_resp["statusCode"] == 200
    assert thumb_resp["isBase64Encoded"] is True


def test_unique_image_ids_and_session_reuse(mock_env):
    r1 = handler.lambda_handler(_upload_event(_jpeg_bytes()))
    cookie1 = _extract_cookie_pair(r1["headers"]["Set-Cookie"])
    id1 = json.loads(r1["body"])["image_id"]

    r2 = handler.lambda_handler(_upload_event(_jpeg_bytes(), cookie=cookie1))
    id2 = json.loads(r2["body"])["image_id"]

    assert id1 != id2
    # Both images remain accessible with the reused session cookie.
    assert handler.lambda_handler(_get_image_event(id1, "original", cookie=cookie1))["statusCode"] == 200
    assert handler.lambda_handler(_get_image_event(id2, "original", cookie=cookie1))["statusCode"] == 200


def test_missing_cookie_denied(mock_env):
    r = handler.lambda_handler(_upload_event(_jpeg_bytes()))
    image_id = json.loads(r["body"])["image_id"]

    denied = handler.lambda_handler(_get_image_event(image_id, "original", cookie=None))
    assert denied["statusCode"] == 401


def test_different_session_denied(mock_env):
    r1 = handler.lambda_handler(_upload_event(_jpeg_bytes()))
    id1 = json.loads(r1["body"])["image_id"]

    r2 = handler.lambda_handler(_upload_event(_jpeg_bytes()))
    cookie2 = _extract_cookie_pair(r2["headers"]["Set-Cookie"])

    denied = handler.lambda_handler(_get_image_event(id1, "original", cookie=cookie2))
    assert denied["statusCode"] == 404


def test_invalid_image_id_rejected(mock_env):
    r = handler.lambda_handler(_upload_event(_jpeg_bytes()))
    cookie = _extract_cookie_pair(r["headers"]["Set-Cookie"])

    bad = handler.lambda_handler(_get_image_event("../etc/passwd", "original", cookie=cookie))
    assert bad["statusCode"] == 400


def test_nonexistent_image_returns_404(mock_env):
    r = handler.lambda_handler(_upload_event(_jpeg_bytes()))
    cookie = _extract_cookie_pair(r["headers"]["Set-Cookie"])

    missing = handler.lambda_handler(
        _get_image_event("00000000-0000-4000-8000-000000000000", "original", cookie=cookie)
    )
    assert missing["statusCode"] == 404


def test_partial_s3_failure_cleans_up_original():
    fake_s3 = FakeS3Client(fail_on_thumbnail=True)
    with pytest.raises(StorageError):
        store_image_pair(
            s3_client=fake_s3,
            bucket_name="test-bucket",
            session_hash="abc123",
            image_id="11111111-1111-4111-8111-111111111111",
            original_bytes=b"orig",
            thumbnail_bytes=b"thumb",
            content_type="image/jpeg",
        )
    assert len(fake_s3.objects) == 0
    assert len(fake_s3.deleted_keys) == 1
