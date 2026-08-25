"""Canonical Forge-configured workspace resolver shared by local tool owners."""

from pathlib import Path

from contextunity.forge.config import ForgeConfig, get_config

from .identity import LocalWorkspace, resolve_workspace


def _cache_root() -> Path:
    """Return the configured cache parent for local workspace evidence."""
    return Path(get_config().workspace_cache_root)


def workspace_for_config(config: ForgeConfig) -> LocalWorkspace:
    """Resolve local workspace evidence for one explicit configuration."""
    return resolve_workspace(config, cache_root=Path(config.workspace_cache_root))


def _workspace() -> LocalWorkspace:
    """Resolve the one Forge-configured worktree for every local tool call."""
    return workspace_for_config(get_config())


__all__ = ["_cache_root", "_workspace", "workspace_for_config"]
