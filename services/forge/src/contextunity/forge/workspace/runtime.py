"""Canonical Forge-configured workspace resolver shared by local tool owners."""

from pathlib import Path

from contextunity.forge.config import get_config

from .identity import LocalWorkspace, resolve_workspace


def _cache_root() -> Path:
    """Return the configured cache parent for local workspace evidence."""
    return Path(get_config().workspace_cache_root)


def _workspace() -> LocalWorkspace:
    """Resolve the one Forge-configured worktree for every local tool call."""
    return resolve_workspace(get_config(), cache_root=_cache_root())


__all__ = ["_cache_root", "_workspace"]
