"""Cross-process reset and admission evidence for the public local MCP CLI."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol, runtime_checkable

import pytest
from contextunity.cli.commands import local_mcp
from contextunity.cli.local import mcp_reset
from contextunity.cli.local.mcp_brain_state import BrainRuntimeInspection
from contextunity.core.narrowing import as_json_dict
from fastmcp.client import Client, PythonStdioTransport

_WORKSPACE_ID = "a" * 24

pytestmark = pytest.mark.forge_mcp


@pytest.fixture
def reset_config_caches_with_valid_idle_poll(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate cached CLI and Forge config from aggregate-suite environment overrides."""
    from contextunity.cli.config import reset_cli_config
    from contextunity.forge.config import reset_config

    monkeypatch.setenv("CU_FORGE_JOBS_IDLE_POLL_MS", "50")
    reset_cli_config()
    reset_config()
    yield
    reset_config()
    reset_cli_config()


class _ToolCallResult(Protocol):
    """Public result surface shared by FastMCP v4 tool calls."""

    @property
    def data(self) -> object: ...

    @property
    def structured_content(self) -> object | None: ...


@runtime_checkable
class _RootResultData(Protocol):
    """Pydantic RootModel data returned for some FastMCP structured tool results."""

    @property
    def root(self) -> object: ...


def _tool_data(result: _ToolCallResult) -> dict[str, object]:
    """Normalize stable FastMCP structured content with a data fallback."""
    candidate = result.structured_content
    if candidate is None:
        candidate = result.data
    if isinstance(candidate, _RootResultData):
        candidate = candidate.root
    return {key: value for key, value in as_json_dict(candidate).items()}


def _object_value(payload: dict[str, object], key: str) -> dict[str, object]:
    """Read one required structured object without assuming a vendor result shape."""
    value = payload.get(key)
    try:
        return {nested_key: nested_value for nested_key, nested_value in as_json_dict(value).items()}
    except TypeError as error:
        raise AssertionError(f"FastMCP tool result field {key!r} must be an object") from error


def _create_admission_state(runtime: Path) -> Path:
    admission = runtime / "mcp-admission"
    admission.mkdir(mode=0o700)
    names = {
        "profile.lock",
        "global-00.lock",
        "heavy-00.lock",
        "long-poll-00.lock",
        f"workspace-{_WORKSPACE_ID}.queue.lock",
        f"workspace-{_WORKSPACE_ID}.execute.lock",
        f"workspace-{_WORKSPACE_ID}.ticket-00000000000000000001-1-1-{'b' * 32}",
    }
    for name in names:
        path = admission / name
        path.write_bytes(b"")
        path.chmod(0o600)
    return admission


