from __future__ import annotations

import os
from unittest.mock import patch

from click.testing import CliRunner

from gflow_cli.cli import main
from gflow_cli.config import reset_settings


def test_serve_requires_studio_password(monkeypatch) -> None:
    monkeypatch.delenv("GFLOW_GUI_ADMIN_PASSWORD", raising=False)
    reset_settings()

    result = CliRunner().invoke(main, ["serve"])

    assert result.exit_code == 11
    assert "GFLOW_GUI_ADMIN_PASSWORD" in result.output


def test_serve_runs_full_studio_app(monkeypatch) -> None:
    monkeypatch.setenv("GFLOW_GUI_ADMIN_PASSWORD", "correct horse battery")
    reset_settings()

    with patch("gflow_cli.ui.server.run_server") as run_server:
        result = CliRunner().invoke(main, ["serve", "--profile", "studio-test"])

    assert result.exit_code == 0
    run_server.assert_called_once_with(host="127.0.0.1", port=8000)
    assert "Haizhu GFlow Studio" in result.output
    assert os.environ.get("GFLOW_CLI_PROFILE") is None


def test_nonlocal_serve_also_requires_daemon_token(monkeypatch) -> None:
    monkeypatch.setenv("GFLOW_GUI_ADMIN_PASSWORD", "correct horse battery")
    monkeypatch.delenv("GFLOW_DAEMON_TOKEN", raising=False)
    reset_settings()

    result = CliRunner().invoke(main, ["serve", "--host", "0.0.0.0"])

    assert result.exit_code == 11
    assert "GFLOW_DAEMON_TOKEN" in result.output
