from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

SESSION_COOKIE_NAME = "gflow_studio_session"
_SESSION_VERSION = "v1"
_KEY_SALT = b"gflow-studio-session-v1"
_WEAK_PASSWORDS = {
    "administrator",
    "adminpassword",
    "change-me",
    "changeme1234",
    "password12345",
}


def validate_admin_password(password: str | None) -> str:
    """Validate the server-side Studio administrator password."""
    value = password.strip() if password else ""
    if len(value) < 12 or value.casefold() in _WEAK_PASSWORDS:
        msg = "Studio administrator password must contain at least 12 non-default characters"
        raise ValueError(msg)
    return value


def password_matches(candidate: str, expected: str) -> bool:
    """Compare passwords without leaking early mismatch position or length."""
    candidate_hash = hashlib.sha256(candidate.encode("utf-8")).digest()
    expected_hash = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(candidate_hash, expected_hash)


def _urlsafe_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _urlsafe_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class SessionManager:
    """Issue and verify stateless HMAC-signed administrator sessions."""

    def __init__(self, admin_password: str, ttl_seconds: int) -> None:
        password = validate_admin_password(admin_password)
        self._ttl_seconds = ttl_seconds
        self._key = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            _KEY_SALT,
            120_000,
        )

    def issue(self, *, now: int | None = None, nonce: str | None = None) -> str:
        issued_at = int(time.time()) if now is None else now
        expires_at = issued_at + self._ttl_seconds
        session_nonce = nonce or secrets.token_urlsafe(18)
        payload = f"{_SESSION_VERSION}:{expires_at}:{session_nonce}".encode()
        encoded = _urlsafe_encode(payload)
        signature = hmac.new(self._key, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{encoded}.{signature}"

    def verify(self, token: str | None, *, now: int | None = None) -> bool:
        if not token:
            return False
        try:
            encoded, signature = token.split(".", maxsplit=1)
            expected = hmac.new(self._key, encoded.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                return False
            version, expires_raw, nonce = _urlsafe_decode(encoded).decode("utf-8").split(":", 2)
            if version != _SESSION_VERSION or not nonce:
                return False
            current = int(time.time()) if now is None else now
            return current <= int(expires_raw)
        except (UnicodeDecodeError, ValueError, TypeError):
            return False
