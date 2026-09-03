"""Fail-closed reset for disposable Forge MCP admission state only."""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from contextunity.cli.config import get_cli_config
from contextunity.cli.local.mcp_brain_runtime import inspect_brain_runtime, runtime_state_path
from contextunity.cli.local.mcp_brain_runtime_files import RuntimeDirectory, RuntimeLock
from contextunity.cli.local.runtime_env import local_mcp_brain_url
from contextunity.forge.jobs.runtime import resolve_job_workspace
from contextunity.forge.jobs.store_lock import job_store_lock
from contextunity.forge.jobs.worker_lock import ForgeWorkerLock, worker_lock_path

_FILE_PATTERN: Final = re.compile(
    r"^(?:profile|global-[0-9]{2}|heavy-[0-9]{2}|long-poll-[0-9]{2})\.lock$"
    r"|^snapshot-queue\.lock$"
    r"|^workspace-[0-9a-f]{24}\.(?:queue|execute)\.lock$"
    r"|^workspace-[0-9a-f]{24}\.ticket-[0-9]{20}-[0-9]+-[0-9]+-[0-9a-f]{32}$"
)


@dataclass(frozen=True, slots=True)
class _AdmissionDirectory:
    runtime_directory: RuntimeDirectory
    descriptor: int
    identity: tuple[int, int]

    def close(self) -> None:
        os.close(self.descriptor)
        self.runtime_directory.close()


def _identity_is_live(identity: str) -> bool:
    pid_text, separator, _start = identity.partition(":")
    if not separator or not pid_text.isdigit():
        raise RuntimeError("Local MCP process identity is invalid")
    try:
        payload = Path(f"/proc/{pid_text}/stat").read_text()
    except FileNotFoundError:
        return False
    _head, separator, tail = payload.rpartition(")")
    if not separator or len(tail.split()) <= 19:
        raise RuntimeError("Local MCP process identity is unavailable")
    return identity == f"{pid_text}:{tail.split()[19]}"


def _open_admission_directory(runtime_dir: Path) -> _AdmissionDirectory | None:
    runtime_directory = RuntimeDirectory.open(runtime_dir)
    try:
        admission_fd = runtime_directory.open_directory("mcp-admission")
    except FileNotFoundError:
        runtime_directory.close()
        return None
    except OSError as error:
        runtime_directory.close()
        raise RuntimeError("MCP runtime directory is unavailable") from error
    try:
        admission = os.fstat(admission_fd)
        if (
            not stat.S_ISDIR(admission.st_mode)
            or admission.st_uid != os.getuid()
            or stat.S_IMODE(admission.st_mode) != 0o700
        ):
            os.close(admission_fd)
            raise RuntimeError("MCP admission state is not owner-only")
        return _AdmissionDirectory(runtime_directory, admission_fd, (admission.st_dev, admission.st_ino))
    except BaseException:
        runtime_directory.close()
        raise


def _admit_admission_entries(directory_fd: int) -> dict[str, tuple[int, int]]:
    try:
        names = os.listdir(directory_fd)
    except OSError as error:
        raise RuntimeError("MCP admission state cannot be listed") from error
    entries: dict[str, tuple[int, int]] = {}
    for name in names:
        # The reset boundary deletes this known pre-FIFO artifact once all
        # runtime identities are dead; the MCP runtime never reads it.
        if _FILE_PATTERN.fullmatch(name) is None:
            raise RuntimeError("MCP admission state contains an unexpected entry")
        try:
            metadata = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
        except OSError as error:
            raise RuntimeError("MCP admission state changed during admission") from error
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            raise RuntimeError("MCP admission state contains an unsafe entry")
        entries[name] = (metadata.st_dev, metadata.st_ino)
    return entries


def _delete_admission_directory(admitted: _AdmissionDirectory) -> None:
    try:
        entries = _admit_admission_entries(admitted.descriptor)
        current = admitted.runtime_directory.stat_directory("mcp-admission")
        if (current.st_dev, current.st_ino) != admitted.identity:
            raise RuntimeError("MCP admission state changed during final deletion")
        for name, expected_identity in entries.items():
            current_entry = os.stat(name, dir_fd=admitted.descriptor, follow_symlinks=False)
            if (current_entry.st_dev, current_entry.st_ino) != expected_identity:
                raise RuntimeError("MCP admission state changed during final deletion")
            os.unlink(name, dir_fd=admitted.descriptor)
        os.fsync(admitted.descriptor)
        admitted.runtime_directory.remove_directory("mcp-admission")
        admitted.runtime_directory.fsync()
    except OSError as error:
        raise RuntimeError("MCP admission state could not be reset") from error
    finally:
        admitted.close()


def reset_local_mcp_state(*, confirmed: bool) -> list[str]:
    """Report or remove only stopped processes' disposable MCP admission state."""
    config = get_cli_config()
    endpoint = local_mcp_brain_url()
    runtime_dir = config.forge.mcp_brain_runtime_dir
    state_path = runtime_state_path(endpoint, runtime_dir=runtime_dir)
    workspace = resolve_job_workspace()
    worker_fence = ForgeWorkerLock(
        worker_lock_path(workspace.cache_dir),
        owner_contract="mcp-admission-reset",
        preserve_provenance=True,
    )
    if not worker_fence.try_acquire():
        raise RuntimeError("Forge jobs worker must be stopped before reset")
    try:
        with RuntimeLock(state_path.with_suffix(".lock")):
            inspection = inspect_brain_runtime(endpoint, runtime_dir=runtime_dir)
            identities = (
                ((inspection["managed_identity"],) if inspection["managed_identity"] else ())
                + inspection["borrower_identities"]
                + inspection["linked_process_identities"]
            )
            if any(_identity_is_live(identity) for identity in identities):
                raise RuntimeError("Local MCP runtime must be stopped before reset")
            with job_store_lock(workspace.cache_dir, exclusive=True):
                admitted = _open_admission_directory(runtime_dir)
                report = [
                    f"{'delete' if admitted is not None else 'absent'}: {runtime_dir / 'mcp-admission'}",
                    "preserve: Brain, Forge jobs, Code Map, receipts, and documentation state",
                ]
                if confirmed and admitted is not None:
                    _delete_admission_directory(admitted)
                elif admitted is not None:
                    admitted.close()
                return report
    finally:
        worker_fence.discard()
        worker_fence.release()


__all__ = ["reset_local_mcp_state"]
