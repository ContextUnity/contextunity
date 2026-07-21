"""Configured workspace binding for the Forge jobs repository."""

from __future__ import annotations

from pathlib import Path

from contextunity.forge.config import get_config
from contextunity.forge.workspace.identity import LocalWorkspace, resolve_workspace

from .repository import ForgeJobRepository


def resolve_job_workspace() -> LocalWorkspace:
    config = get_config()
    return resolve_workspace(
        config,
        cache_root=Path(config.workspace_cache_root),
    )


def open_job_repository(workspace: LocalWorkspace | None = None) -> ForgeJobRepository:
    selected = workspace or resolve_job_workspace()
    return ForgeJobRepository(selected.cache_dir / "forge-jobs.sqlite3")


__all__ = ["open_job_repository", "resolve_job_workspace"]
