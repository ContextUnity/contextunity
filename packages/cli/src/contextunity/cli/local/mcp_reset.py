"""Fail-closed reset for disposable dedicated MCP state."""

from __future__ import annotations

import os
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path

from contextunity.cli.config import get_cli_config
from contextunity.cli.local.mcp_brain_runtime import (
    inspect_brain_runtime,
    runtime_state_path,
)
from contextunity.cli.local.mcp_brain_runtime_files import RuntimeLock
from contextunity.cli.local.runtime_env import local_mcp_brain_url
from contextunity.forge.jobs.runtime import resolve_job_workspace
from contextunity.forge.jobs.worker_lock import ForgeWorkerLock, worker_lock_path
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


type AdmittedResetTarget = tuple[Path, tuple[int, int] | None]


@dataclass
class _QuarantinedResetTarget:
    directory: int
    original: str
    quarantine: str


def _admit_target(path: Path) -> list[AdmittedResetTarget]:
    targets = [path, path.with_name(f"{path.name}-wal"), path.with_name(f"{path.name}-shm")]
    admitted: list[AdmittedResetTarget] = []
    for target in targets:
        if target.is_symlink():
            raise RuntimeError(f"Reset target must not be a symlink: {target}")
        try:
            metadata = target.stat(follow_symlinks=False)
        except FileNotFoundError:
            admitted.append((target, None))
            continue
        if not target.is_file() or metadata.st_uid != os.getuid():
            raise RuntimeError(f"Reset target is not an owned regular file: {target}")
        admitted.append((target, (metadata.st_dev, metadata.st_ino)))
    return admitted


def _readmit_targets(
    *, isolated: Path, jobs: Path, targets: list[AdmittedResetTarget]
) -> list[AdmittedResetTarget]:
    """Reject replacement before each destructive reset effect."""
    refreshed = _admit_target(isolated) + _admit_target(jobs)
    if refreshed != targets:
        raise RuntimeError("Reset target changed during admission")
    return refreshed


def _quarantine_targets(targets: list[AdmittedResetTarget]) -> list[_QuarantinedResetTarget]:
    """Atomically detach every admitted inode before deleting any reset state."""
    quarantined: list[_QuarantinedResetTarget] = []
    try:
        for path, expected_identity in targets:
            if expected_identity is None:
                continue
            directory = os.open(
                path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
            )
            quarantine: str | None = None
            renamed = False
            try:
                current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
                if (
                    not stat.S_ISREG(current.st_mode)
                    or current.st_uid != os.getuid()
                    or (current.st_dev, current.st_ino) != expected_identity
                ):
                    raise RuntimeError("Reset target changed during final deletion")
                quarantine = f".{path.name}.reset-{uuid.uuid4().hex}"
                os.rename(path.name, quarantine, src_dir_fd=directory, dst_dir_fd=directory)
                renamed = True
                moved = os.stat(quarantine, dir_fd=directory, follow_symlinks=False)
                if (moved.st_dev, moved.st_ino) != expected_identity:
                    os.rename(quarantine, path.name, src_dir_fd=directory, dst_dir_fd=directory)
                    renamed = False
                    raise RuntimeError("Reset target changed during final deletion")
            except BaseException:
                if renamed and quarantine is not None:
                    os.rename(quarantine, path.name, src_dir_fd=directory, dst_dir_fd=directory)
                os.close(directory)
                raise
            quarantined.append(
                _QuarantinedResetTarget(directory=directory, original=path.name, quarantine=quarantine)
            )
        return quarantined
    except BaseException:
        _restore_quarantined(quarantined)
        raise


def _restore_quarantined(quarantined: list[_QuarantinedResetTarget]) -> None:
    """Restore detached targets if reset admission fails before destructive commit."""
    for target in reversed(quarantined):
        try:
            os.rename(
                target.quarantine,
                target.original,
                src_dir_fd=target.directory,
                dst_dir_fd=target.directory,
            )
        finally:
            os.close(target.directory)


def _delete_quarantined(quarantined: list[_QuarantinedResetTarget]) -> None:
    for target in quarantined:
        try:
            os.unlink(target.quarantine, dir_fd=target.directory)
        finally:
            os.close(target.directory)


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
    jobs = workspace.cache_dir / "forge-jobs.sqlite3"
    code_map = (workspace.cache_dir / "code-map.sqlite").resolve()
    if jobs.resolve() == isolated or code_map in {jobs.resolve(), isolated}:
        raise RuntimeError("Resolved MCP state paths are ambiguous")
    endpoint = local_mcp_brain_url()
    state_path = runtime_state_path(endpoint, runtime_dir=config.forge.mcp_brain_runtime_dir)
    worker_fence = ForgeWorkerLock(
        worker_lock_path(workspace.cache_dir),
        owner_contract="mcp-reset",
        preserve_provenance=True,
    )
    if not worker_fence.try_acquire():
        raise RuntimeError("Forge jobs worker must be stopped before reset")
    committed = False
    try:
        try:
            worker_fence.assert_directory(workspace.cache_dir)
        except OSError as error:
            raise RuntimeError("Forge jobs cache changed after worker lock admission") from error
        with RuntimeLock(state_path.with_suffix(".lock")):
            inspection = inspect_brain_runtime(endpoint, runtime_dir=config.forge.mcp_brain_runtime_dir)
            identities = (
                ((inspection["managed_identity"],) if inspection["managed_identity"] else ())
                + inspection["borrower_identities"]
                + inspection["linked_process_identities"]
            )
            if any(_identity_is_live(identity) for identity in identities):
                raise RuntimeError("Local MCP runtime must be stopped before reset")
            try:
                worker_fence.assert_directory(workspace.cache_dir)
            except OSError as error:
                raise RuntimeError("Forge jobs cache changed after worker lock admission") from error
            targets = [*_admit_target(isolated), *_admit_target(jobs)]
            code_map_state = (
                "current" if code_map.is_file() and is_current(workspace.root, code_map) else "rebuild-required"
            )
            report = [
                f"{'delete' if target.exists() else 'absent'}: {target}" for target, _identity in targets
            ]
            report.append(f"preserve ({code_map_state}): {code_map}")
            if confirmed:
                refreshed = _readmit_targets(
                    isolated=isolated, jobs=jobs, targets=targets
                )
                try:
                    worker_fence.assert_directory(workspace.cache_dir)
                except OSError as error:
                    raise RuntimeError("Forge jobs cache changed after worker lock admission") from error
                quarantined = _quarantine_targets(refreshed)
                _delete_quarantined(quarantined)
                committed = bool(quarantined)
    finally:
        if not committed:
            worker_fence.discard()
        worker_fence.release()
    return report


__all__ = ["reset_local_mcp_state"]
