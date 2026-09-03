"""Nonblocking Code Map admission coverage for session checkpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import workspace_config

from contextunity.forge.workspace import code_map_query as code_map_query_owner

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_session_checkpoint_enqueues_code_map_without_claiming_freshness(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))

    def synchronous_build_forbidden(_root: Path, _database: Path, *, force: bool) -> None:
        del force
        pytest.fail("checkpoint must not build synchronously")

    monkeypatch.setattr(code_map_query_owner.index_builder, "build", synchronous_build_forbidden)

    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "queued"
    assert receipt.code_map.job_id is not None
    assert receipt.code_map.doctor_ok is None
    assert receipt.terminal_state == "pending"
