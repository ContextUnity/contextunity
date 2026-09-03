"""Request-deadline regressions for local Code Map workspace operations."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest


@pytest.mark.asyncio
async def test_snapshot_timeout_cleans_temporary_tree_and_next_request_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A snapshot check aborts its owned copy and leaves no state for the next request."""
    from contextunity.forge.workspace import code_map_request
    from contextunity.forge.workspace import source_snapshot as snapshots
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError
    from contextunity.forge.workspace.source_snapshot import source_snapshot

    root = tmp_path / "workspace"
    cache = tmp_path / "cache"
    source = root / "services" / "demo" / "source.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    clock = [0.0]
    original_read = snapshots.os.read

    def expire_after_read(descriptor: int, size: int) -> bytes:
        chunk = original_read(descriptor, size)
        clock[0] = 2.0
        return chunk

    def snapshot_hash() -> str:
        with source_snapshot(
            root,
            ["services/demo/source.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=1024,
            max_total_bytes=1024,
            check=code_map_request.require_workspace_request_remaining,
        ) as snapshot:
            return snapshot.corpus_hash

    monkeypatch.setattr(code_map_request, "_QUERY_DEADLINE_SECONDS", 1.0)
    monkeypatch.setattr(code_map_request.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(snapshots.os, "read", expire_after_read)

    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await code_map_request.run_workspace_request(snapshot_hash)

    assert not tuple(cache.glob(".source-snapshot.*"))
    clock[0] = 0.0
    monkeypatch.setattr(snapshots.os, "read", original_read)

    assert await code_map_request.run_workspace_request(snapshot_hash)


@pytest.mark.asyncio
async def test_code_map_wrapper_does_not_create_a_new_budget_after_preflight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The production wrapper shares its request deadline with Code Map verification."""
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_request, code_map_verification, service

    clock = [0.0]
    checks: list[Callable[[], None]] = []
    operation_started = False

    async def expire_preflight(
        _workspace: object, *, check: Callable[[], None], request: object
    ) -> object:
        del request
        checks.append(check)
        check()
        clock[0] = 2.0
        check()
        raise AssertionError("expired verification must not return")

    def code_map_inspect(
        *,
        selector: str,
        context_lines: int = 2,
        limit: int = 40,
        refresh: Literal["auto", "force", "never"] = "auto",
    ) -> str:
        nonlocal operation_started
        del selector, context_lines, limit, refresh
        operation_started = True
        return "unexpected operation result"

    monkeypatch.setattr(code_map_request, "_QUERY_DEADLINE_SECONDS", 1.0)
    monkeypatch.setattr(code_map_request.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(code_map_verification, "verify", expire_preflight)
    monkeypatch.setattr(service, "current_workspace", lambda: object())

    monkeypatch.setattr(service, "code_map_inspect", code_map_inspect)
    mcp = FastMCP("workspace-deadline")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        with pytest.raises(ToolError):
            await client.call_tool(
                "code_map_inspect",
                {"selector": "function:target", "refresh": "auto"},
            )

    assert checks
    assert operation_started is False


@pytest.mark.asyncio
async def test_refresh_never_skips_live_generation_preflight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that fingerprints a dirty worktree before a stale read."""
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_verification

    async def unexpected_verification(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("refresh=never must not verify the live source generation")

    def code_map_explain(*, refresh: Literal["auto", "force", "never"] = "auto") -> str:
        return refresh

    monkeypatch.setattr(code_map_verification, "verify", unexpected_verification)
    monkeypatch.setattr(workspace_tools.workspace_service, "code_map_explain", code_map_explain)
    mcp = FastMCP("refresh-never")
    workspace_tools.register(mcp)

    async with Client(mcp) as client:
        result = await client.call_tool("code_map_explain", {"refresh": "never"})

    assert result.structured_content is not None
    assert result.structured_content["result"] == "never"
