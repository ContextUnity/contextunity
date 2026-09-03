"""Disposable stdio server for real cross-process MCP admission tests."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from fastmcp import FastMCP

from contextunity.forge.mcp.capacity import (
    CapacitySettings,
    ForgeMcpCapacityMiddleware,
    McpCapacityAdmission,
)
from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware


def _positive_env(name: str) -> int:
    value = int(os.environ[name])
    if value < 1:
        raise RuntimeError(f"{name} must be positive")
    return value


server = FastMCP("forge-capacity-stdio-test", mask_error_details=True)
server.middleware.insert(0, ContextUnityMcpErrorMiddleware())
server.add_middleware(
    ForgeMcpCapacityMiddleware(
        McpCapacityAdmission(
            CapacitySettings(
                runtime_dir=Path(os.environ["CU_FORGE_MCP_RUNTIME_DIR"]),
                global_limit=_positive_env("CU_FORGE_MCP_CAPACITY_GLOBAL"),
                heavy_limit=_positive_env("CU_FORGE_MCP_CAPACITY_HEAVY"),
                long_poll_limit=_positive_env("CU_FORGE_MCP_CAPACITY_LONG_POLL"),
            )
        )
    )
)


async def _hold(call_id: str, ready_dir: str, release_path: str) -> dict[str, str]:
    ready = Path(ready_dir)
    ready.mkdir(mode=0o700, parents=True, exist_ok=True)
    (ready / call_id).write_text(call_id, encoding="utf-8")
    release = Path(release_path)
    death_path = os.environ.get("CU_FORGE_MCP_CAPACITY_TEST_DEATH_PATH")
    while not release.exists():
        if death_path is not None and Path(death_path).exists():
            os._exit(23)
        await asyncio.sleep(0.01)
    return {"call_id": call_id}


@server.tool
async def get_doc_job_status(call_id: str, ready_dir: str, release_path: str) -> dict[str, str]:
    """Hold one admitted standard call until the harness releases it."""
    return await _hold(call_id, ready_dir, release_path)


@server.tool
async def ast_grep_search(call_id: str, ready_dir: str, release_path: str) -> dict[str, str]:
    """Hold one admitted heavy call until the harness releases it."""
    return await _hold(call_id, ready_dir, release_path)


@server.tool
async def code_map_query(call_id: str, ready_dir: str, release_path: str) -> dict[str, str]:
    """Hold one snapshot-query-shaped request for global admission sequencing tests."""
    return await _hold(call_id, ready_dir, release_path)


@server.tool
async def read_workspace_job_events(
    call_id: str,
    ready_dir: str,
    release_path: str,
) -> dict[str, str]:
    """Hold one admitted long-poll call until the harness releases it."""
    return await _hold(call_id, ready_dir, release_path)


if __name__ == "__main__":
    server.run("stdio", show_banner=False)
