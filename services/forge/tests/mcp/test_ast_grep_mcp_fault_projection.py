"""Public stdio projection contracts for AST-search execution faults."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError
from support.canonical_git import CanonicalGit
from support.workspace_mcp_fixtures import build_code_map_for_test, workspace_config

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fault", "expected_payload", "secret"),
    [
        (
            "invalid-argument",
            '{"error_code":"FORGE_LOCAL_EVIDENCE_INVALID_ARGUMENT",'
            '"message":"ast-grep rejected the structural pattern","retryable":false}',
            "invalid-pattern-secret",
        ),
        (
            "unavailable",
            '{"error_code":"FORGE_LOCAL_EVIDENCE_UNAVAILABLE",'
            '"message":"ast-grep is unavailable for local evidence search",'
            '"remedy":"Retry after restoring the reported local dependency.",'
            '"retryable":true}',
            "missing-executable-secret",
        ),
        (
            "malformed-output",
            '{"error_code":"FORGE_LOCAL_EVIDENCE_INVARIANT",'
            '"message":"ast-grep returned invalid JSON stream output","retryable":false}',
            "malformed-output-secret",
        ),
    ],
)
async def test_stdio_ast_grep_faults_project_typed_sanitized_payloads(
    fault: str,
    expected_payload: str,
    secret: str,
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One real local-MCP request maps each external AST fault without leaking it."""
    from contextunity.forge.workspace import service

    source = workspace / "services" / "demo" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def sample() -> None:\n    return None\n", encoding="utf-8")
    git = CanonicalGit.at(workspace)
    git.seed_isolated_cli()
    git.restore_real_run_git(monkeypatch)
    monkeypatch.setattr(service, "get_config", lambda: workspace_config(workspace))
    database = build_code_map_for_test(service)
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(workspace.parent / "runtime"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "2",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
            "CU_TEST_AST_GREP_FAULT": fault,
        }
    )
    helper = Path(__file__).parents[1] / "support" / "workspace_stdio_server.py"

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        with pytest.raises(ToolError) as captured:
            await client.call_tool(
                "ast_grep_search",
                {
                    "pattern": "def $NAME($$$) -> $TYPE: $$$",
                    "language": "python",
                    "paths": ["services/demo"],
                },
            )

    assert str(captured.value) == expected_payload
    assert secret not in str(captured.value)
    assert "services/demo" not in str(captured.value)