@pytest.mark.integration
@pytest.mark.asyncio
async def test_reset_command_allows_fresh_stdio_admission_for_each_resource_class(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_config_caches_with_valid_idle_poll: None,
    unused_tcp_port: int,
) -> None:
    """A reset admits a fresh production local-MCP server with its closed 22-tool catalog."""
    from contextunity.forge.config import ForgeConfig
    from contextunity.forge.mcp.capacity import TOOL_RESOURCE_CLASSES
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.identity import resolve_workspace

    checkout = tmp_path / "checkout"
    source = checkout / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    for command in (
        ("git", "init"),
        ("git", "config", "user.email", "test@example.invalid"),
        ("git", "config", "user.name", "Test"),
        ("git", "add", "."),
        ("git", "commit", "-m", "initial"),
    ):
        subprocess.run(command, cwd=checkout, check=True, capture_output=True, text=True)
    runtime_base = tmp_path / "runtime-base"
    runtime = runtime_base / f"contextunity-{os.getuid()}"
    runtime.mkdir(parents=True, mode=0o700)
    brain_endpoint = f"127.0.0.1:{unused_tcp_port}"
    config = ForgeConfig(
        monorepo_root=str(checkout),
        workspace_root=str(tmp_path),
        local_evidence_cache_root=str(tmp_path / "cache"),
        mcp_runtime_dir=str(runtime),
    )
    workspace = resolve_workspace(config, cache_root=Path(config.workspace_cache_root))
    database = workspace.cache_dir / "code-map.sqlite"
    index_builder.build(checkout, database, force=True)

    def cli_config() -> SimpleNamespace:
        return SimpleNamespace(forge=SimpleNamespace(mcp_brain_runtime_dir=runtime))

    def inspection(_endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
        assert runtime_dir == runtime
        return {
            "endpoint": brain_endpoint,
            "manifest_path": str(runtime / "state.json"),
            "validation": "missing",
            "managed_identity": None,
            "borrower_identities": (),
            "linked_process_identities": (),
        }

    monkeypatch.setattr(mcp_reset, "get_cli_config", cli_config)
    monkeypatch.setattr(mcp_reset, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(mcp_reset, "local_mcp_brain_url", lambda: brain_endpoint)
    monkeypatch.setattr(mcp_reset, "inspect_brain_runtime", inspection)

    def state_path(_endpoint: str, *, runtime_dir: Path) -> Path:
        return runtime_dir / "mcp-brain-0000000000000000.json"

    monkeypatch.setattr(mcp_reset, "runtime_state_path", state_path)
    _create_admission_state(runtime)
    local_mcp.local_mcp_reset_command(yes=True)
    launcher = tmp_path / "local_mcp.py"
    launcher.write_text("from contextunity.cli.main import app\n\napp()\n", encoding="utf-8")
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(checkout),
            "FORGE_WORKSPACE_ROOT": str(tmp_path),
            "FORGE_WORKSPACE_CACHE_ROOT": str(tmp_path / "cache"),
            "CU_FORGE_MCP_RUNTIME_BASE_DIR": str(runtime_base),
            "CU_FORGE_MCP_BRAIN_PORT": str(unused_tcp_port),
            "CU_BRAIN_SQLITE_PATH": str(tmp_path / "brain.sqlite3"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "4",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_FORGE_JOBS_IDLE_POLL_MS": "50",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
            "CU_TEST_FAKE_DOCS_BRAIN": "1",
            "FORGE_WORKSPACE_TOOLS_ENABLED": "true",
        }
    )

    async with Client(
        PythonStdioTransport(
            launcher,
            args=["local", "mcp"],
            python_cmd=sys.executable,
            env=environment,
            cwd=str(checkout),
        ),
        timeout=10,
    ) as client:
        assert {tool.name for tool in await client.list_tools()} == set(TOOL_RESOURCE_CLASSES)
        workspace_result = await client.call_tool(
            "code_map_inspect",
            {"selector": "function:example", "refresh": "never"},
            timeout=2,
        )
        workspace_data = _tool_data(workspace_result)
        assert _object_value(workspace_data, "result")
        heavy_result = await client.call_tool(
            "ast_grep_search",
            {"construct": "function", "name": "example", "language": "python", "paths": ["packages/core/example.py"]},
            timeout=2,
        )
        assert _tool_data(heavy_result)["match_count"] == 1
        fast_result = await client.call_tool("code_map_build", {"force": False}, timeout=2)
        fast_data = _tool_data(fast_result)
        job_id = fast_data["job_id"]
        assert isinstance(job_id, str)
        subscription = await client.call_tool(
            "subscribe_workspace_job",
            {"job_id": job_id, "consumer_key": "reset-integration"},
            timeout=2,
        )
        subscription_data = _tool_data(subscription)
        subscription_id = subscription_data["subscription_id"]
        assert isinstance(subscription_id, str)
        long_poll_result = await client.call_tool(
            "read_workspace_job_events",
            {"subscription_id": subscription_id, "wait_ms": 0},
            timeout=2,
        )
        long_poll_data = _tool_data(long_poll_result)
        assert long_poll_data["subscription_id"] == subscription_id
        brain_result = await client.call_tool("search_docs", {"query": "example"}, timeout=2)
        brain_data = _tool_data(brain_result)
        assert isinstance(brain_data["result_count"], int)
