"""End-to-end integration tests against a running LocalStack deployment.

Skipped automatically unless SNAPSHARE_API_URL is set.
Run via: .\\scripts\\smoke_test.ps1
"""

from io import BytesIO
import os
from pathlib import Path

import pytest
import requests
from PIL import Image

API_URL = os.environ.get("SNAPSHARE_API_URL", "").rstrip("/")
BUCKET_NAME = os.environ.get("SNAPSHARE_BUCKET_NAME", "")
TEST_IMAGE_PATH = os.environ.get("SNAPSHARE_TEST_IMAGE", "")

pytestmark = pytest.mark.skipif(
    not API_URL,
    reason="SNAPSHARE_API_URL not set; run scripts/smoke_test.ps1 for live integration tests.",
)


def _load_test_image_bytes() -> tuple[bytes, str]:
    if TEST_IMAGE_PATH and Path(TEST_IMAGE_PATH).is_file():
        return Path(TEST_IMAGE_PATH).read_bytes(), "image/jpeg"

    repo_car = Path(__file__).resolve().parent.parent / "car.jpg"
    if repo_car.is_file():
        return repo_car.read_bytes(), "image/jpeg"

    # Fallback synthetic image so fresh clones work without personal files.
    buf = BytesIO()
    Image.new("RGB", (800, 600), (20, 100, 210)).save(buf, format="JPEG")
    return buf.getvalue(), "image/jpeg"


def test_integration_health_check():
    resp = requests.get(f"{API_URL}/health", timeout=15)
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_integration_upload_and_session_privacy():
    image_bytes, content_type = _load_test_image_bytes()

    # Session A uploads an image.
    session_a = requests.Session()
    upload_resp = session_a.post(
        f"{API_URL}/upload",
        data=image_bytes,
        headers={"Content-Type": content_type},
        timeout=30,
    )
    assert upload_resp.status_code == 201, upload_resp.text
    payload = upload_resp.json()
    assert "snapshare_session" in session_a.cookies

    original_url = payload["original_url"]
    thumbnail_url = payload["thumbnail_url"]

    # Session A can download original and thumbnail.
    orig_resp = session_a.get(original_url, timeout=15)
    assert orig_resp.status_code == 200
    assert orig_resp.content == image_bytes
    assert orig_resp.headers.get("Cache-Control") == "private, no-store"

    thumb_resp = session_a.get(thumbnail_url, timeout=15)
    assert thumb_resp.status_code == 200
    with Image.open(BytesIO(thumb_resp.content)) as thumb:
        assert thumb.width <= 300
        assert thumb.height <= 300

    # No session cookie -> 401.
    no_cookie_resp = requests.get(original_url, timeout=15)
    assert no_cookie_resp.status_code == 401

    # Different valid session B -> 404.
    session_b = requests.Session()
    b_upload = session_b.post(
        f"{API_URL}/upload",
        data=image_bytes,
        headers={"Content-Type": content_type},
        timeout=30,
    )
    assert b_upload.status_code == 201
    cross_session_resp = session_b.get(original_url, timeout=15)
    assert cross_session_resp.status_code == 404

    # Check anonymous direct S3 access is not allowed (or document emulator behavior).
    if BUCKET_NAME:
        direct_s3 = requests.get(
            f"http://localhost:4566/{BUCKET_NAME}/sessions/probe",
            timeout=10,
        )
        # On real AWS this is always 403. We assert non-200 here and log exact status.
        assert direct_s3.status_code != 200
