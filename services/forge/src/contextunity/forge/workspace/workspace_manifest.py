"""Filesystem-backed durable workspace identity and manifest operations."""

from __future__ import annotations

import json
import os
import secrets
import stat
from pathlib import Path
from typing import cast

from contextunity.core.exceptions import ConfigurationError

from .worktree_contracts import CommonDirectoryIdentity, LocalWorkspace, WorkspaceManifest

_WORKSPACE_MANIFEST_VERSION = 2
WORKSPACE_MANIFEST_NAME = "workspace-manifest.json"
_MAX_MANIFEST_BYTES = 4096
_MAX_MARKER_BYTES = 256


def _secure_cache_parent(base_cache: Path) -> Path:
    """Create the owner-only parent namespace without following visible symlinks."""
    absolute_base = base_cache.expanduser().absolute()
    current = Path(absolute_base.anchor)
    for part in absolute_base.parts[1:]:
        current /= part
        if current.is_symlink():
            raise ConfigurationError("Configured Forge cache path must not traverse symlinks")
    absolute_base.mkdir(parents=True, exist_ok=True)
    current = absolute_base
    for part in ("contextunity", "workspaces"):
        current /= part
        if current.is_symlink():
            raise ConfigurationError("Forge workspace cache must not use symlinks")
        current.mkdir(exist_ok=True)
    resolved_base = absolute_base.resolve()
    resolved_parent = current.resolve()
    try:
        resolved_parent.relative_to(resolved_base)
    except ValueError as error:
        raise ConfigurationError("Forge workspace cache escapes its configured root") from error
    for owned in (absolute_base, absolute_base / "contextunity", current):
        if owned.stat().st_uid != os.getuid():
            raise ConfigurationError("Forge workspace cache has an unexpected owner")
        owned.chmod(0o700)
    return resolved_parent


def workspace_cache_directory(base_cache: Path, workspace_id: str) -> Path:
    """Create an owner-only cache path without following caller-visible symlinks."""
    cache_parent = _secure_cache_parent(base_cache)
    cache_dir = cache_parent / workspace_id
    if cache_dir.is_symlink():
        raise ConfigurationError("Forge workspace cache must not use symlinks")
    cache_dir.mkdir(exist_ok=True)
    if cache_dir.stat().st_uid != os.getuid():
        raise ConfigurationError("Forge workspace cache has an unexpected owner")
    cache_dir.chmod(0o700)
    resolved_cache = cache_dir.resolve()
    try:
        resolved_cache.relative_to(cache_parent)
    except ValueError as error:
        raise ConfigurationError("Forge workspace cache escapes its configured root") from error
    return resolved_cache


def cache_parent(base_cache: Path) -> Path:
    """Return the only owner-controlled namespace used for workspace manifests."""
    return _secure_cache_parent(base_cache)


def _manifest_payload(workspace: LocalWorkspace) -> bytes:
    if workspace.common_dir_identity is None:
        raise ConfigurationError("Forge workspace common-directory identity is unavailable")
    return (
        json.dumps(
            {
                "common_dir": str(workspace.common_dir),
                "common_dir_device": workspace.common_dir_identity.device,
                "common_dir_inode": workspace.common_dir_identity.inode,
                "instance_token": workspace.instance_token,
                "root": str(workspace.root),
                "version": _WORKSPACE_MANIFEST_VERSION,
                "workspace_id": workspace.workspace_id,
            },
            separators=(",", ":"),
            sort_keys=True,
        )
        + "\n"
    ).encode()


def validate_cache_directory(descriptor: int) -> os.stat_result:
    """Return descriptor metadata only for an owner-only cache directory."""
    metadata = os.fstat(descriptor)
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o077
    ):
        raise ConfigurationError("Forge workspace cache directory is unsafe")
    return metadata


def open_directory(path: Path) -> int:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    except OSError as error:
        raise ConfigurationError("Forge workspace manifest directory is unsafe") from error
    try:
        metadata = validate_cache_directory(descriptor)
        current = os.stat(path, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise ConfigurationError("Forge workspace manifest directory was replaced during open")
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def write_workspace_manifest(workspace: LocalWorkspace) -> None:
    """Atomically replace the workspace manifest without following a visible path."""
    payload = _manifest_payload(workspace)
    directory = open_directory(workspace.cache_dir)
    temporary = f".{WORKSPACE_MANIFEST_NAME}.{secrets.token_hex(8)}.tmp"
    descriptor = -1
    try:
        descriptor = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory,
        )
        os.fchmod(descriptor, 0o600)
        written = 0
        while written < len(payload):
            count = os.write(descriptor, payload[written:])
            if count <= 0:
                raise ConfigurationError("Forge workspace manifest write was incomplete")
            written += count
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(
            temporary,
            WORKSPACE_MANIFEST_NAME,
            src_dir_fd=directory,
            dst_dir_fd=directory,
        )
        os.fsync(directory)
    except OSError as error:
        raise ConfigurationError("Unable to persist Forge workspace manifest") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(temporary, dir_fd=directory)
        except FileNotFoundError:
            pass
        finally:
            os.close(directory)


