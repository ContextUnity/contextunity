"""Public Code Map build admission contracts."""

from __future__ import annotations

from pathlib import Path
from typing import Never

import pytest
from support.workspace_mcp_fixtures import workspace_config

from contextunity.forge.workspace import code_map_query as code_map_query_owner

pytest_plugins = ("support.workspace_mcp_fixtures",)


def reject_direct_build(*_args: object, **_kwargs: object) -> Never:
    raise AssertionError("direct build")


def test_code_map_build_enqueues_durable_work_without_direct_publication(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    monkeypatch.setattr(code_map_query_owner.index_builder, "build", reject_direct_build)

    request = tools.code_map_build(force=False)
    status = tools.get_workspace_job_status(request.job_id)

    assert request.state == "queued"
    assert request.workspace_id == status.workspace_id
    assert request.revision == status.revision
    assert request.subscription_tool == "subscribe_workspace_job"
    assert status.state == "queued"
    assert "database_path" not in request.model_dump()
    assert not (workspace / "docs" / "generated" / "code-map.sqlite").exists()
