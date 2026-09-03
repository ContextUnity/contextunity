"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from support.workspace_mcp_fixtures import (
    workspace_config,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


def test_workspace_lock_keeps_owner_only_regular_file_semantics(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import stat

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    current = tools.current_workspace()
    lock = current.cache_dir / "workspace-cache.lock"

    with identity.workspace_lock(current):
        metadata = lock.stat()
        assert stat.S_ISREG(metadata.st_mode)
        assert metadata.st_uid == os.getuid()
        assert metadata.st_mode & 0o777 == 0o600
    with identity.workspace_lock(current):
        assert lock.is_file()


def test_workspace_lock_rejects_attacker_replaced_symlink(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity
    from contextunity.forge.workspace import service as tools

    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    current = tools.current_workspace()
    target = workspace.parent / "attacker-target"
    target.write_text("unchanged", encoding="utf-8")
    (current.cache_dir / "workspace-cache.lock").symlink_to(target)

    with pytest.raises(ConfigurationError):
        with identity.workspace_lock(current):
            pass

    assert target.read_text(encoding="utf-8") == "unchanged"


def test_workspace_instance_marker_creates_and_matches_owner_only_inode(workspace: Path) -> None:
    import stat

    from contextunity.forge.workspace import identity

    cache_root = workspace.parent / ".cache"
    current = identity.resolve_workspace_root(workspace, cache_root=cache_root)
    repeated = identity.resolve_workspace_root(workspace, cache_root=cache_root)

    assert repeated == current
    metadata = (current.cache_dir / ".workspace-instance").stat()
    assert stat.S_ISREG(metadata.st_mode)
    assert metadata.st_uid == os.getuid()
    assert metadata.st_nlink == 1
    assert metadata.st_mode & 0o777 == 0o600


@pytest.mark.parametrize("kind", ["symlink", "fifo", "socket", "device"])
def test_workspace_instance_marker_rejects_special_files(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    import socket

    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity

    short_cache = TemporaryDirectory[str](dir="/tmp", prefix="cu-") if kind == "socket" else None
    cache_root = Path(short_cache.name) if short_cache is not None else workspace.parent / ".cache"
    current = identity.resolve_workspace_root(workspace, cache_root=cache_root)
    marker = current.cache_dir / ".workspace-instance"
    marker.unlink()
    cleanup_socket: socket.socket | None = None
    if kind == "symlink":
        target = workspace.parent / "target"
        target.write_text("marker", encoding="utf-8")
        marker.symlink_to(target)
    elif kind == "fifo":
        os.mkfifo(marker, 0o600)
    elif kind == "socket":
        cleanup_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        cleanup_socket.bind(str(marker))
    else:
        marker.write_bytes(b"marker")
        marker.chmod(0o600)
        real_open = os.open

        def open_device(
            path: str | Path,
            flags: int,
            mode: int = 0o777,
            *,
            dir_fd: int | None = None,
        ) -> int:
            if path == ".workspace-instance" and flags & os.O_ACCMODE == os.O_RDONLY:
                return real_open(os.devnull, flags)
            return real_open(path, flags, mode, dir_fd=dir_fd)

        from contextunity.forge.workspace import workspace_manifest

        monkeypatch.setattr(workspace_manifest.os, "open", open_device)
    try:
        with pytest.raises(ConfigurationError):
            identity.resolve_workspace_root(workspace, cache_root=cache_root)
    finally:
        if cleanup_socket is not None:
            cleanup_socket.close()
        if short_cache is not None:
            short_cache.cleanup()


def test_workspace_instance_marker_rejects_replacement_after_descriptor_open(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace import identity

    cache_root = workspace.parent / ".cache"
    current = identity.resolve_workspace_root(workspace, cache_root=cache_root)
    marker = current.cache_dir / ".workspace-instance"
    target = workspace.parent / "replacement"
    target.write_bytes(b"marker")
    target.chmod(0o600)
    real_open = os.open

    def replace_after_open(
        path: str | Path,
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        descriptor = real_open(path, flags, mode, dir_fd=dir_fd)
        if path == ".workspace-instance" and flags & os.O_ACCMODE == os.O_RDONLY:
            marker.unlink()
            marker.symlink_to(target)
        return descriptor

    from contextunity.forge.workspace import workspace_manifest

    monkeypatch.setattr(workspace_manifest.os, "open", replace_after_open)

    with pytest.raises(ConfigurationError):
        identity.resolve_workspace_root(workspace, cache_root=cache_root)
