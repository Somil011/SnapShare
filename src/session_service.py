"""Anonymous signed session management without a database.

Each uploader receives an HttpOnly signed cookie containing:
    <session_id>.<expires_unix>.<hmac_sha256_signature>

Only the SHA-256 hash of `session_id` is used inside S3 object keys,
so raw session credentials are never stored in S3 or logged.
"""

from dataclasses import dataclass
import hashlib
import hmac
import os
import secrets
import time
from typing import Mapping

COOKIE_NAME = "snapshare_session"
DEFAULT_SESSION_TTL_SECONDS = 24 * 60 * 60  # 24 hours


class SessionConfigError(RuntimeError):
    """Raised when required session configuration is missing or invalid."""


@dataclass(frozen=True)
class Session:
    """Verified anonymous uploader session."""

    session_id: str
    expires_at: int

    @property
    def storage_key_hash(self) -> str:
        """One-way SHA-256 hash used as the S3 prefix for this session."""
        return hashlib.sha256(self.session_id.encode("utf-8")).hexdigest()


def get_session_secret() -> bytes:
    """Load the HMAC signing key from the environment (never hardcoded)."""
    secret = os.environ.get("SESSION_SECRET", "").strip()
    if not secret:
        raise SessionConfigError("SESSION_SECRET environment variable is not set.")
    return secret.encode("utf-8")


def get_session_ttl_seconds() -> int:
    """Return configured session lifetime in seconds."""
    raw = os.environ.get("SESSION_TTL_SECONDS", "").strip()
    if not raw:
        return DEFAULT_SESSION_TTL_SECONDS
    ttl = int(raw)
    if ttl <= 0:
        raise SessionConfigError("SESSION_TTL_SECONDS must be positive.")
    return ttl


def is_cookie_secure() -> bool:
    """Return whether cookies should include the Secure attribute.

    Defaults to True for HTTPS deployments (real AWS). Local HTTP
    development with LocalStack explicitly sets SESSION_COOKIE_SECURE=false.
    """
    value = os.environ.get("SESSION_COOKIE_SECURE", "true").strip().lower()
    return value not in ("false", "0", "no")


def create_session(now: int | None = None) -> Session:
    """Create a brand-new anonymous session with a secure random ID."""
    current = int(time.time()) if now is None else now
    session_id = secrets.token_urlsafe(24)
    expires_at = current + get_session_ttl_seconds()
    return Session(session_id=session_id, expires_at=expires_at)


def refresh_session(session: Session, now: int | None = None) -> Session:
    """Keep the same session_id while extending its expiration timestamp."""
    current = int(time.time()) if now is None else now
    expires_at = current + get_session_ttl_seconds()
    return Session(session_id=session.session_id, expires_at=expires_at)


def sign_session(session: Session, secret: bytes | None = None) -> str:
    """Produce the signed cookie value for a session."""
    key = get_session_secret() if secret is None else secret
    payload = f"{session.session_id}.{session.expires_at}"
    signature = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def verify_session_token(
    token: str,
    secret: bytes | None = None,
    now: int | None = None,
) -> Session | None:
    """Verify a signed cookie value and enforce server-side expiration.

    Returns a Session if valid, or None if malformed, tampered, or expired.
    """
    if not token:
        return None

    parts = token.split(".")
    if len(parts) != 3:
        return None

    session_id, expires_raw, provided_sig = parts
    if not session_id or not expires_raw.isdigit() or not provided_sig:
        return None

    # Basic length/character check to avoid weird inputs.
    if len(session_id) < 16 or len(session_id) > 128:
        return None

    key = get_session_secret() if secret is None else secret
    payload = f"{session_id}.{expires_raw}"
    expected_sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_sig, provided_sig):
        return None

    expires_at = int(expires_raw)
    current = int(time.time()) if now is None else now
    if current >= expires_at:
        return None

    return Session(session_id=session_id, expires_at=expires_at)


def extract_session_from_headers(
    headers: Mapping[str, str] | None,
    secret: bytes | None = None,
    now: int | None = None,
) -> Session | None:
    """Extract and verify the SnapShare session cookie from HTTP headers."""
    if not headers:
        return None

    cookie_header = ""
    for key, value in headers.items():
        if key.lower() == "cookie" and value:
            cookie_header = value
            break

    if not cookie_header:
        return None

    for item in cookie_header.split(";"):
        name, sep, value = item.strip().partition("=")
        if sep and name == COOKIE_NAME:
            return verify_session_token(value.strip(), secret=secret, now=now)

    return None


def build_set_cookie_header(session: Session, secret: bytes | None = None) -> str:
    """Build a hardened Set-Cookie header value for API Gateway responses."""
    token = sign_session(session, secret=secret)
    max_age = get_session_ttl_seconds()
    parts = [
        f"{COOKIE_NAME}={token}",
        "HttpOnly",
        "SameSite=Strict",
        "Path=/",
        f"Max-Age={max_age}",
    ]
    if is_cookie_secure():
        parts.append("Secure")
    return "; ".join(parts)
