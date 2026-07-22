# pyright: reportPrivateUsage=false
"""Descriptor-snapshotted bounded ast-grep workspace search."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path, PurePosixPath
from typing import Annotated, BinaryIO, Literal

from contextunity.core.config import get_env
from contextunity.core.types import is_object_dict
from pydantic import Field

from .constants import (
    _AST_LANGUAGES,
    _AST_SUFFIXES,
    _MAX_AST_FILE_BYTES,
    _MAX_AST_INPUT_BYTES,
    _MAX_AST_INPUT_FILES,
    _MAX_AST_PATHS,
    _MAX_AST_PATTERN_CHARS,
    _MAX_AST_RESULTS,
    _MAX_AST_TIMEOUT_SECONDS,
    _MAX_OUTPUT_BYTES,
    _MAX_SNIPPET_CHARS,
    _MAX_SNIPPET_LINES,
)
from .contracts import AstGrepMatch, AstGrepResult
from .exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceInvariantError,
    LocalEvidenceUnavailableError,
)
from .identity import LocalWorkspace, normalize_relative_path, resolve_ast_path
from .runtime import _workspace
from .source_snapshot import SourceSnapshot, source_snapshot


def _subprocess_environment() -> dict[str, str]:
    """Return the minimal non-interactive environment for fixed local binaries."""
    return {"LC_ALL": "C", "PATH": get_env("PATH") or ""}


def _drain_stream(stream: BinaryIO, buffer: bytearray, overflow: list[bool]) -> None:
    """Drain one subprocess pipe while retaining only its bounded prefix."""
    total = 0
    while True:
        chunk = stream.read(8192)
        if not chunk:
            return
        total += len(chunk)
        if len(buffer) < _MAX_OUTPUT_BYTES:
            remaining = _MAX_OUTPUT_BYTES - len(buffer)
            buffer.extend(chunk[:remaining])
        if total > _MAX_OUTPUT_BYTES:
            overflow[0] = True


def _run_ast_grep(command: list[str], *, cwd: Path, timeout_seconds: int) -> tuple[bytes, bytes]:
    """Run fixed-argv ast-grep with timeout and bounded output retention."""
    try:
        process = subprocess.Popen(
            command,
            cwd=str(cwd),
            env=_subprocess_environment(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except FileNotFoundError as error:
        raise LocalEvidenceUnavailableError(
            "ast-grep is unavailable for local evidence search"
        ) from error
    assert process.stdout is not None
    assert process.stderr is not None
    stdout = bytearray()
    stderr = bytearray()
    stdout_overflow = [False]
    stderr_overflow = [False]
    readers = [
        threading.Thread(target=_drain_stream, args=(process.stdout, stdout, stdout_overflow)),
        threading.Thread(target=_drain_stream, args=(process.stderr, stderr, stderr_overflow)),
    ]
    for reader in readers:
        reader.start()
    try:
        exit_code = process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as error:
        process.kill()
        _ = process.wait(timeout=5)
        raise LocalEvidenceUnavailableError(
            f"ast-grep timed out after {timeout_seconds}s"
        ) from error
    finally:
        for reader in readers:
            reader.join(timeout=5)
    if any(reader.is_alive() for reader in readers):
        raise LocalEvidenceInvariantError("ast-grep output stream did not close")
    if stdout_overflow[0] or stderr_overflow[0]:
        raise LocalEvidenceInvariantError("ast-grep output exceeded the local evidence limit")
    if exit_code == 1 and not stdout:
        return b"", b""
    if exit_code != 0:
        diagnostic = bytes(stderr[:8_192]).decode("utf-8", errors="replace").lower()
        syntax_markers = (
            "invalid pattern",
            "pattern parse error",
            "failed to parse pattern",
            "patternerror",
        )
        if exit_code == 2 and any(marker in diagnostic for marker in syntax_markers):
            raise LocalEvidenceInvalidArgumentError("ast-grep rejected the structural pattern")
        raise LocalEvidenceUnavailableError("ast-grep search failed")
    return bytes(stdout), bytes(stderr)


def _json_int(value: object, *, field: str) -> int:
    """Narrow a JSON integer field without accepting booleans."""
    if type(value) is not int:
        raise LocalEvidenceInvariantError(f"ast-grep returned malformed {field}")
    return value


def _json_text(value: object, *, field: str) -> str:
    """Narrow a JSON string field from ast-grep output."""
    if not isinstance(value, str):
        raise LocalEvidenceInvariantError(f"ast-grep returned malformed {field}")
    return value


def _walk_ast_source_paths(
    workspace: LocalWorkspace,
    root: Path,
    suffixes: frozenset[str],
) -> list[str]:
    """Walk one source root while pruning blocked and symlinked subtrees."""
    selected: list[str] = []
    for directory, directory_names, file_names in os.walk(root, topdown=True):
        current = Path(directory)
        retained_directories: list[str] = []
        for name in directory_names:
            candidate = current / name
            if candidate.is_symlink():
                continue
            relative = candidate.relative_to(workspace.root).as_posix()
            try:
                normalize_relative_path(relative, allow_secret_source_namespace=True)
            except LocalEvidenceInvalidArgumentError:
                continue
            retained_directories.append(name)
        directory_names[:] = retained_directories

        for name in file_names:
            candidate = current / name
            if candidate.is_symlink() or candidate.suffix.lower() not in suffixes:
                continue
            relative = candidate.relative_to(workspace.root).as_posix()
            try:
                normalize_relative_path(relative, allow_secret_source_namespace=True)
            except LocalEvidenceInvalidArgumentError:
                continue
            selected.append(relative)
            if len(selected) > _MAX_AST_INPUT_FILES:
                raise LocalEvidenceUnavailableError("ast-grep source exceeds its file bound")
    return selected


def _ast_source_paths(
    workspace: LocalWorkspace,
    requested_paths: list[str],
    language: str,
) -> tuple[list[str], list[str]]:
    """Resolve requested selectors to bounded language-matched snapshot source names."""
    suffixes = _AST_SUFFIXES[language]
    selected: set[str] = set()
    normalized_requests: list[str] = []
    for raw in requested_paths:
        resolved = resolve_ast_path(workspace, raw)
        relative_request = resolved.relative_to(workspace.root).as_posix()
        normalized_requests.append(relative_request)
        if resolved.is_file():
            if resolved.suffix.lower() not in suffixes:
                raise LocalEvidenceInvalidArgumentError(
                    f"{language} AST search requires a matching source suffix"
                )
            selected.add(relative_request)
        else:
            selected.update(_walk_ast_source_paths(workspace, resolved, suffixes))
        if len(selected) > _MAX_AST_INPUT_FILES:
            raise LocalEvidenceUnavailableError("ast-grep source exceeds its file bound")
    return sorted(selected), normalized_requests


def _match_text_preview(text: str) -> tuple[str, bool]:
    """Return a bounded preview containing only complete source lines."""
    lines = text.splitlines()
    if len(lines) <= _MAX_SNIPPET_LINES and len(text) <= _MAX_SNIPPET_CHARS:
        return text, False

    budget = _MAX_SNIPPET_CHARS - len("\n…")
    preview_lines: list[str] = []
    consumed = 0
    for line in lines[:_MAX_SNIPPET_LINES]:
        added = len(line) + (1 if preview_lines else 0)
        if consumed + added > budget:
            break
        preview_lines.append(line)
        consumed += added
    preview = "\n".join(preview_lines)
    return f"{preview}\n…" if preview else "…", True


def _parse_ast_match(
    raw: object,
    workspace: LocalWorkspace,
    snapshot: SourceSnapshot,
) -> AstGrepMatch:
    """Validate one ast-grep stream object and map its snapshot path to the worktree."""
    if not is_object_dict(raw):
        raise LocalEvidenceInvariantError("ast-grep returned a non-object match")
    raw_file = _json_text(raw.get("file"), field="file")
    resolved = Path(raw_file).resolve()
    try:
        relative = resolved.relative_to(snapshot.root).as_posix()
    except ValueError as error:
        raise LocalEvidenceInvariantError(
            "ast-grep returned a match outside its bounded source snapshot"
        ) from error
    relative = normalize_relative_path(relative, allow_secret_source_namespace=True)
    if PurePosixPath(relative).parts[0] not in {"packages", "services", "extensions"}:
        raise LocalEvidenceInvariantError("ast-grep returned a match outside source roots")

    range_value = raw.get("range")
    if not is_object_dict(range_value):
        raise LocalEvidenceInvariantError("ast-grep returned malformed range")
    start = range_value.get("start")
    end = range_value.get("end")
    if not is_object_dict(start) or not is_object_dict(end):
        raise LocalEvidenceInvariantError("ast-grep returned malformed range coordinates")
    text = _json_text(raw.get("text"), field="text")
    preview, text_truncated = _match_text_preview(text)
    return AstGrepMatch(
        path=relative,
        line=_json_int(start.get("line"), field="range.start.line") + 1,
        column=_json_int(start.get("column"), field="range.start.column"),
        end_line=_json_int(end.get("line"), field="range.end.line") + 1,
        end_column=_json_int(end.get("column"), field="range.end.column"),
        text=preview,
        text_truncated=text_truncated,
    )


def ast_grep_search(
    pattern: Annotated[
        str,
        Field(
            min_length=1,
            max_length=4096,
            description="Valid ast-grep code pattern using metavariables such as $X or $$$ARGS.",
        ),
    ],
    language: Annotated[
        Literal["javascript", "python", "typescript"],
        Field(description="Parser language for the structural pattern."),
    ],
    paths: Annotated[
        list[str] | None,
        Field(
            description=(
                "Up to 16 repository-relative files/directories; defaults to source roots."
            )
        ),
    ] = None,
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum returned matches; default 50.")
    ] = 50,
    timeout_seconds: Annotated[
        int, Field(ge=1, le=30, description="Subprocess timeout in seconds; default 10.")
    ] = 10,
) -> AstGrepResult:
    """Run bounded read-only ast-grep over allowlisted worktree source paths."""
    if not pattern or len(pattern) > _MAX_AST_PATTERN_CHARS:
        raise LocalEvidenceInvalidArgumentError(
            f"pattern must be 1-{_MAX_AST_PATTERN_CHARS} characters"
        )
    if language not in _AST_LANGUAGES:
        raise LocalEvidenceInvalidArgumentError("Unsupported ast-grep language")
    if limit < 1 or limit > _MAX_AST_RESULTS:
        raise LocalEvidenceInvalidArgumentError(f"limit must be between 1 and {_MAX_AST_RESULTS}")
    if timeout_seconds < 1 or timeout_seconds > _MAX_AST_TIMEOUT_SECONDS:
        raise LocalEvidenceInvalidArgumentError(
            f"timeout_seconds must be between 1 and {_MAX_AST_TIMEOUT_SECONDS}"
        )

    workspace = _workspace()
    requested_paths = paths or ["packages", "services", "extensions"]
    if len(requested_paths) > _MAX_AST_PATHS:
        raise LocalEvidenceInvalidArgumentError(f"ast-grep accepts at most {_MAX_AST_PATHS} paths")
    source_paths, normalized_requests = _ast_source_paths(workspace, requested_paths, language)
    if not source_paths:
        return AstGrepResult(
            workspace_id=workspace.workspace_id,
            language=language,
            paths=normalized_requests,
            match_count=0,
            truncated=False,
            matches=[],
        )
    with source_snapshot(
        workspace.root,
        source_paths,
        cache_dir=workspace.cache_dir,
        max_files=_MAX_AST_INPUT_FILES,
        max_file_bytes=_MAX_AST_FILE_BYTES,
        max_total_bytes=_MAX_AST_INPUT_BYTES,
    ) as snapshot:
        snapshot_requests = [snapshot.root / relative for relative in normalized_requests]
        command = [
            "ast-grep",
            "run",
            "--pattern",
            pattern,
            "--lang",
            language,
            "--json=stream",
            "--color",
            "never",
            "--threads",
            "1",
            *(str(path) for path in snapshot_requests if path.exists()),
        ]
        stdout, _stderr = _run_ast_grep(command, cwd=snapshot.root, timeout_seconds=timeout_seconds)
        matches: list[AstGrepMatch] = []
        truncated = False
        for line in stdout.decode("utf-8", errors="strict").splitlines():
            if not line:
                continue
            try:
                decoded: object = json.loads(line)
            except json.JSONDecodeError as error:
                raise LocalEvidenceInvariantError(
                    "ast-grep returned invalid JSON stream output"
                ) from error
            if len(matches) >= limit:
                truncated = True
                break
            matches.append(_parse_ast_match(decoded, workspace, snapshot))
        return AstGrepResult(
            workspace_id=workspace.workspace_id,
            language=language,
            paths=normalized_requests,
            match_count=len(matches),
            truncated=truncated,
            matches=matches,
        )
