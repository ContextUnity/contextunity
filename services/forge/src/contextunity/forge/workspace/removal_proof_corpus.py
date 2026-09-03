"""Race-fenced bounded corpus inventory for static removal proof."""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .exceptions import LocalEvidenceInvalidArgumentError, LocalEvidenceInvariantError

FileIdentity = tuple[int, int, int, int, int]


@dataclass(frozen=True)
class CorpusBounds:
    """Fixed resource limits applied to one removal-proof corpus."""

    max_files: int
    max_bytes: int
    max_entries: int


@dataclass
class CorpusInventory:
    """Admitted regular files and the metadata needed to re-read them safely."""

    files: tuple[Path, ...]
    admitted_sizes: dict[Path, int]
    admitted_identities: dict[Path, FileIdentity]
    contents: dict[Path, bytes]
    excluded: int
    generated: int
    parse_failed: int
    missing: int


def contained(root: Path, relative: str) -> Path:
    """Resolve one declared path without allowing it to escape *root*."""
    candidate = root / relative
    try:
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(root.resolve())
    except (OSError, ValueError) as error:
        raise LocalEvidenceInvalidArgumentError(
            "Removal corpus path escapes the checkout"
        ) from error
    return resolved


def _identity(metadata: os.stat_result) -> FileIdentity:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def scan_files(root: Path, paths: list[Path], bounds: CorpusBounds) -> CorpusInventory:
    """Traverse declared paths through no-follow descriptors and fixed bounds."""
    files: list[Path] = []
    admitted_sizes: dict[Path, int] = {}
    admitted_identities: dict[Path, FileIdentity] = {}
    excluded = generated = parse_failed = missing = consumed = entries = 0
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    no_follow = getattr(os, "O_NOFOLLOW", None)
    if no_follow is None:
        return CorpusInventory((), {}, {}, {}, 0, 0, 1, 0)
    directory_flags |= no_follow
    try:
        root_descriptor = os.open(root, directory_flags)
    except OSError:
        return CorpusInventory((), {}, {}, {}, 0, 0, 1, 0)

    def inventory() -> CorpusInventory:
        return CorpusInventory(
            tuple(sorted(set(files))),
            admitted_sizes,
            admitted_identities,
            {},
            excluded,
            generated,
            parse_failed,
            missing,
        )

    def open_directory(relative: Path) -> int:
        descriptor = os.dup(root_descriptor)
        try:
            for part in relative.parts:
                child = os.open(part, directory_flags, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
            return descriptor
        except BaseException:
            os.close(descriptor)
            raise

    def declared_metadata(relative: Path) -> os.stat_result:
        if not relative.parts:
            return os.fstat(root_descriptor)
        parent = open_directory(relative.parent)
        try:
            return os.stat(relative.name, dir_fd=parent, follow_symlinks=False)
        finally:
            os.close(parent)

    def admit(candidate: Path, parent: int, name: str) -> bool:
        nonlocal consumed, excluded, parse_failed
        try:
            descriptor = os.open(name, os.O_RDONLY | no_follow, dir_fd=parent)
        except OSError:
            parse_failed += 1
            return True
        with os.fdopen(descriptor, "rb") as handle:
            metadata = os.fstat(handle.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                excluded += 1
                return True
            size = metadata.st_size
            if len(files) >= bounds.max_files or consumed + size > bounds.max_bytes:
                excluded += 1
                return False
        consumed += size
        files.append(candidate)
        admitted_sizes[candidate] = size
        admitted_identities[candidate] = _identity(metadata)
        return True

    try:
        for path in paths:
            try:
                relative = path.relative_to(root)
                metadata = declared_metadata(relative)
            except FileNotFoundError:
                missing += 1
                continue
            except OSError:
                parse_failed += 1
                continue
            if stat.S_ISREG(metadata.st_mode):
                parent = open_directory(relative.parent)
                try:
                    if not admit(path, parent, relative.name):
                        return inventory()
                except OSError:
                    parse_failed += 1
                finally:
                    os.close(parent)
                continue
            if not stat.S_ISDIR(metadata.st_mode):
                parse_failed += 1
                continue
            directories = [relative]
            while directories:
                directory_relative = directories.pop()
                try:
                    directory = open_directory(directory_relative)
                except OSError:
                    parse_failed += 1
                    continue
                try:
                    expected_identity = _identity(os.fstat(directory))
                    with os.scandir(os.dup(directory)) as directory_entries:
                        ordered_entries: list[tuple[str, bool, bool, bool]] = []
                        entry_limit_reached = False
                        for entry in directory_entries:
                            entries += 1
                            if entries > bounds.max_entries:
                                excluded += 1
                                entry_limit_reached = True
                                break
                            try:
                                ordered_entries.append(
                                    (
                                        entry.name,
                                        entry.is_symlink(),
                                        entry.is_dir(follow_symlinks=False),
                                        entry.is_file(follow_symlinks=False),
                                    )
                                )
                            except OSError:
                                parse_failed += 1
                        for name, is_symlink, is_directory, is_file in sorted(ordered_entries):
                            candidate = root / directory_relative / name
                            if is_symlink:
                                excluded += 1
                            elif is_directory:
                                directories.append(directory_relative / name)
                            elif is_file and not admit(candidate, directory, name):
                                return inventory()
                        if entry_limit_reached:
                            return inventory()
                    try:
                        current_directory = open_directory(directory_relative)
                        try:
                            current_identity = _identity(os.fstat(current_directory))
                        finally:
                            os.close(current_directory)
                        if current_identity != expected_identity:
                            parse_failed += 1
                    except OSError:
                        parse_failed += 1
                finally:
                    os.close(directory)
    finally:
        os.close(root_descriptor)
    return inventory()


def read_admitted(inventory: CorpusInventory, path: Path) -> bytes | None:
    """Read one admitted file only when its no-follow identity remains stable."""
    captured = inventory.contents.get(path)
    if captured is not None:
        return captured
    expected = inventory.admitted_sizes.get(path)
    admitted_identity = inventory.admitted_identities.get(path)
    no_follow = getattr(os, "O_NOFOLLOW", None)
    if expected is None or admitted_identity is None or no_follow is None or not path.is_absolute():
        inventory.parse_failed += 1
        return None

    def open_file() -> int:
        descriptor = os.open(path.anchor, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | no_follow)
        try:
            for part in path.parts[1:-1]:
                child = os.open(
                    part,
                    os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | no_follow,
                    dir_fd=descriptor,
                )
                os.close(descriptor)
                descriptor = child
            child = os.open(path.name, os.O_RDONLY | no_follow, dir_fd=descriptor)
            os.close(descriptor)
            return child
        except BaseException:
            os.close(descriptor)
            raise

    try:
        descriptor = open_file()
        with os.fdopen(descriptor, "rb") as handle:
            before = os.fstat(handle.fileno())
            data = handle.read(expected + 1)
            after = os.fstat(handle.fileno())
        current_descriptor = open_file()
        try:
            current = os.fstat(current_descriptor)
        finally:
            os.close(current_descriptor)
    except OSError:
        inventory.parse_failed += 1
        return None
    if (
        len(data) != expected
        or _identity(before) != _identity(after)
        or not stat.S_ISREG(current.st_mode)
        or _identity(current) != admitted_identity
    ):
        inventory.parse_failed += 1
        return None
    inventory.contents[path] = data
    return data


def corpus_generation_fingerprint(
    root: Path, paths: list[Path], bounds: CorpusBounds
) -> tuple[str, CorpusInventory]:
    """Fingerprint the exact bounded inventory used by every proof dimension."""
    inventory = scan_files(root, paths, bounds)
    digest = hashlib.sha256()
    for declared in paths:
        try:
            relative = declared.relative_to(root).as_posix()
        except ValueError as error:
            raise LocalEvidenceInvariantError("Removal corpus escaped its checkout") from error
        kind = "file" if declared.is_file() else "directory" if declared.is_dir() else "missing"
        digest.update(f"root\0{relative}\0{kind}\0".encode())
    for path in inventory.files:
        digest.update(f"file\0{path.relative_to(root).as_posix()}\0".encode())
        data = read_admitted(inventory, path)
        digest.update(data if data is not None else b"unreadable")
    digest.update(
        f"counts\0{inventory.excluded}\0{inventory.generated}\0"
        f"{inventory.parse_failed}\0{inventory.missing}".encode()
    )
    return digest.hexdigest(), inventory
