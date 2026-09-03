"""Security matrix for disposable Code Map snapshot cache admission."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from contextunity.forge.workspace.code_map.snapshot_cache import private_snapshot_cache
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError


def test_private_snapshot_cache_creates_owner_only_child_in_safe_parent(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    os.chmod(cache_dir, 0o700)

    snapshot_cache = private_snapshot_cache(cache_dir)

    assert snapshot_cache == cache_dir / ".code-map-snapshots"
    assert stat.S_IMODE(snapshot_cache.stat().st_mode) == 0o700
    assert stat.S_IMODE(cache_dir.stat().st_mode) == 0o700


def test_private_snapshot_cache_preserves_existing_stricter_child_mode(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    snapshot_cache = cache_dir / ".code-map-snapshots"
    cache_dir.mkdir()
    snapshot_cache.mkdir()
    os.chmod(cache_dir, 0o700)
    os.chmod(snapshot_cache, 0o500)

    try:
        assert private_snapshot_cache(cache_dir) == snapshot_cache
        assert stat.S_IMODE(snapshot_cache.stat().st_mode) == 0o500
    finally:
        os.chmod(snapshot_cache, 0o700)


@pytest.mark.parametrize("unsafe_mode", (0o720, 0o702), ids=("group-writable", "world-writable"))
def test_private_snapshot_cache_rejects_writable_parent_without_chmod(
    tmp_path: Path, unsafe_mode: int
) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    os.chmod(cache_dir, unsafe_mode)

    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="cache directory is unsafe"):
            private_snapshot_cache(cache_dir)

        assert stat.S_IMODE(cache_dir.stat().st_mode) == unsafe_mode
        assert not (cache_dir / ".code-map-snapshots").exists()
    finally:
        os.chmod(cache_dir, 0o700)


@pytest.mark.parametrize(
    "unsafe_mode", (0o070, 0o007), ids=("group-accessible", "world-accessible")
)
def test_private_snapshot_cache_rejects_nonprivate_existing_child_without_chmod(
    tmp_path: Path, unsafe_mode: int
) -> None:
    cache_dir = tmp_path / "cache"
    snapshot_cache = cache_dir / ".code-map-snapshots"
    cache_dir.mkdir()
    snapshot_cache.mkdir()
    os.chmod(cache_dir, 0o700)
    os.chmod(snapshot_cache, unsafe_mode)

    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="snapshot cache is unsafe"):
            private_snapshot_cache(cache_dir)

        assert stat.S_IMODE(snapshot_cache.stat().st_mode) == unsafe_mode
    finally:
        os.chmod(snapshot_cache, 0o700)


def test_private_snapshot_cache_rejects_symlink_parent(tmp_path: Path) -> None:
    parent_target = tmp_path / "parent-target"
    cache_dir = tmp_path / "cache"
    parent_target.mkdir()
    os.chmod(parent_target, 0o700)
    cache_dir.symlink_to(parent_target, target_is_directory=True)

    with pytest.raises(LocalEvidenceUnavailableError, match="cache directory is unsafe"):
        private_snapshot_cache(cache_dir)

    assert cache_dir.is_symlink()
    assert stat.S_IMODE(parent_target.stat().st_mode) == 0o700


def test_private_snapshot_cache_rejects_symlink_child_without_chmod(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    snapshot_cache = cache_dir / ".code-map-snapshots"
    child_target = tmp_path / "child-target"
    cache_dir.mkdir()
    child_target.mkdir()
    os.chmod(cache_dir, 0o700)
    os.chmod(child_target, 0o500)
    snapshot_cache.symlink_to(child_target, target_is_directory=True)

    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="snapshot cache is unsafe"):
            private_snapshot_cache(cache_dir)

        assert snapshot_cache.is_symlink()
        assert stat.S_IMODE(child_target.stat().st_mode) == 0o500
    finally:
        os.chmod(child_target, 0o700)
