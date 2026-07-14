from __future__ import annotations

import pytest

from gflow_cli.ui.auth import SessionManager, password_matches, validate_admin_password


def test_password_comparison_is_exact() -> None:
    assert password_matches("correct horse battery", "correct horse battery") is True
    assert password_matches("correct horse batter", "correct horse battery") is False


@pytest.mark.parametrize(
    "password",
    ["short", "change-me", "password12345", "administrator"],
)
def test_admin_password_rejects_weak_values(password: str) -> None:
    with pytest.raises(ValueError, match="administrator password"):
        validate_admin_password(password)


def test_session_cookie_round_trip_and_expiry() -> None:
    manager = SessionManager("correct horse battery", ttl_seconds=3600)
    token = manager.issue(now=1_000, nonce="fixed-nonce")

    assert manager.verify(token, now=4_599) is True
    assert manager.verify(token, now=4_601) is False


def test_session_cookie_tampering_is_rejected() -> None:
    manager = SessionManager("correct horse battery", ttl_seconds=3600)
    token = manager.issue(now=1_000, nonce="fixed-nonce")
    replacement = "A" if token[-1] != "A" else "B"

    assert manager.verify(token[:-1] + replacement, now=1_001) is False
    assert SessionManager("another secure password", 3600).verify(token, now=1_001) is False