def read_workspace_manifest_from_descriptor(
    directory: int, expected_workspace_id: str
) -> WorkspaceManifest:
    """Read one bounded owner-only manifest through a validated directory descriptor."""
    descriptor = -1
    try:
        descriptor = os.open(
            WORKSPACE_MANIFEST_NAME,
            os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=directory,
        )
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_nlink != 1
            or stat.S_IMODE(metadata.st_mode) != 0o600
            or metadata.st_size > _MAX_MANIFEST_BYTES
        ):
            raise ConfigurationError("Forge workspace manifest is unsafe")
        encoded = os.read(descriptor, _MAX_MANIFEST_BYTES + 1)
        after_read = os.fstat(descriptor)
        current = os.stat(WORKSPACE_MANIFEST_NAME, dir_fd=directory, follow_symlinks=False)
        if len(encoded) > _MAX_MANIFEST_BYTES:
            raise ConfigurationError("Forge workspace manifest is oversized")
        if (after_read.st_dev, after_read.st_ino, after_read.st_size) != (
            metadata.st_dev,
            metadata.st_ino,
            metadata.st_size,
        ) or (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
            raise ConfigurationError("Forge workspace manifest changed during read")
    except FileNotFoundError as error:
        raise ConfigurationError("Forge workspace manifest is missing") from error
    except OSError as error:
        raise ConfigurationError("Forge workspace manifest is unsafe") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    try:
        payload = json.loads(encoded)
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ConfigurationError("Forge workspace manifest is malformed") from error
    if not isinstance(payload, dict):
        raise ConfigurationError("Forge workspace manifest has an invalid schema")
    values = cast(dict[str, object], payload)
    if set(values) != {
        "common_dir",
        "common_dir_device",
        "common_dir_inode",
        "instance_token",
        "root",
        "version",
        "workspace_id",
    }:
        raise ConfigurationError("Forge workspace manifest has an invalid schema")
    if (
        not isinstance(values["version"], int)
        or isinstance(values["version"], bool)
        or values["version"] != _WORKSPACE_MANIFEST_VERSION
        or values["workspace_id"] != expected_workspace_id
        or not isinstance(values["root"], str)
        or not isinstance(values["common_dir"], str)
        or not isinstance(values["common_dir_device"], int)
        or isinstance(values["common_dir_device"], bool)
        or values["common_dir_device"] < 0
        or not isinstance(values["common_dir_inode"], int)
        or isinstance(values["common_dir_inode"], bool)
        or values["common_dir_inode"] < 0
        or not isinstance(values["instance_token"], str)
        or not values["instance_token"]
    ):
        raise ConfigurationError("Forge workspace manifest identity is invalid")
    root_text = values["root"]
    common_dir_text = values["common_dir"]
    common_dir_device = values["common_dir_device"]
    common_dir_inode = values["common_dir_inode"]
    instance_token = values["instance_token"]
    assert isinstance(root_text, str)
    assert isinstance(common_dir_text, str)
    assert isinstance(common_dir_device, int)
    assert isinstance(common_dir_inode, int)
    assert isinstance(instance_token, str)
    root, common_dir = Path(root_text), Path(common_dir_text)
    try:
        canonical_root = root.resolve(strict=False)
        canonical_common_dir = common_dir.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as error:
        raise ConfigurationError("Forge workspace manifest paths must be canonical") from error
    if (
        not root.is_absolute()
        or not common_dir.is_absolute()
        or root_text != str(canonical_root)
        or common_dir_text != str(canonical_common_dir)
    ):
        raise ConfigurationError("Forge workspace manifest paths must be canonical")
    return WorkspaceManifest(
        version=cast(int, values["version"]),
        workspace_id=expected_workspace_id,
        root=canonical_root,
        common_dir=canonical_common_dir,
        common_dir_identity=CommonDirectoryIdentity(
            path=canonical_common_dir,
            device=common_dir_device,
            inode=common_dir_inode,
        ),
        instance_token=instance_token,
    )


def read_workspace_manifest_from_directory(
    cache_dir: Path, expected_workspace_id: str
) -> WorkspaceManifest:
    directory = open_directory(cache_dir)
    try:
        return read_workspace_manifest_from_descriptor(directory, expected_workspace_id)
    finally:
        os.close(directory)


def workspace_manifest(workspace: LocalWorkspace) -> WorkspaceManifest:
    """Return the persisted identity only when it still exactly binds this workspace."""
    manifest = read_workspace_manifest_from_directory(workspace.cache_dir, workspace.workspace_id)
    if (
        manifest.root != workspace.root
        or manifest.common_dir != workspace.common_dir
        or manifest.common_dir_identity != workspace.common_dir_identity
        or manifest.instance_token != workspace.instance_token
    ):
        raise ConfigurationError("Forge workspace manifest does not match the configured worktree")
    return manifest


def read_workspace_manifest(cache_root: Path, workspace_id: str) -> WorkspaceManifest:
    """Read a manifest only from its canonical cache-directory identity."""
    if len(workspace_id) != 24 or not all(
        character in "0123456789abcdef" for character in workspace_id
    ):
        raise ConfigurationError("Forge workspace identity is invalid")
    cache_dir = cache_parent(cache_root) / workspace_id
    if cache_dir.is_symlink() or not cache_dir.is_dir():
        raise ConfigurationError("Forge workspace cache is unavailable")
    return read_workspace_manifest_from_directory(cache_dir, workspace_id)


def workspace_from_manifest(cache_root: Path, workspace_id: str) -> LocalWorkspace:
    """Reconstruct a cache-bound workspace identity without resolving live source paths."""
    manifest = read_workspace_manifest(cache_root, workspace_id)
    cache_dir = workspace_cache_directory(cache_root, workspace_id)
    workspace = LocalWorkspace(
        root=manifest.root,
        workspace_root=manifest.root.parent,
        cache_dir=cache_dir,
        workspace_id=manifest.workspace_id,
        common_dir=manifest.common_dir,
        common_dir_identity=manifest.common_dir_identity,
        instance_token=manifest.instance_token,
    )
    workspace_manifest(workspace)
    return workspace


def marker_matches_or_create(cache_dir: Path, encoded: bytes) -> bool:
    """Read or create a descriptor-bound workspace instance marker."""
    if len(encoded) > _MAX_MARKER_BYTES:
        raise ConfigurationError("Forge workspace identity marker is oversized")
    directory = open_directory(cache_dir)
    descriptor = -1
    try:
        try:
            descriptor = os.open(
                ".workspace-instance",
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o600,
                dir_fd=directory,
            )
        except FileExistsError:
            try:
                descriptor = os.open(
                    ".workspace-instance",
                    os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=directory,
                )
            except OSError as error:
                raise ConfigurationError("Forge workspace identity marker is unsafe") from error
            metadata = os.fstat(descriptor)
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_uid != os.getuid()
                or metadata.st_nlink != 1
                or stat.S_IMODE(metadata.st_mode) != 0o600
                or metadata.st_size > _MAX_MARKER_BYTES
            ):
                raise ConfigurationError("Forge workspace identity marker is unsafe")
            persisted = os.read(descriptor, metadata.st_size)
            after_read = os.fstat(descriptor)
            current = os.stat(".workspace-instance", dir_fd=directory, follow_symlinks=False)
            if (
                len(persisted) != metadata.st_size
                or (after_read.st_dev, after_read.st_ino, after_read.st_size)
                != (metadata.st_dev, metadata.st_ino, metadata.st_size)
                or (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino)
            ):
                raise ConfigurationError("Forge workspace identity marker changed during read")
            return persisted == encoded
        except OSError as error:
            raise ConfigurationError("Unable to bind workspace identity") from error
        metadata = os.fstat(descriptor)
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != os.getuid()
            or metadata.st_nlink != 1
            or stat.S_IMODE(metadata.st_mode) != 0o600
            or metadata.st_size != 0
        ):
            raise ConfigurationError("Forge workspace identity marker is unsafe")
        written = 0
        while written < len(encoded):
            count = os.write(descriptor, encoded[written:])
            if count <= 0:
                raise ConfigurationError("Forge workspace identity marker write was incomplete")
            written += count
        os.fsync(descriptor)
        current = os.stat(".workspace-instance", dir_fd=directory, follow_symlinks=False)
        metadata = os.fstat(descriptor)
        if metadata.st_size != len(encoded) or (current.st_dev, current.st_ino) != (
            metadata.st_dev,
            metadata.st_ino,
        ):
            raise ConfigurationError("Forge workspace identity marker changed during write")
        return True
    except OSError as error:
        raise ConfigurationError("Forge workspace identity marker is unsafe") from error
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        os.close(directory)
