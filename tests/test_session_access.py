"""Unit tests for src/session_service.py."""

from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from session_service import (  # noqa: E402
    COOKIE_NAME,
    SessionConfigError,
    build_set_cookie_header,
    create_session,
    extract_session_from_headers,
    refresh_session,
    sign_session,
    verify_session_token,
)

TEST_SECRET = b"unit-test-secret-key-not-for-production"


def test_create_sign_and_verify_session(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", TEST_SECRET.decode())
    now = 1_700_000_000
    session = create_session(now=now)
    token = sign_session(session, secret=TEST_SECRET)

    verified = verify_session_token(token, secret=TEST_SECRET, now=now + 60)
    assert verified is not None
    assert verified.session_id == session.session_id
    assert verified.storage_key_hash != session.session_id
    assert len(verified.storage_key_hash) == 64


def test_expired_session_rejected(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", TEST_SECRET.decode())
    monkeypatch.setenv("SESSION_TTL_SECONDS", "60")
    now = 1_700_000_000
    session = create_session(now=now)
    token = sign_session(session, secret=TEST_SECRET)

    assert verify_session_token(token, secret=TEST_SECRET, now=now + 61) is None


def test_tampered_session_rejected(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", TEST_SECRET.decode())
    session = create_session(now=1_700_000_000)
    token = sign_session(session, secret=TEST_SECRET)
    tampered = token[:-2] + ("aa" if not token.endswith("aa") else "bb")

    assert verify_session_token(tampered, secret=TEST_SECRET, now=1_700_000_010) is None


def test_wrong_secret_rejected(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", TEST_SECRET.decode())
    session = create_session(now=1_700_000_000)
    token = sign_session(session, secret=TEST_SECRET)

    assert verify_session_token(token, secret=b"different-secret", now=1_700_000_010) is None


def test_missing_secret_raises_config_error(monkeypatch):
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    session = create_session()
    with pytest.raises(SessionConfigError):
        sign_session(session)


def test_extract_cookie_case_insensitive_header(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", TEST_SECRET.decode())
    now = int(time.time())
    session = create_session(now=now)
    token = sign_session(session, secret=TEST_SECRET)
    headers = {"cookie": f"other=1; {COOKIE_NAME}={token}; foo=bar"}

    extracted = extract_session_from_headers(headers, secret=TEST_SECRET, now=now + 1)
    assert extracted is not None
    assert extracted.session_id == session.session_id


def test_refresh_preserves_session_id(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", TEST_SECRET.decode())
    monkeypatch.setenv("SESSION_TTL_SECONDS", "120")
    s1 = create_session(now=1_700_000_000)
    s2 = refresh_session(s1, now=1_700_000_050)
    assert s2.session_id == s1.session_id
    assert s2.expires_at > s1.expires_at


def test_set_cookie_header_flags(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", TEST_SECRET.decode())
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    session = create_session()
    header = build_set_cookie_header(session, secret=TEST_SECRET)

    assert f"{COOKIE_NAME}=" in header
    assert "HttpOnly" in header
    assert "SameSite=Strict" in header
    assert "Path=/" in header
    assert "Secure" in header
