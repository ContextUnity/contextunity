"""Baseline Git evidence for static removal proof."""

from __future__ import annotations

import configparser
import io
import tarfile
import tomllib
from pathlib import Path
from typing import Protocol

from .contracts import RemovalForbidden, RemovalProofRequest
from .exceptions import LocalEvidenceUnavailableError
from .removal_proof_declarations import as_object, config_candidate_from_bytes, is_object_mapping
from .removal_proof_python import (
    module_name,
    python_imports_from_bytes,
    symbol_candidates_from_bytes,
)


class GitRunner(Protocol):
    """The fixed-argv Git callable consumed by baseline evidence functions."""

    def __call__(
        self,
        root: Path,
        *args: str,
        max_output_bytes: int = 4 * 1024 * 1024,
        timeout_seconds: float = 10,
    ) -> bytes: ...


def baseline_files(
    root: Path,
    request: RemovalProofRequest,
    git_runner: GitRunner,
    *,
    max_archive_bytes: int,
    max_entries: int,
    max_files: int,
    max_bytes: int,
) -> dict[str, bytes] | None:
    """Read one bounded baseline corpus snapshot through fixed-argv Git archive."""
    try:
        archive = git_runner(
            root,
            "archive",
            "--format=tar",
            request.baseline_revision,
            "--",
            *request.corpus_paths,
            max_output_bytes=max_archive_bytes,
        )
        files: dict[str, bytes] = {}
        consumed = entries = 0
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as snapshot:
            for member in snapshot:
                entries += 1
                if entries > max_entries:
                    return None
                if not member.isfile():
                    continue
                if len(files) >= max_files or consumed + member.size > max_bytes:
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


def baseline_module_candidates(
    root: Path,
    corpus_paths: list[str],
    baseline_revision: str,
    module: str,
    git_runner: GitRunner,
) -> set[str]:
    """Return exact baseline module paths, never suffix-decoy matches."""
    expected = Path(*module.split(".")).with_suffix(".py").as_posix()
    try:
        baseline_paths = set(
            git_runner(root, "ls-tree", "-r", "--name-only", baseline_revision, "--", *corpus_paths)
            .decode()
            .splitlines()
        )
    except (OSError, LocalEvidenceUnavailableError, UnicodeError):
        return set()
    exact: set[str] = set()
    for corpus_path in corpus_paths:
        base = corpus_path.rstrip("/")
        for prefix in (base, f"{base}/src"):
            candidate = f"{prefix}/{expected}"
            if candidate in baseline_paths:
                exact.add(candidate)
    return exact


def baseline_declaration_candidates(
    files: dict[str, bytes], forbidden: RemovalForbidden
) -> tuple[set[str], bool]:
    """Locate one baseline declaration and report malformed evidence fail-closed."""
    candidates: set[str] = set()
    parse_failed = False
    if forbidden.kind == "module_path":
        module = Path(*module_name(forbidden.value).split("."))
        suffixes = {module.with_suffix(".py").as_posix(), (module / "__init__.py").as_posix()}
        return {path for path in files if any(path.endswith(suffix) for suffix in suffixes)}, False
    for relative, data in files.items():
        path = Path(relative)
        if forbidden.kind == "symbol":
            found, parsed = symbol_candidates_from_bytes(path, data, forbidden.value)
            candidates.update(found)
            parse_failed |= not parsed
        elif forbidden.kind == "import" and path.suffix.lower() in {".py", ".pyi"}:
            imports, parsed = python_imports_from_bytes(path, data)
            parse_failed |= not parsed
            if parsed and (
                forbidden.value in imports
                or any(item.startswith(f"{forbidden.value}.") for item in imports)
            ):
                candidates.add(relative)
        elif forbidden.kind == "entrypoint":
            found, parsed = _baseline_entrypoint_candidate(path, data, forbidden.value)
            parse_failed |= not parsed
            if found:
                candidates.add(f"{relative}:{found}")
        elif forbidden.kind == "config" and path.suffix.lower() in {".yaml", ".yml", ".toml"}:
            found = config_candidate_from_bytes(path, data, forbidden.value)
            if found is None:
                parse_failed = True
            elif found:
                candidates.add(relative)
    return candidates, parse_failed


def _baseline_entrypoint_candidate(path: Path, data: bytes, name: str) -> tuple[str | None, bool]:
    if path.name == "pyproject.toml":
        try:
            document = as_object(tomllib.loads(data.decode("utf-8")))
        except (UnicodeError, tomllib.TOMLDecodeError):
            return None, False
        project = document.get("project") if is_object_mapping(document) else None
        scripts = project.get("scripts") if is_object_mapping(project) else None
        return (
            f"project.scripts.{name}" if is_object_mapping(scripts) and name in scripts else None,
            True,
        )
    if path.name != "setup.cfg":
        return None, True
    parser = configparser.ConfigParser()
    try:
        parser.read_string(data.decode("utf-8"))
        raw = parser.get("options.entry_points", "console_scripts", fallback="")
    except (UnicodeError, configparser.Error):
        return None, False
    return (
        f"console_scripts.{name}"
        if any(line.partition("=")[0].strip() == name for line in raw.splitlines() if "=" in line)
        else None,
        True,
    )


def git_removed_paths(root: Path, request: RemovalProofRequest, git_runner: GitRunner) -> set[str]:
    """Return deleted or renamed-away paths from the fixed baseline diff."""
    try:
        diff = git_runner(
            root,
            "diff",
            "--name-status",
            "--find-renames",
            request.baseline_revision,
            "--",
            *request.corpus_paths,
        ).decode()
    except (OSError, LocalEvidenceUnavailableError, UnicodeError):
        return set()
    removed: set[str] = set()
    for record in filter(None, diff.splitlines()):
        fields = record.split("\t")
        if fields[0] == "D" and len(fields) == 2:
            removed.add(fields[1])
        elif fields[0].startswith("R") and len(fields) == 3:
            removed.add(fields[1])
    return removed
