"""Fast fail-closed and static CLI command contracts."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from typer.testing import CliRunner

runner = CliRunner()
_UNREACHABLE_BRAIN_URL = "127.0.0.1:1"


def test_tenant_list_fails_closed_without_token(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from contextunity.cli.main import app

    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "no-credentials.json"))

    result = runner.invoke(app, ["tenant", "list", "--url", _UNREACHABLE_BRAIN_URL])
    assert result.exit_code != 0
    assert result.exception is not None
    assert "Unknown operator profile 'local'" in str(result.exception)


def test_debug_commands_import_no_storage_redis_or_exporter_fallback() -> None:
    from contextunity.cli.commands import debug

    source = Path(debug.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module is not None}
    forbidden_prefixes = ("contextunity.brain.storage", "redis", "opentelemetry", "langfuse")
    assert not {module for module in imported if module.startswith(forbidden_prefixes)}
