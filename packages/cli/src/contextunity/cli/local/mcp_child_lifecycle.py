"""Parent-liveness fence shared by local MCP child processes."""

from __future__ import annotations

import asyncio
import os
from typing import Final

from contextunity.core.config import get_env
from contextunity.core.exceptions import ConfigurationError

LOCAL_MCP_LAUNCHER_PID_ENV: Final = "CU_FORGE_LOCAL_MCP_LAUNCHER_PID"


def launcher_parent_pid() -> int | None:
    """Return the owning launcher PID when supplied by the local MCP launcher."""
    value = (get_env(LOCAL_MCP_LAUNCHER_PID_ENV) or "").strip()
    if not value:
        return None
    try:
        parent_pid = int(value)
    except ValueError as error:
        raise ConfigurationError("Local MCP worker launcher identity is invalid") from error
    if parent_pid <= 1:
        raise ConfigurationError("Local MCP worker launcher identity is invalid")
    return parent_pid


async def wait_for_launcher_exit(parent_pid: int) -> None:
    """Fail a child after its owning local-MCP launcher is reaped."""
    while os.getppid() == parent_pid:
        await asyncio.sleep(0.1)
    raise RuntimeError("Local MCP launcher exited; stopping owned Forge jobs worker")
