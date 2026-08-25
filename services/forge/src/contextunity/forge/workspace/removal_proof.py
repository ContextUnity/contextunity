"""Bounded static negative proof for the trusted local checkout."""

from __future__ import annotations

import ast
import configparser
import hashlib
import io
import os
import re
import stat
import tarfile
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import yaml

from .code_map.index_model import worktree_fingerprint as _worktree_fingerprint
from .code_map_response import budget_code_map_result
from .contracts import (
    RemovalDimension,
    RemovalFinding,
    RemovalForbidden,
    RemovalProofRequest,
    RemovalProofResponse,
    RemovalReplacement,
)
from .exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)
from .identity import run_git

_MAX_CORPUS_FILES = 10_000
_MAX_CORPUS_BYTES = 512 * 1024 * 1024
_MAX_CORPUS_ENTRIES = 20_000
_MAX_FINDINGS = 128
_MAX_BASELINE_ARCHIVE_BYTES = _MAX_CORPUS_BYTES + 16 * 1024 * 1024


@dataclass
class _CorpusInventory:
    files: tuple[Path, ...]
    admitted_sizes: dict[Path, int]
    admitted_identities: dict[Path, tuple[int, int, int, int, int]]
    contents: dict[Path, bytes]
    excluded: int
    generated: int
    parse_failed: int
    missing: int


def worktree_fingerprint(root: Path) -> str:
    value = _worktree_fingerprint(root)
    if value is None:
        raise LocalEvidenceInvariantError("Removal proof worktree fingerprint is unavailable")
    return value


def _contained(root: Path, relative: str) -> Path:
    candidate = root / relative
    try:
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(root.resolve())
    except (OSError, ValueError) as error:
        raise LocalEvidenceInvalidArgumentError(
            "Removal corpus path escapes the checkout"
        ) from error
    return resolved


