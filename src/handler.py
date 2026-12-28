"""AWS Lambda handler for SnapShare.

Routes supported (API Gateway REST API proxy integration):
    GET  /                                 -> Optional browser demo page
    GET  /health                           -> Service health check
    POST /upload                           -> Validate image, create thumbnail, store in S3
    GET  /images/{image_id}/original       -> Return original image (session-protected)
    GET  /images/{image_id}/thumbnail      -> Return thumbnail image (session-protected)
"""

import base64
import json
import logging
import os
import uuid
from typing import Any

from image_processor import ImageValidationError, process_image
from s3_service import (
    ALLOWED_VARIANTS,
    StorageError,
    create_s3_client,
    fetch_image,
    get_bucket_name,
    store_image_pair,
)
from session_service import (
    SessionConfigError,
    build_set_cookie_header,
    create_session,
    extract_session_from_headers,
    refresh_session,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_S3_CLIENT = None


def _get_s3_client():
    """Reuse the Boto3 S3 client across warm Lambda invocations."""
    global _S3_CLIENT
    if _S3_CLIENT is None:
        _S3_CLIENT = create_s3_client()
    return _S3_CLIENT


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """Entry point invoked by AWS API Gateway."""
    method = (event.get("httpMethod") or "").upper()
    path = event.get("path") or "/"
    headers = event.get("headers") or {}

    try:
        if method == "GET" and path == "/":
            return _handle_demo_page()

        if method == "GET" and path == "/health":
            return _json_response(200, {"status": "ok", "service": "snapshare"})

        if method == "POST" and path == "/upload":
            return _handle_upload(event, headers)

        if method == "GET" and path.startswith("/images/"):
            return _handle_get_image(event, path, headers)

        return _json_response(404, {"error": "Not found."})

    except SessionConfigError:
        logger.error("Session configuration error.")
        return _json_response(500, {"error": "Server configuration error."})
    except StorageError:
        logger.error("S3 storage error while handling request.")
        return _json_response(500, {"error": "Storage service error."})
    except Exception:
        logger.exception("Unhandled error in Lambda handler.")
        return _json_response(500, {"error": "Internal server error."})


def _handle_upload(event: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    """Validate uploaded binary image, generate thumbnail, and store in S3."""
    raw_bytes = _decode_request_body(event)
    if not raw_bytes:
        return _json_response(400, {"error": "Image payload is empty."})

    try:
        processed = process_image(raw_bytes)
    except ImageValidationError as exc:
        return _json_response(exc.status_code, {"error": exc.message})

    # Reuse a valid existing session so previous uploads stay accessible.
    existing_session = extract_session_from_headers(headers)
    session = refresh_session(existing_session) if existing_session else create_session()

    image_id = str(uuid.uuid4())
    bucket_name = get_bucket_name()
    s3_client = _get_s3_client()

    store_image_pair(
        s3_client=s3_client,
        bucket_name=bucket_name,
        session_hash=session.storage_key_hash,
        image_id=image_id,
        original_bytes=processed.original_bytes,
        thumbnail_bytes=processed.thumbnail_bytes,
        content_type=processed.content_type,
    )

    base_url = _build_base_url(event, headers)
    payload = {
        "message": "Image uploaded successfully",
        "image_id": image_id,
        "original_url": f"{base_url}/images/{image_id}/original",
        "thumbnail_url": f"{base_url}/images/{image_id}/thumbnail",
        "original_width": processed.original_width,
        "original_height": processed.original_height,
        "thumbnail_width": processed.thumbnail_width,
        "thumbnail_height": processed.thumbnail_height,
    }

    set_cookie = build_set_cookie_header(session)
    return _json_response(201, payload, extra_headers={"Set-Cookie": set_cookie})


def _handle_get_image(
    event: dict[str, Any],
    path: str,
    headers: dict[str, str],
) -> dict[str, Any]:
    """Serve a private original or thumbnail image if the session owns it."""
    path_params = event.get("pathParameters") or {}
    image_id = path_params.get("image_id")
    variant = path_params.get("variant")

    # Fallback parsing when pathParameters are not populated.
    if not image_id or not variant:
        parts = [p for p in path.strip("/").split("/") if p]
        if len(parts) != 3 or parts[0] != "images":
            return _json_response(404, {"error": "Not found."})
        image_id, variant = parts[1], parts[2]

    if variant not in ALLOWED_VARIANTS:
        return _json_response(404, {"error": "Image variant not found."})

    if not _is_valid_uuid(image_id):
        return _json_response(400, {"error": "Invalid image ID format."})

    session = extract_session_from_headers(headers)
    if session is None:
        return _json_response(401, {"error": "Valid session cookie required."})

    bucket_name = get_bucket_name()
    s3_client = _get_s3_client()
    result = fetch_image(
        s3_client=s3_client,
        bucket_name=bucket_name,
        session_hash=session.storage_key_hash,
        variant=variant,
        image_id=image_id,
    )
    if result is None:
        return _json_response(404, {"error": "Image not found."})

    image_bytes, content_type = result
    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": content_type,
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
        "body": base64.b64encode(image_bytes).decode("ascii"),
        "isBase64Encoded": True,
    }


def _decode_request_body(event: dict[str, Any]) -> bytes:
    """Decode API Gateway binary or text request body into raw bytes."""
    body = event.get("body")
    if not body:
        return b""

    if event.get("isBase64Encoded"):
        try:
            return base64.b64decode(body, validate=True)
        except Exception:
            return b""

    if isinstance(body, bytes):
        return body

    # Raw text body fallback (for direct unit tests or non-binary clients).
    return body.encode("latin-1", errors="ignore")


def _build_base_url(event: dict[str, Any], headers: dict[str, str]) -> str:
    """Build the public API base URL without hardcoding localhost."""
    configured = os.environ.get("PUBLIC_API_BASE_URL", "").strip()
    if configured:
        return configured.rstrip("/")

    lower_headers = {k.lower(): v for k, v in headers.items() if v}
    req_ctx = event.get("requestContext") or {}
    stage = (req_ctx.get("stage") or "").strip("/")
    default_scheme = os.environ.get("DEFAULT_URL_SCHEME", "https").strip() or "https"
    proto = lower_headers.get("x-forwarded-proto", default_scheme).split(",")[0].strip()
    host = lower_headers.get("host") or req_ctx.get("domainName") or ""

    if not host:
        return f"/{stage}" if stage else ""

    if stage and stage != "$default":
        return f"{proto}://{host}/{stage}"
    return f"{proto}://{host}"


def _is_valid_uuid(value: str) -> bool:
    """Return True if value is a canonical UUID string."""
    try:
        parsed = uuid.UUID(value)
        return str(parsed) == value.lower()
    except (ValueError, AttributeError):
        return False


def _json_response(
    status_code: int,
    payload: dict[str, Any],
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build a standard JSON API Gateway proxy response."""
    response_headers = {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if extra_headers:
        response_headers.update(extra_headers)
    return {
        "statusCode": status_code,
        "headers": response_headers,
        "body": json.dumps(payload),
        "isBase64Encoded": False,
    }


def _handle_demo_page() -> dict[str, Any]:
    """Return a minimal same-session HTML demo page using the real API."""
    html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SnapShare Demo</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 760px; margin: 2rem auto; padding: 0 1rem; color: #1f2937; }
    h1 { margin-bottom: 0.25rem; }
    .sub { color: #6b7280; margin-top: 0; }
    .card { border: 1px solid #d1d5db; border-radius: 8px; padding: 1.25rem; margin-top: 1rem; }
    button { background: #2563eb; color: #fff; border: 0; padding: 0.55rem 1rem; border-radius: 6px; cursor: pointer; font-weight: 600; }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    #status { margin-top: 0.75rem; font-size: 0.95rem; }
    .err { color: #b91c1c; }
    .ok { color: #047857; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin-top: 1rem; }
    img { max-width: 100%; border-radius: 6px; border: 1px solid #e5e7eb; }
    a { color: #2563eb; word-break: break-all; }
    @media (max-width: 640px) { .grid { grid-template-columns: 1fr; } }
  </style>
</head>
<body>
  <h1>SnapShare</h1>
  <p class="sub">Serverless image upload with session-protected private links (JPEG/PNG, max 3 MiB).</p>
  <div class="card">
    <input id="fileInput" type="file" accept="image/jpeg,image/png">
    <button id="uploadBtn" type="button">Upload Image</button>
    <div id="status"></div>
  </div>
  <div id="result" class="card" hidden>
    <p><strong>Image ID:</strong> <code id="imageId"></code></p>
    <p><strong>Original:</strong> <a id="origLink" target="_blank" rel="noopener"></a></p>
    <p><strong>Thumbnail:</strong> <a id="thumbLink" target="_blank" rel="noopener"></a></p>
    <div class="grid">
      <div><h3>Original</h3><img id="origImg" alt="Original uploaded image"></div>
      <div><h3>Thumbnail</h3><img id="thumbImg" alt="Generated thumbnail"></div>
    </div>
  </div>
  <script>
    const stageBase = window.location.pathname.replace(/\\/$/, "");
    const uploadUrl = stageBase + "/upload";
    const fileInput = document.getElementById("fileInput");
    const uploadBtn = document.getElementById("uploadBtn");
    const statusEl = document.getElementById("status");
    const resultEl = document.getElementById("result");

    uploadBtn.addEventListener("click", async () => {
      const file = fileInput.files[0];
      if (!file) {
        statusEl.className = "err";
        statusEl.textContent = "Please choose a JPEG or PNG image first.";
        return;
      }
      uploadBtn.disabled = true;
      statusEl.className = "";
      statusEl.textContent = "Uploading...";
      try {
        const res = await fetch(uploadUrl, {
          method: "POST",
          headers: { "Content-Type": file.type || "application/octet-stream" },
          credentials: "same-origin",
          body: file
        });
        const data = await res.json();
        if (!res.ok) {
          throw new Error(data.error || ("Upload failed (" + res.status + ")"));
        }
        statusEl.className = "ok";
        statusEl.textContent = "Upload successful. Protected links are tied to this browser session cookie.";
        document.getElementById("imageId").textContent = data.image_id;
        const origPath = stageBase + "/images/" + data.image_id + "/original";
        const thumbPath = stageBase + "/images/" + data.image_id + "/thumbnail";
        const origLink = document.getElementById("origLink");
        const thumbLink = document.getElementById("thumbLink");
        origLink.href = origPath;
        origLink.textContent = data.original_url;
        thumbLink.href = thumbPath;
        thumbLink.textContent = data.thumbnail_url;
        document.getElementById("origImg").src = origPath;
        document.getElementById("thumbImg").src = thumbPath;
        resultEl.hidden = false;
      } catch (err) {
        statusEl.className = "err";
        statusEl.textContent = err.message;
      } finally {
        uploadBtn.disabled = false;
      }
    });
  </script>
</body>
</html>"""
    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": "text/html; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
        "body": html,
        "isBase64Encoded": False,
    }
