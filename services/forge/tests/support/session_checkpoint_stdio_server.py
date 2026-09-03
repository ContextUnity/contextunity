"""Run registered session-checkpoint MCP behavior in a disposable workspace."""

from __future__ import annotations

import os

from contextunity.forge.config import ForgeConfig, set_config
from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.jobs.errors import ForgeJobStorageError
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.identity import LocalWorkspace
from contextunity.forge.workspace.runtime import workspace_for_config


def _configure() -> None:
    config = ForgeConfig(
        monorepo_root=os.environ["MONOREPO_ROOT"],
        workspace_root=os.environ["FORGE_WORKSPACE_ROOT"],
        local_evidence_cache_root=os.environ["FORGE_WORKSPACE_CACHE_ROOT"],
        mcp_runtime_dir=os.environ["CU_FORGE_MCP_RUNTIME_DIR"],
        mcp_capacity_global=int(os.environ["CU_FORGE_MCP_CAPACITY_GLOBAL"]),
        mcp_capacity_heavy=int(os.environ["CU_FORGE_MCP_CAPACITY_HEAVY"]),
        mcp_capacity_long_poll=int(os.environ["CU_FORGE_MCP_CAPACITY_LONG_POLL"]),
    )
    set_config(config)
    workspace_for_config(config)


def _install_sanitized_producer_failure() -> None:
    if os.environ.get("CU_TEST_SESSION_CHECKPOINT_PRODUCER_FAILURE") != "1":
        return

    def unavailable_repository(_workspace: LocalWorkspace | None = None) -> ForgeJobRepository:
        raise ForgeJobStorageError("secret producer database path")

    import contextunity.forge.jobs.runtime as jobs_runtime

    jobs_runtime.open_job_repository = unavailable_repository
    documentation_jobs.open_job_repository = unavailable_repository


if __name__ == "__main__":
    _configure()
    _install_sanitized_producer_failure()
    from contextunity.forge.mcp.server import create_local_mcp

    create_local_mcp().run("stdio", show_banner=False)
