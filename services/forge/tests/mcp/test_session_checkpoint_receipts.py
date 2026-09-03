"""Public receipt behavior for stdio-only session checkpoints."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_str, as_str_list, object_attr
from fastmcp.client import Client, PythonStdioTransport
from support.canonical_git import CanonicalGit
from support.workspace_mcp_fixtures import (
    assert_accepted_documentation_receipt,
    build_code_map_for_test,
    workspace_config,
)

from contextunity.forge.jobs.runtime import open_job_repository

pytest_plugins = ("support.workspace_mcp_fixtures",)


def _checkpoint_stdio_environment(
    workspace: Path,
    database: Path,
    *,
    producer_failure: bool = False,
) -> dict[str, str]:
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(workspace.parent / "runtime"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
        }
    )
    if producer_failure:
        environment["CU_TEST_SESSION_CHECKPOINT_PRODUCER_FAILURE"] = "1"
    return environment


@pytest.mark.asyncio
async def test_stdio_session_checkpoint_pairs_source_and_documentation_receipts(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The registered public tool couples source refresh and document queue receipts."""
    from contextunity.forge.workspace import service as tools

    CanonicalGit.at(workspace).seed_isolated_cli()
    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    document = workspace / "docs" / "architecture" / "local-evidence.md"
    document.parent.mkdir(parents=True)
    document.write_text("# Local evidence\n", encoding="utf-8")
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    database = build_code_map_for_test(tools)
    server = Path(__file__).parents[1] / "support" / "session_checkpoint_stdio_server.py"

    async with Client(
        PythonStdioTransport(
            server,
            python_cmd=sys.executable,
            env=_checkpoint_stdio_environment(workspace, database),
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=10,
    ) as client:
        result = await client.call_tool(
            "session_checkpoint",
            {
                "expected_paths": [
                    "services/demo/example.py",
                    "docs/architecture/local-evidence.md",
                ]
            },
        )
        receipt = object_attr(result, "data")
        code_map = object_attr(receipt, "code_map")
        documentation = object_attr(receipt, "documentation")
        code_map_job_id = as_str(object_attr(code_map, "job_id"))
        documentation_job_ids = as_str_list(object_attr(documentation, "job_ids"))
        code_map_status_result = await client.call_tool(
            "get_workspace_job_status", {"job_id": code_map_job_id}
        )
        documentation_status_result = await client.call_tool(
            "get_workspace_job_status", {"job_id": documentation_job_ids[0]}
        )

    assert object_attr(result, "is_error") is False
    assert as_str(object_attr(receipt, "terminal_state")) == "pending"
    assert as_str(object_attr(code_map, "status")) == "queued"
    assert code_map_job_id
    assert as_str(object_attr(documentation, "status")) == "queued"
    assert as_str_list(object_attr(documentation, "paths")) == [
        f"{workspace.name}/docs/architecture/local-evidence.md",
        f"{workspace.name}/services/demo/example.py",
    ]
    assert len(documentation_job_ids) == 1
    assert len(as_str_list(object_attr(documentation, "subscription_ids"))) == 1
    for job_id, expected_kind, status_result in (
        (code_map_job_id, "workspace.code_map.refresh.v1", code_map_status_result),
        (documentation_job_ids[0], "docs.refresh.v1", documentation_status_result),
    ):
        status = object_attr(status_result, "data")
        assert object_attr(status_result, "is_error") is False
        assert as_str(object_attr(status, "job_id")) == job_id
        assert as_str(object_attr(status, "workspace_id")) == as_str(
            object_attr(receipt, "workspace_id")
        )
        assert as_str(object_attr(status, "kind")) == expected_kind
        assert as_str(object_attr(status, "state")) == "queued"


@pytest.mark.asyncio
async def test_stdio_session_checkpoint_fails_closed_and_sanitizes_producer_failure(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The registered public tool exposes typed blockers without producer details."""
    from contextunity.forge.workspace import service as tools

    CanonicalGit.at(workspace).seed_isolated_cli()
    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    document = workspace / "docs" / "architecture" / "local-evidence.md"
    document.parent.mkdir(parents=True)
    document.write_text("# Local evidence\n", encoding="utf-8")
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    database = build_code_map_for_test(tools)
    server = Path(__file__).parents[1] / "support" / "session_checkpoint_stdio_server.py"

    async with Client(
        PythonStdioTransport(
            server,
            python_cmd=sys.executable,
            env=_checkpoint_stdio_environment(workspace, database, producer_failure=True),
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=10,
    ) as client:
        result = await client.call_tool("session_checkpoint", {})

    receipt = object_attr(result, "data")
    assert object_attr(result, "is_error") is False
    assert as_str(object_attr(receipt, "terminal_state")) == "blocked"
    code_map = object_attr(receipt, "code_map")
    documentation = object_attr(receipt, "documentation")
    assert as_str(object_attr(code_map, "status")) == "blocked"
    assert object_attr(code_map, "job_id") is None
    assert as_str(object_attr(documentation, "status")) == "blocked"
    assert as_str_list(object_attr(documentation, "job_ids")) == []
    assert object_attr(receipt, "jobs") == []
    blockers = as_str_list(object_attr(receipt, "blockers"))
    assert blockers == [
        "Code Map refresh failed: FORGE_JOB_STORAGE",
        "Documentation queue refresh failed: FORGE_JOB_STORAGE",
    ]
    assert "secret producer database path" not in str(blockers)
    local_workspace = tools.current_workspace()
    repository = open_job_repository(local_workspace)
    claim = repository.claim(
        workspace_id=local_workspace.workspace_id,
        owner="checkpoint-receipt",
    )
    assert claim is None


def test_session_checkpoint_rebuilds_source_index_and_queues_document_refresh(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import service as tools

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")

    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    receipt = tools.session_checkpoint()

    assert receipt.code_map.status == "queued"
    assert receipt.code_map.job_id is not None
    assert receipt.code_map.doctor_ok is None
    assert receipt.documentation.status == "queued"
    assert receipt.documentation.paths == [f"{workspace.name}/services/demo/example.py"]
    assert receipt.terminal_state == "pending"
    assert_accepted_documentation_receipt(tools, receipt)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("first_producer_failure", "expected_reused"),
    [(False, True), (True, False)],
    ids=["reuse-accepted-receipt", "retry-blocked-receipt"],
)
async def test_fresh_stdio_process_reuses_or_retries_checkpoint(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    first_producer_failure: bool,
    expected_reused: bool,
) -> None:
    """Fresh stdio servers either reuse accepted work or retry an unpersisted failure."""
    from contextunity.forge.workspace import service as tools

    CanonicalGit.at(workspace).seed_isolated_cli()
    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> str:\n    return 'ok'\n", encoding="utf-8")
    document = workspace / "docs" / "architecture" / "local-evidence.md"
    document.parent.mkdir(parents=True)
    document.write_text("# Local evidence\n", encoding="utf-8")
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    database = build_code_map_for_test(tools)
    server = Path(__file__).parents[1] / "support" / "session_checkpoint_stdio_server.py"

    async def checkpoint(producer_failure: bool):
        async with Client(
            PythonStdioTransport(
                server,
                python_cmd=sys.executable,
                env=_checkpoint_stdio_environment(
                    workspace, database, producer_failure=producer_failure
                ),
                cwd=str(Path(__file__).parents[3]),
            ),
            timeout=10,
        ) as client:
            return await client.call_tool(
                "session_checkpoint",
                {
                    "expected_paths": [
                        "services/demo/example.py",
                        "docs/architecture/local-evidence.md",
                    ]
                },
            )

    first = await checkpoint(first_producer_failure)
    second = await checkpoint(False)
    first_receipt = object_attr(first, "data")
    second_receipt = object_attr(second, "data")

    assert object_attr(first, "is_error") is False
    assert object_attr(second, "is_error") is False
    assert as_str(object_attr(second_receipt, "terminal_state")) == "pending"
    assert object_attr(second_receipt, "reused") is expected_reused
    assert as_str(object_attr(object_attr(second_receipt, "code_map"), "status")) == "queued"
    assert as_str(object_attr(object_attr(second_receipt, "documentation"), "status")) == "queued"
    assert as_str(object_attr(second_receipt, "changed_set_fingerprint")) == as_str(
        object_attr(first_receipt, "changed_set_fingerprint")
    )
    if first_producer_failure:
        assert as_str(object_attr(first_receipt, "terminal_state")) == "blocked"
        assert as_str(object_attr(object_attr(first_receipt, "code_map"), "status")) == "blocked"
        first_documentation = object_attr(first_receipt, "documentation")
        assert as_str(object_attr(first_documentation, "status")) == "blocked"
        assert as_str_list(object_attr(first_documentation, "job_ids")) == []
    else:
        first_code_map = object_attr(first_receipt, "code_map")
        second_code_map = object_attr(second_receipt, "code_map")
        first_documentation = object_attr(first_receipt, "documentation")
        second_documentation = object_attr(second_receipt, "documentation")
        assert as_str(object_attr(first_receipt, "terminal_state")) == "pending"
        assert as_str(object_attr(second_code_map, "job_id")) == as_str(
            object_attr(first_code_map, "job_id")
        )
        assert as_str_list(object_attr(second_documentation, "job_ids")) == as_str_list(
            object_attr(first_documentation, "job_ids")
        )
