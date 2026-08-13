"""Fail-closed reset for disposable dedicated MCP state."""

from __future__ import annotations

import os
from pathlib import Path

from contextunity.cli.config import get_cli_config
from contextunity.cli.local.mcp_brain_runtime import (
    inspect_brain_runtime,
    runtime_state_path,
)
from contextunity.cli.local.mcp_brain_runtime_files import RuntimeLock
from contextunity.cli.local.runtime_env import local_mcp_brain_url
from contextunity.forge.jobs.runtime import resolve_job_workspace
from contextunity.forge.workspace.code_map.index_builder import is_current


def _identity_is_live(identity: str) -> bool:
    pid_text, separator, _start = identity.partition(":")
    if not separator or not pid_text.isdigit():
        raise RuntimeError("Local MCP process identity is invalid")
    try:
        stat = Path(f"/proc/{pid_text}/stat").read_text()
    except FileNotFoundError:
        return False
    _head, separator, tail = stat.rpartition(")")
    if not separator or len(tail.split()) <= 19:
        raise RuntimeError("Local MCP process identity is unavailable")
    return identity == f"{pid_text}:{tail.split()[19]}"


def _admit_target(path: Path) -> list[Path]:
    targets = [path, path.with_name(f"{path.name}-wal"), path.with_name(f"{path.name}-shm")]
    for target in targets:
        if target.is_symlink():
            raise RuntimeError(f"Reset target must not be a symlink: {target}")
        if target.exists() and (not target.is_file() or target.stat().st_uid != os.getuid()):
            raise RuntimeError(f"Reset target is not an owned regular file: {target}")
    return targets


def reset_local_mcp_state(*, confirmed: bool) -> list[str]:
    """Resolve, report, and optionally remove exact disposable MCP authorities."""
    config = get_cli_config()
    isolated = config.forge.mcp_brain_sqlite_path
    if isolated is None:
        raise RuntimeError("forge.mcp_brain_sqlite_path must be explicitly configured")
    if isolated.is_symlink():
        raise RuntimeError(f"Reset target must not be a symlink: {isolated}")
    isolated = isolated.resolve()
    canonical = (Path.home() / ".contextunity" / "brain_local.sqlite3").resolve()
    if isolated == canonical:
        raise RuntimeError("Refusing to reset the canonical Brain database")
    workspace = resolve_job_workspace()
    jobs = (workspace.cache_dir / "forge-jobs.sqlite3").resolve()
    code_map = (workspace.cache_dir / "code-map.sqlite").resolve()
    if jobs == isolated or code_map in {jobs, isolated}:
        raise RuntimeError("Resolved MCP state paths are ambiguous")
    endpoint = local_mcp_brain_url()
    state_path = runtime_state_path(endpoint, runtime_dir=config.forge.mcp_brain_runtime_dir)
    with RuntimeLock(state_path.with_suffix(".lock")):
        inspection = inspect_brain_runtime(endpoint, runtime_dir=config.forge.mcp_brain_runtime_dir)
        identities = (
            ((inspection["managed_identity"],) if inspection["managed_identity"] else ())
            + inspection["borrower_identities"]
            + inspection["linked_process_identities"]
        )
        if any(_identity_is_live(identity) for identity in identities):
            raise RuntimeError("Local MCP runtime must be stopped before reset")
        targets = [*_admit_target(isolated), *_admit_target(jobs)]
        code_map_state = (
            "current" if code_map.is_file() and is_current(workspace.root, code_map) else "rebuild-required"
        )
        report = [f"{'delete' if target.exists() else 'absent'}: {target}" for target in targets]
        report.append(f"preserve ({code_map_state}): {code_map}")
        if confirmed:
            for target in targets:
                target.unlink(missing_ok=True)
    return report


__all__ = ["reset_local_mcp_state"]
