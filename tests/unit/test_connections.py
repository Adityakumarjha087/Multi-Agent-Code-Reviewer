"""MCP server launch parameters keep each child process to the least privilege it needs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from prreview.config import GitHubSettings
from prreview.review.connections import ConnectionSettings, _server_params


@pytest.fixture
def parent_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_API_KEY", "sk-secret")
    monkeypatch.setenv("GITHUB_WRITE_TOKEN", "write-secret")
    monkeypatch.setenv("SANDBOX_IMAGE", "sandbox:test")
    monkeypatch.setenv("WORKSPACE_MAX_MB", "50")
    monkeypatch.setenv("UNRELATED", "x")


def test_child_env_forwards_only_sandbox_and_workspace_settings(parent_env: None, tmp_path: Path) -> None:
    github = GitHubSettings(github_read_token="read-token", github_write_token="write-secret", _env_file=None)
    params = _server_params("prreview.mcp_servers.github_read", github, tmp_path, {})
    assert params.env["SANDBOX_IMAGE"] == "sandbox:test"
    assert params.env["WORKSPACE_MAX_MB"] == "50"
    assert params.env["GITHUB_READ_TOKEN"] == "read-token"
    for leaked in ("MODEL_API_KEY", "GITHUB_WRITE_TOKEN", "UNRELATED"):
        assert leaked not in params.env


def test_workspace_root_is_set_and_overrides_the_inherited_value(
    parent_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("WORKSPACE_ROOT", "/somewhere/else")
    params = _server_params("prreview.mcp_servers.search_server", GitHubSettings(_env_file=None), tmp_path, {})
    assert params.env["WORKSPACE_ROOT"] == str(tmp_path)
    assert params.cwd == str(tmp_path)


def test_server_runs_as_a_stdio_module_with_the_current_interpreter(tmp_path: Path) -> None:
    params = _server_params("prreview.mcp_servers.search_server", GitHubSettings(_env_file=None), tmp_path, {})
    assert params.command == sys.executable
    assert params.args == ["-m", "prreview.mcp_servers.search_server", "--transport", "stdio"]


def test_read_token_is_left_out_when_not_configured(parent_env: None, tmp_path: Path) -> None:
    params = _server_params("prreview.mcp_servers.github_read", GitHubSettings(_env_file=None), tmp_path, {})
    assert "GITHUB_READ_TOKEN" not in params.env


def test_extra_env_is_added_for_the_server(tmp_path: Path) -> None:
    params = _server_params("m", GitHubSettings(_env_file=None), tmp_path, {"EXTRA": "1"})
    assert params.env["EXTRA"] == "1"


def test_sandbox_is_enabled_by_default_without_a_url() -> None:
    settings = ConnectionSettings(_env_file=None)
    assert settings.enable_sandbox is True
    assert settings.sandbox_mcp_url is None