def _scan_files(root: Path, paths: list[Path]) -> _CorpusInventory:
    files: list[Path] = []
    admitted_sizes: dict[Path, int] = {}
    admitted_identities: dict[Path, tuple[int, int, int, int, int]] = {}
    excluded = generated = parse_failed = missing = 0
    consumed = 0
    entries = 0

    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    no_follow = getattr(os, "O_NOFOLLOW", None)
    if no_follow is None:
        parse_failed += 1
        return _CorpusInventory((), {}, {}, {}, 0, 0, parse_failed, 0)
    directory_flags |= no_follow
    try:
        root_descriptor = os.open(root, directory_flags)
    except OSError:
        parse_failed += 1
        return _CorpusInventory((), {}, {}, {}, 0, 0, parse_failed, 0)

    def inventory() -> _CorpusInventory:
        return _CorpusInventory(
            tuple(sorted(set(files))),
            admitted_sizes,
            admitted_identities,
            {},
            excluded,
            generated,
            parse_failed,
            missing,
        )

    def identity(metadata: os.stat_result) -> tuple[int, int, int, int, int]:
        return (
            metadata.st_dev,
            metadata.st_ino,
            metadata.st_size,
            metadata.st_mtime_ns,
            metadata.st_ctime_ns,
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
            if len(files) >= _MAX_CORPUS_FILES or consumed + size > _MAX_CORPUS_BYTES:
                excluded += 1
                return False
        consumed += size
        files.append(candidate)
        admitted_sizes[candidate] = size
        admitted_identities[candidate] = identity(metadata)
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
                    continue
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
                    expected_directory_identity = identity(os.fstat(directory))
                    with os.scandir(os.dup(directory)) as directory_entries:
                        # Keep traversal repeatable without materializing an unbounded directory.
                        ordered_entries: list[os.DirEntry[str]] = []
                        entry_limit_reached = False
                        for entry in cast(Iterable[os.DirEntry[str]], directory_entries):
                            entries += 1
                            if entries > _MAX_CORPUS_ENTRIES:
                                excluded += 1
                                entry_limit_reached = True
                                break
                            ordered_entries.append(entry)
                        for entry in sorted(ordered_entries, key=lambda item: item.name):
                            candidate = root / directory_relative / entry.name
                            try:
                                if entry.is_symlink():
                                    excluded += 1
                                    continue
                                if entry.is_dir(follow_symlinks=False):
                                    directories.append(directory_relative / entry.name)
                                    continue
                                if not entry.is_file(follow_symlinks=False):
                                    continue
                            except OSError:
                                parse_failed += 1
                                continue
                            if not admit(candidate, directory, entry.name):
                                return inventory()
                        if entry_limit_reached:
                            return inventory()
                    try:
                        current_directory = open_directory(directory_relative)
                        try:
                            current_directory_identity = identity(os.fstat(current_directory))
                        finally:
                            os.close(current_directory)
                        if current_directory_identity != expected_directory_identity:
                            parse_failed += 1
                    except OSError:
                        parse_failed += 1
                finally:
                    os.close(directory)
    finally:
        os.close(root_descriptor)
    return _CorpusInventory(
        tuple(sorted(set(files))),
        admitted_sizes,
        admitted_identities,
        {},
        excluded,
        generated,
        parse_failed,
        missing,
    )


def _read_admitted(inventory: _CorpusInventory, path: Path) -> bytes | None:
    captured = inventory.contents.get(path)
    if captured is not None:
        return captured
    expected = inventory.admitted_sizes.get(path)
    admitted_identity = inventory.admitted_identities.get(path)
    if expected is None or admitted_identity is None:
        inventory.parse_failed += 1
        return None
    no_follow = getattr(os, "O_NOFOLLOW", None)
    if no_follow is None or not path.is_absolute():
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
    identity = (
        before.st_dev,
        before.st_ino,
        before.st_size,
        before.st_mtime_ns,
        before.st_ctime_ns,
    )
    if (
        len(data) != expected
        or identity
        != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
        or not stat.S_ISREG(current.st_mode)
        or (
            current.st_dev,
            current.st_ino,
            current.st_size,
            current.st_mtime_ns,
            current.st_ctime_ns,
        )
        != admitted_identity
    ):
        inventory.parse_failed += 1
        return None
    inventory.contents[path] = data
    return data


def _corpus_generation_fingerprint(root: Path, paths: list[Path]) -> tuple[str, _CorpusInventory]:
    """Fingerprint the exact bounded inventory used by every proof dimension."""
    inventory = _scan_files(root, paths)
    digest = hashlib.sha256()
    for declared in paths:
        try:
            relative = declared.relative_to(root).as_posix()
        except ValueError as error:
            raise LocalEvidenceInvariantError("Removal corpus escaped its checkout") from error
        kind = "file" if declared.is_file() else "directory" if declared.is_dir() else "missing"
        digest.update(f"root\0{relative}\0{kind}\0".encode())
    for path in inventory.files:
        relative = path.relative_to(root).as_posix()
        digest.update(f"file\0{relative}\0".encode())
        data = _read_admitted(inventory, path)
        if data is None:
            digest.update(b"unreadable")
        else:
            digest.update(data)
    digest.update(
        f"counts\0{inventory.excluded}\0{inventory.generated}\0"
        f"{inventory.parse_failed}\0{inventory.missing}".encode()
    )
    return digest.hexdigest(), inventory


def removal_generation_fingerprints(root: Path, request: RemovalProofRequest) -> tuple[str, str]:
    """Return one complete declared-corpus generation or fail closed."""
    corpus = [_contained(root, item) for item in request.corpus_paths]
    corpus_fingerprint, inventory = _corpus_generation_fingerprint(root, corpus)
    if inventory.excluded or inventory.generated or inventory.parse_failed or inventory.missing:
        raise LocalEvidenceInvariantError("Removal conformance corpus is incomplete")
    return worktree_fingerprint(root), corpus_fingerprint


def _importing_module(path: Path) -> str | None:
    """Return the importable module identity for a source-rooted Python file."""
    parts = path.with_suffix("").parts
    try:
        source_index = len(parts) - 1 - parts[::-1].index("src")
    except ValueError:
        return None
    module_parts = parts[source_index + 1 :]
    if not module_parts:
        return None
    if module_parts[-1] == "__init__":
        module_parts = module_parts[:-1]
    return ".".join(module_parts) or None


def _resolved_import_from(path: Path, node: ast.ImportFrom) -> str | None:
    """Resolve an ``ImportFrom`` target before comparing its canonical identity."""
    if node.level == 0:
        return node.module
    importing_module = _importing_module(path)
    if importing_module is None:
        return None
    package = importing_module.split(".")
    if path.name != "__init__.py":
        package = package[:-1]
    parent_count = node.level - 1
    if parent_count > len(package):
        return None
    base = package[: len(package) - parent_count]
    if node.module:
        base.extend(node.module.split("."))
    return ".".join(base) or None


def _python_imports(
    path: Path,
    inventory: _CorpusInventory | None = None,
) -> tuple[set[str], bool]:
    data = _read_admitted(inventory, path) if inventory is not None else None
    if inventory is None:
        try:
            data = path.read_bytes()
        except OSError:
            return set(), False
    if data is None:
        return set(), False
    imports, parsed = _python_imports_from_bytes(path, data)
    if inventory is not None and not parsed:
        inventory.parse_failed += 1
    return imports, parsed


def _python_imports_from_bytes(path: Path, data: bytes) -> tuple[set[str], bool]:
    try:
        tree = ast.parse(data.decode("utf-8"), filename=path.as_posix())
    except (UnicodeError, SyntaxError):
        return set(), False
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = _resolved_import_from(path, node)
            if module is None:
                continue
            imports.add(module)
            imports.update(f"{module}.{alias.name}" for alias in node.names if alias.name != "*")
    return imports, True


def _baseline_files(root: Path, request: RemovalProofRequest) -> dict[str, bytes] | None:
    """Read one bounded baseline corpus snapshot through fixed-argv Git archive."""
    try:
        archive = run_git(
            root,
            "archive",
            "--format=tar",
            request.baseline_revision,
            "--",
            *request.corpus_paths,
            max_output_bytes=_MAX_BASELINE_ARCHIVE_BYTES,
        )
        files: dict[str, bytes] = {}
        consumed = 0
        entries = 0
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as snapshot:
            for member in snapshot:
                entries += 1
                if entries > _MAX_CORPUS_ENTRIES:
                    return None
                if not member.isfile():
                    continue
                if len(files) >= _MAX_CORPUS_FILES or consumed + member.size > _MAX_CORPUS_BYTES:
                    return None
                extracted = snapshot.extractfile(member)
                if extracted is None:
                    return None
                data = extracted.read(member.size + 1)
                if len(data) != member.size:
                    return None
                consumed += len(data)
                files[member.name] = data
        return files
    except (OSError, tarfile.TarError, LocalEvidenceUnavailableError):
        return None


def _module_name(value: str) -> str:
    return value[:-3] if value.endswith(".py") else value


def _module_candidates(
    root: Path,
    corpus: list[Path],
    inventory: _CorpusInventory,
    module: str,
    *,
    package: bool,
) -> set[str]:
    module_path = Path(*module.split("."))
    suffix = module_path / "__init__.py" if package else module_path.with_suffix(".py")
    candidates: set[str] = set()
    for corpus_root in corpus:
        for prefix in (corpus_root, corpus_root / "src"):
            candidate = prefix / suffix
            if candidate in inventory.admitted_sizes:
                candidates.add(candidate.relative_to(root).as_posix())
    return candidates


def _baseline_module_candidates(
    root: Path,
    corpus_paths: list[str],
    baseline_revision: str,
    module: str,
) -> set[str]:
    expected = Path(*module.split(".")).with_suffix(".py").as_posix()
    try:
        baseline_paths = set(
            run_git(root, "ls-tree", "-r", "--name-only", baseline_revision, "--", *corpus_paths)
            .decode()
            .splitlines()
        )
    except Exception:
        return set()
    exact: set[str] = set()
    for corpus_path in corpus_paths:
        base = corpus_path.rstrip("/")
        for prefix in (base, f"{base}/src"):
            candidate = f"{prefix}/{expected}"
            if candidate in baseline_paths:
                exact.add(candidate)
    return exact


def _symbol_candidates(root: Path, inventory: _CorpusInventory, qualified: str) -> set[str]:
    module, separator, symbol = qualified.rpartition(".")
    if not separator or not module or not symbol:
        return set()
    candidates: set[str] = set()
    module_suffix = Path(*module.split(".")).with_suffix(".py").parts
    for path in inventory.files:
        if (
            path.suffix.lower() not in {".py", ".pyi"}
            or tuple(path.with_suffix(".py").parts)[-len(module_suffix) :] != module_suffix
        ):
            continue
        relative = path.relative_to(root).as_posix()
        data = _read_admitted(inventory, path)
        if data is None:
            continue
        try:
            tree = ast.parse(data.decode("utf-8"), filename=relative)
        except (UnicodeError, SyntaxError):
            inventory.parse_failed += 1
            continue

        def visit(nodes: list[ast.stmt], prefix: str = "") -> None:
            for node in nodes:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = f"{prefix}.{node.name}" if prefix else node.name
                    if name == symbol:
                        candidates.add(f"{relative}:{node.lineno}:{name}")
                    visit(node.body, name)

        visit(tree.body)
    return candidates


def _entrypoint_candidates(root: Path, inventory: _CorpusInventory, name: str) -> set[str]:
    candidates: set[str] = set()
    for path in inventory.files:
        relative = path.relative_to(root).as_posix()
        if path.name == "pyproject.toml":
            data = _read_admitted(inventory, path)
            if data is None:
                continue
            try:
                document = tomllib.loads(data.decode("utf-8"))
            except (UnicodeError, tomllib.TOMLDecodeError):
                inventory.parse_failed += 1
                continue
            project = document.get("project")
            scripts = (
                cast(dict[str, object], project).get("scripts")
                if isinstance(project, dict)
                else None
            )
            if isinstance(scripts, dict) and name in cast(dict[str, object], scripts):
                candidates.add(f"{relative}:project.scripts.{name}")
        elif path.name == "setup.cfg":
            parser = configparser.ConfigParser()
            data = _read_admitted(inventory, path)
            if data is None:
                continue
            try:
                parser.read_string(data.decode("utf-8"))
            except (UnicodeError, configparser.Error):
                inventory.parse_failed += 1
                continue
            try:
                raw = parser.get("options.entry_points", "console_scripts", fallback="")
            except configparser.Error:
                inventory.parse_failed += 1
                continue
            if any(
                line.partition("=")[0].strip() == name for line in raw.splitlines() if "=" in line
            ):
                candidates.add(f"{relative}:console_scripts.{name}")
    return candidates


def _canonical_config_key_present(document: object, key: str) -> bool:
    """Match parsed dotted keys so quoting and escapes cannot hide declarations."""
    target = tuple(key.split("."))
    active: set[int] = set()

    def visit(value: object, prefix: tuple[str, ...] = ()) -> bool:
        if not isinstance(value, dict):
            return False
        mapping = cast(dict[object, object], value)
        identity = id(mapping)
        if identity in active:
            return False
        active.add(identity)
        try:
            for item, nested in mapping.items():
                if not isinstance(item, str):
                    continue
                candidate = prefix + tuple(item.split("."))
                if candidate == target:
                    return True
                if target[: len(candidate)] == candidate and visit(nested, candidate):
                    return True
            return False
        finally:
            active.remove(identity)

    return visit(document)


def _config_candidate_from_bytes(path: Path, data: bytes, key: str) -> bool | None:
    try:
        text = data.decode("utf-8")
        document = tomllib.loads(text) if path.suffix.lower() == ".toml" else yaml.safe_load(text)
    except (UnicodeError, tomllib.TOMLDecodeError, yaml.YAMLError):
        return None
    return _canonical_config_key_present(document, key)


def _config_candidates(root: Path, inventory: _CorpusInventory, key: str) -> set[str]:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", key):
        return set()
    candidates: set[str] = set()
    for path in inventory.files:
        if path.suffix.lower() not in {".yaml", ".yml", ".toml"}:
            continue
        data = _read_admitted(inventory, path)
        if data is None:
            continue
        candidate = _config_candidate_from_bytes(path, data, key)
        if candidate is None:
            inventory.parse_failed += 1
            continue
        if candidate:
            candidates.add(path.relative_to(root).as_posix())
    return candidates


def _declaration_candidates(
    root: Path,
    corpus: list[Path],
    inventory: _CorpusInventory,
    forbidden: RemovalForbidden,
) -> set[str]:
    if forbidden.kind == "module_path":
        module = _module_name(forbidden.value)
        return _module_candidates(root, corpus, inventory, module, package=False)
    if forbidden.kind == "symbol":
        return _symbol_candidates(root, inventory, forbidden.value)
    if forbidden.kind == "entrypoint":
        return _entrypoint_candidates(root, inventory, forbidden.value)
    if forbidden.kind == "config":
        return _config_candidates(root, inventory, forbidden.value)
    if forbidden.kind == "import":
        candidates: set[str] = set()
        for path in inventory.files:
            if path.suffix.lower() not in {".py", ".pyi"}:
                continue
            imports, parsed = _python_imports(path, inventory)
            if parsed and (
                forbidden.value in imports
                or any(item.startswith(f"{forbidden.value}.") for item in imports)
            ):
                candidates.add(path.relative_to(root).as_posix())
        return candidates
    return set()


def _baseline_declaration_candidates(
    files: dict[str, bytes],
    forbidden: RemovalForbidden,
) -> tuple[set[str], bool]:
    candidates: set[str] = set()
    parse_failed = False
    if forbidden.kind == "module_path":
        module = Path(*_module_name(forbidden.value).split("."))
        suffixes = {module.with_suffix(".py").as_posix(), (module / "__init__.py").as_posix()}
        return (
            {path for path in files if any(path.endswith(suffix) for suffix in suffixes)},
            False,
        )
    if forbidden.kind == "symbol":
        module, separator, symbol = forbidden.value.rpartition(".")
        if not separator:
            return set(), False
        for relative, data in files.items():
            path = Path(relative)
            if _importing_module(path) != module or path.suffix.lower() not in {".py", ".pyi"}:
                continue
            try:
                tree = ast.parse(data.decode("utf-8"), filename=relative)
            except (UnicodeError, SyntaxError):
                parse_failed = True
                continue

            def visit(nodes: list[ast.stmt], prefix: str = "") -> None:
                for node in nodes:
                    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                        name = f"{prefix}.{node.name}" if prefix else node.name
                        if name == symbol:
                            candidates.add(f"{relative}:{node.lineno}:{name}")
                        visit(node.body, name)

            visit(tree.body)
        return candidates, parse_failed
    if forbidden.kind == "import":
        for relative, data in files.items():
            path = Path(relative)
            if path.suffix.lower() not in {".py", ".pyi"}:
                continue
            imports, parsed = _python_imports_from_bytes(path, data)
            if not parsed:
                parse_failed = True
            elif forbidden.value in imports or any(
                item.startswith(f"{forbidden.value}.") for item in imports
            ):
                candidates.add(relative)
        return candidates, parse_failed
    if forbidden.kind == "entrypoint":
        for relative, data in files.items():
            path = Path(relative)
            if path.name == "pyproject.toml":
                try:
                    project = tomllib.loads(data.decode("utf-8")).get("project")
                except (UnicodeError, tomllib.TOMLDecodeError):
                    parse_failed = True
                    continue
                scripts = (
                    cast(dict[str, object], project).get("scripts")
                    if isinstance(project, dict)
                    else None
                )
                if isinstance(scripts, dict) and forbidden.value in scripts:
                    candidates.add(f"{relative}:project.scripts.{forbidden.value}")
            elif path.name == "setup.cfg":
                parser = configparser.ConfigParser()
                try:
                    parser.read_string(data.decode("utf-8"))
                except (UnicodeError, configparser.Error):
                    parse_failed = True
                    continue
                try:
                    raw = parser.get("options.entry_points", "console_scripts", fallback="")
                except configparser.Error:
                    parse_failed = True
                    continue
                if any(
                    line.partition("=")[0].strip() == forbidden.value
                    for line in raw.splitlines()
                    if "=" in line
                ):
                    candidates.add(f"{relative}:console_scripts.{forbidden.value}")
        return candidates, parse_failed
    if forbidden.kind == "config" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", forbidden.value):
        for relative, data in files.items():
            path = Path(relative)
            if path.suffix.lower() not in {".yaml", ".yml", ".toml"}:
                continue
            candidate = _config_candidate_from_bytes(path, data, forbidden.value)
            if candidate is None:
                parse_failed = True
                continue
            if candidate:
                candidates.add(relative)
    return candidates, parse_failed


def _candidate_evidence(candidates: set[str]) -> str:
    ordered = sorted(candidates)
    suffix = ",..." if len(ordered) > 8 else ""
    return ",".join(ordered[:8]) + suffix


def _replacement_candidates(
    root: Path,
    corpus: list[Path],
    inventory: _CorpusInventory,
    selector: str,
) -> set[str]:
    kind, separator, token = selector.partition(":")
    if not separator or not token:
        return set()
    if kind in {"module", "import"}:
        return _module_candidates(
            root, corpus, inventory, token, package=True
        ) | _module_candidates(root, corpus, inventory, token, package=False)
    if kind == "symbol":
        return _symbol_candidates(root, inventory, token)
    if kind == "entrypoint":
        return _entrypoint_candidates(root, inventory, token)
    if kind == "config":
        return _config_candidates(root, inventory, token)
    return set()


def _git_removed_paths(root: Path, request: RemovalProofRequest) -> set[str]:
    try:
        diff = run_git(
            root,
            "diff",
            "--name-status",
            "--find-renames",
            request.baseline_revision,
            "--",
            *request.corpus_paths,
        ).decode()
    except Exception:
        return set()
    removed: set[str] = set()
    for record in filter(None, diff.splitlines()):
        fields = record.split("\t")
        if fields[0] == "D" and len(fields) == 2:
            removed.add(fields[1])
        elif fields[0].startswith("R") and len(fields) == 3:
            removed.add(fields[1])
    return removed


def prove_removal(root: Path, request: RemovalProofRequest) -> RemovalProofResponse:
    """Evaluate all frozen dimensions over one fingerprint-stable checkout generation."""
    corpus = [_contained(root, item) for item in request.corpus_paths]
    findings: list[RemovalFinding] = []
    dimensions: list[RemovalDimension] = []
    replacements: list[RemovalReplacement] = []
    excluded = generated = parse_failed = 0
    stable_fingerprint: str | None = None
    stable_corpus_fingerprint: str | None = None
    stable_inventory: _CorpusInventory | None = None
    findings_truncated = False

    for name in ("graph", "residual", "git", "replacement"):
        before = worktree_fingerprint(root)
        before_corpus, observed_inventory = _corpus_generation_fingerprint(root, corpus)
        if stable_inventory is None:
            stable_inventory = observed_inventory
        inventory = stable_inventory
        stable_fingerprint = before if stable_fingerprint is None else stable_fingerprint
        stable_corpus_fingerprint = (
            before_corpus if stable_corpus_fingerprint is None else stable_corpus_fingerprint
        )
        dimension_findings: list[RemovalFinding] = []

        if name in {"graph", "residual"}:
            excluded = max(excluded, inventory.excluded)
            generated = max(generated, inventory.generated)
            parse_failed = max(parse_failed, inventory.parse_failed + inventory.missing)
            for file_path in inventory.files:
                if name == "graph":
                    if file_path.suffix.lower() in {".py", ".pyi"}:
                        imports, parsed = _python_imports(file_path, inventory)
                        if not parsed:
                            parse_failed += 1
                        else:
                            for forbidden in request.forbidden:
                                if forbidden.kind not in {"module_path", "import"}:
                                    continue
                                module = _module_name(forbidden.value)
                                selector_kind, separator, selector_module = (
                                    forbidden.replacement_selector.partition(":")
                                )
                                replacement_preserves_identity = (
                                    separator
                                    and selector_kind == "module"
                                    and selector_module == module
                                    and len(
                                        _module_candidates(
                                            root,
                                            corpus,
                                            inventory,
                                            selector_module,
                                            package=True,
                                        )
                                    )
                                    == 1
                                )
                                if replacement_preserves_identity:
                                    continue
                                if module in imports or any(
                                    imported.startswith(f"{module}.") for imported in imports
                                ):
                                    if len(findings) + len(dimension_findings) >= _MAX_FINDINGS:
                                        findings_truncated = True
                                        break
                                    dimension_findings.append(
                                        RemovalFinding(
                                            dimension=name,
                                            kind=forbidden.kind,
                                            value=forbidden.value,
                                            path=file_path.relative_to(root).as_posix(),
                                            evidence=module,
                                        )
                                    )
                    continue
                else:
                    data = _read_admitted(inventory, file_path)
                    if data is None:
                        parse_failed += 1
                        continue
                    for forbidden in request.forbidden:
                        needle = forbidden.value.encode()
                        if needle in data:
                            if len(findings) + len(dimension_findings) >= _MAX_FINDINGS:
                                findings_truncated = True
                                break
                            dimension_findings.append(
                                RemovalFinding(
                                    dimension=name,
                                    kind=forbidden.kind,
                                    value=forbidden.value,
                                    path=file_path.relative_to(root).as_posix(),
                                    line=data[: data.index(needle)].count(b"\n") + 1,
                                    evidence=forbidden.value,
                                )
                            )
            if name == "graph":
                for forbidden in request.forbidden:
                    if forbidden.kind not in {"module_path", "symbol", "entrypoint", "config"}:
                        continue
                    legacy = _declaration_candidates(root, corpus, inventory, forbidden)
                    for path in sorted(legacy):
                        if len(findings) + len(dimension_findings) >= _MAX_FINDINGS:
                            findings_truncated = True
                            break
                        dimension_findings.append(
                            RemovalFinding(
                                dimension=name,
                                kind=forbidden.kind,
                                value=forbidden.value,
                                path=path,
                                evidence=path,
                            )
                        )
        elif name == "git":
            removed_paths = _git_removed_paths(root, request)
            baseline_files = _baseline_files(root, request)
            for forbidden in request.forbidden:
                if forbidden.kind == "module_path":
                    candidates = _baseline_module_candidates(
                        root,
                        request.corpus_paths,
                        request.baseline_revision,
                        _module_name(forbidden.value),
                    )
                    if len(candidates) != 1 or not candidates <= removed_paths:
                        dimension_findings.append(
                            RemovalFinding(
                                dimension=name,
                                kind="deletion_unproven",
                                value=forbidden.value,
                                evidence=_candidate_evidence(candidates),
                            )
                        )
                    continue
                if baseline_files is None:
                    dimension_findings.append(
                        RemovalFinding(
                            dimension=name,
                            kind="baseline_unavailable",
                            value=forbidden.value,
                        )
                    )
                    continue
                baseline_candidates, baseline_parse_failed = _baseline_declaration_candidates(
                    baseline_files, forbidden
                )
                current_candidates = _declaration_candidates(root, corpus, inventory, forbidden)
                if baseline_parse_failed:
                    parse_failed += 1
                    dimension_findings.append(
                        RemovalFinding(
                            dimension=name,
                            kind="baseline_parse_failed",
                            value=forbidden.value,
                        )
                    )
                if len(baseline_candidates) != 1 or current_candidates:
                    dimension_findings.append(
                        RemovalFinding(
                            dimension=name,
                            kind="deletion_unproven",
                            value=forbidden.value,
                            evidence=(
                                f"baseline={_candidate_evidence(baseline_candidates)};"
                                f"current={_candidate_evidence(current_candidates)}"
                            ),
                        )
                    )
        else:
            for forbidden in request.forbidden:
                replacement_candidates = _replacement_candidates(
                    root,
                    corpus,
                    inventory,
                    forbidden.replacement_selector,
                )
                status = (
                    "resolved"
                    if len(replacement_candidates) == 1
                    else "ambiguous"
                    if replacement_candidates
                    else "unresolved"
                )
                replacements.append(
                    RemovalReplacement(selector=forbidden.replacement_selector, status=status)
                )
                if status != "resolved":
                    dimension_findings.append(
                        RemovalFinding(
                            dimension=name,
                            kind="replacement",
                            value=forbidden.replacement_selector,
                            evidence=",".join(sorted(replacement_candidates)),
                        )
                    )

        parse_failed = max(parse_failed, inventory.parse_failed + inventory.missing)
        after = worktree_fingerprint(root)
        after_corpus, after_inventory = _corpus_generation_fingerprint(root, corpus)
        excluded = max(excluded, after_inventory.excluded)
        generated = max(generated, after_inventory.generated)
        parse_failed = max(parse_failed, after_inventory.parse_failed + after_inventory.missing)
        changed = (
            before != after
            or before != stable_fingerprint
            or before_corpus != stable_corpus_fingerprint
            or before_corpus != after_corpus
        )
        if len(findings) + len(dimension_findings) > _MAX_FINDINGS:
            dimension_findings = dimension_findings[: _MAX_FINDINGS - len(findings)]
            findings_truncated = True
        findings.extend(dimension_findings)
        dimensions.append(
            RemovalDimension(
                name=name,
                status="fingerprint_changed"
                if changed
                else "truncated"
                if findings_truncated and len(findings) >= _MAX_FINDINGS
                else "failed"
                if dimension_findings
                else "passed",
                finding_count=len(dimension_findings),
            )
        )

    fingerprint_changed = any(item.status == "fingerprint_changed" for item in dimensions)
    if findings_truncated:
        outcome = "truncated"
    elif excluded or generated or parse_failed:
        outcome = "incomplete_corpus"
        dimensions.append(
            RemovalDimension(
                name="corpus",
                status="incomplete",
                finding_count=excluded + generated + parse_failed,
            )
        )
    elif fingerprint_changed:
        outcome = "unresolved"
    elif findings:
        outcome = (
            "replacement_unproven"
            if any(item.status != "resolved" for item in replacements)
            else "unresolved"
        )
    else:
        outcome = "static_absence_proven"
    response = RemovalProofResponse(
        outcome=outcome,
        baseline_revision=request.baseline_revision,
        worktree_fingerprint=stable_fingerprint or "0" * 64,
        corpus_fingerprint=stable_corpus_fingerprint or "0" * 64,
        dimensions=dimensions,
        findings=findings,
        replacements=replacements,
        excluded_count=excluded,
        generated_count=generated,
        parse_failed_count=parse_failed,
        truncated=findings_truncated,
    )
    return RemovalProofResponse.model_validate(
        budget_code_map_result(response.model_dump(mode="json"), item_limit=_MAX_FINDINGS)
    )
