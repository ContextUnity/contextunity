"""Bounded document source discovery, admission, and Markdown chunking."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import time
from pathlib import Path, PurePosixPath
from typing import TypedDict

MAX_DISCOVERED_DOCS = 4_096
MAX_DISCOVERY_ENTRIES = 20_000
MAX_DISCOVERY_DEPTH = 32
MAX_DISCOVERY_SECONDS = 5.0
MAX_CHUNK_CHARS = 4_096
MAX_RETURNED_CHUNK_CHARS = 4_096

_BLOCKED_PARTS = frozenset(
    {
        ".git",
        ".contextunity",
        ".venv",
        "__pycache__",
        "contextunity-llm-context",
        "node_modules",
        "secret",
        "secrets",
    }
)
_PRIVATE_KEY_MARKERS = (
    "-----BEGIN PRIVATE KEY-----",
    "-----BEGIN RSA PRIVATE KEY-----",
    "-----BEGIN EC PRIVATE KEY-----",
    "-----BEGIN OPENSSH PRIVATE KEY-----",
)
_CREDENTIAL_ASSIGNMENT = re.compile(
    r"(?im)^\s*(?:api[_-]?key|access[_-]?token|client[_-]?secret|password)\s*[:=]\s*[\"']?[A-Za-z0-9_+/=-]{24,}"
)
DOCUMENT_SOURCE_EXTENSIONS = frozenset({".md", ".py", ".proto", ".yaml", ".yml"})


class DiscoveredDoc(TypedDict):
    service: str
    source_group: str
    rel_path: str
    path: str


SERVICES: dict[str, str] = {
    "contextunity.core": "packages/core",
    "contextunity.brain": "services/brain",
    "contextunity.commerce": "extensions/commerce",
    "contextunity.router": "services/router",
    "contextunity.forge": "services/forge",
    "contextunity.worker": "services/worker",
    "contextunity.shield": "services/shield",
}


def _component_for_source(source_path: str) -> str:
    """Return the component identity used by the public ``service`` filter."""
    relative = PurePosixPath(source_path)
    parts = relative.parts
    if len(parts) >= 2 and parts[0] in {"services", "packages", "extensions"}:
        return parts[1]
    if len(parts) >= 4 and parts[:3] in {
        ("docs", "reference", "api"),
        ("docs", "ref", "api"),
    }:
        stem = relative.stem
        for prefix in ("services-", "packages-", "extensions-"):
            if stem.startswith(prefix) and len(stem) > len(prefix):
                return stem.removeprefix(prefix)
    return "contextunity"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _secret_like_path(relative: Path) -> bool:
    return any(
        part.lower() in _BLOCKED_PARTS or part.startswith(".") or part.lower().startswith(".env")
        for part in relative.parts
    )


def _has_symlink_component(root: Path, relative: Path) -> bool:
    """Return true when any lexical path component is a symlink."""
    current = root
    for component in relative.parts:
        current /= component
        if current.is_symlink():
            return True
    return False


def validate_document_source_path(source_path: str) -> None:
    """Reject hidden and secret-like repository-relative documentation paths."""
    relative = Path(source_path)
    if relative.is_absolute() or ".." in relative.parts or _secret_like_path(relative):
        raise ValueError("secret_like_source_path")


def validate_document_content(content: str) -> None:
    """Reject high-confidence credential material without returning matched content."""
    if any(marker in content for marker in _PRIVATE_KEY_MARKERS) or _CREDENTIAL_ASSIGNMENT.search(
        content
    ):
        raise ValueError("secret_like_content")


def read_document_source_bytes(
    workspace_root: Path, source_path: str, *, max_file_bytes: int
) -> bytes:
    """Read one bounded regular file through no-follow descriptors anchored at the workspace."""
    validate_document_source_path(source_path)
    if max_file_bytes < 1:
        raise ValueError("invalid_file_size_bound")
    parts = Path(source_path).parts
    if not parts:
        raise ValueError("invalid_source_path")
    descriptors: list[int] = []
    try:
        directory_fd = os.open(workspace_root, os.O_RDONLY | os.O_DIRECTORY)
        descriptors.append(directory_fd)
        for component in parts[:-1]:
            directory_fd = os.open(
                component,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=directory_fd,
            )
            descriptors.append(directory_fd)
        source_fd = os.open(
            parts[-1],
            os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW,
            dir_fd=directory_fd,
        )
        descriptors.append(source_fd)
        source_stat = os.fstat(source_fd)
        if not stat.S_ISREG(source_stat.st_mode):
            raise ValueError("invalid_source_path")
        if source_stat.st_size > max_file_bytes:
            raise ValueError("file_too_large")
        content = bytearray()
        while len(content) <= max_file_bytes:
            chunk = os.read(source_fd, min(64 * 1024, max_file_bytes + 1 - len(content)))
            if not chunk:
                break
            content.extend(chunk)
        if len(content) > max_file_bytes:
            raise ValueError("file_too_large")
        raw = bytes(content)
        try:
            validate_document_content(raw.decode("utf-8"))
        except UnicodeDecodeError as error:
            raise ValueError("invalid_document_encoding") from error
        return raw
    except OSError as error:
        raise ValueError("invalid_source_path") from error
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _walk_documents(root: Path) -> list[Path]:
    started = time.monotonic()
    entries = 0
    found: list[Path] = []
    root_depth = len(root.parts)
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            with os.scandir(directory) as iterator:
                children = sorted(iterator, key=lambda entry: entry.name, reverse=True)
        except OSError as error:
            raise ValueError("Documentation discovery failed") from error
        for entry in children:
            entries += 1
            if entries > MAX_DISCOVERY_ENTRIES:
                raise ValueError("Documentation discovery exceeds its entry budget")
            if time.monotonic() - started > MAX_DISCOVERY_SECONDS:
                raise ValueError("Documentation discovery exceeds its time budget")
            path = Path(entry.path)
            relative = path.relative_to(root)
            if _secret_like_path(relative):
                continue
            if entry.is_dir(follow_symlinks=False):
                if len(path.parts) - root_depth >= MAX_DISCOVERY_DEPTH:
                    raise ValueError("Documentation discovery exceeds its depth budget")
                stack.append(path)
            elif (
                entry.is_file(follow_symlinks=False)
                and path.suffix.lower() in DOCUMENT_SOURCE_EXTENSIONS
            ):
                found.append(path)
    return found


def discover_docs(
    *,
    workspace_path: Path,
    monorepo_path: Path,
    librarian_roots: tuple[str, ...],
    service_filter: str | None = None,
    paths: list[str] | None = None,
) -> list[DiscoveredDoc]:
    """Find admitted source files below ContextUnity with deterministic traversal budgets."""
    docs: list[DiscoveredDoc] = []
    workspace = workspace_path.resolve()
    monorepo = monorepo_path.resolve()

    def add_document(path: Path, *, explicit: bool) -> None:
        if path.is_symlink() or not path.is_file():
            return
        if path.suffix.lower() not in DOCUMENT_SOURCE_EXTENSIONS:
            if explicit:
                raise ValueError("Unsupported documentation source extension")
            return
        resolved = path.resolve()
        try:
            resolved.relative_to(workspace)
            relative = resolved.relative_to(monorepo)
        except ValueError:
            return
        if _secret_like_path(relative):
            return
        source_path = relative.as_posix()
        if "reference/api" in source_path or "ref/api" in source_path:
            source_group = "contextunity.api"
        elif path.name == "AGENTS.md":
            source_group = "contextunity.workspace"
        elif source_path.startswith("docs/"):
            source_group = "contextunity.docs"
        else:
            source_group = "contextunity.workspace"
        if len(docs) >= MAX_DISCOVERED_DOCS:
            raise ValueError(f"Documentation discovery exceeds {MAX_DISCOVERED_DOCS} files")
        docs.append(
            {
                "service": _component_for_source(source_path),
                "source_group": source_group,
                "path": str(resolved),
                "rel_path": source_path,
            }
        )

    if service_filter:
        service = SERVICES.get(service_filter)
        if service is None:
            return []
        service_relative = Path(service)
        if _has_symlink_component(monorepo, service_relative):
            return []
        service_root = (monorepo / service_relative).resolve()
        try:
            service_root.relative_to(workspace)
            service_root.relative_to(monorepo)
        except ValueError:
            return []
        if not service_root.is_dir():
            return []
        for document in _walk_documents(service_root):
            add_document(document, explicit=False)
        unique = {doc["rel_path"]: doc for doc in docs}
        return sorted(unique.values(), key=lambda doc: doc["rel_path"])

    requested = tuple(paths) if paths is not None else librarian_roots
    for raw_path in requested:
        relative = Path(raw_path)
        if relative.is_absolute() or ".." in relative.parts:
            continue
        unresolved = workspace / relative
        if _has_symlink_component(workspace, relative):
            continue
        candidate = unresolved.resolve()
        try:
            candidate.relative_to(workspace)
            candidate.relative_to(monorepo)
        except ValueError:
            continue
        if candidate.is_file():
            add_document(candidate, explicit=paths is not None)
        elif candidate.is_dir():
            for doc in _walk_documents(candidate):
                add_document(doc, explicit=False)

    unique = {doc["rel_path"]: doc for doc in docs}
    return sorted(unique.values(), key=lambda doc: doc["rel_path"])


def _split_text(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split losslessly, preferring paragraphs, lines, and then words."""
    pieces: list[str] = []
    remaining = text
    while len(remaining) > limit:
        window = remaining[:limit]
        split_at = 0
        for delimiter in ("\n\n", "\n", " ", "\t"):
            delimiter_index = window.rfind(delimiter)
            if delimiter_index >= 0:
                split_at = delimiter_index + len(delimiter)
                break
        if split_at <= 0:
            split_at = limit
        pieces.append(remaining[:split_at])
        remaining = remaining[split_at:]
    if remaining:
        pieces.append(remaining)
    return pieces


def _append_chunk(chunks: list[dict[str, str]], *, section: str, content: str) -> None:
    for piece in _split_text(content):
        chunks.append({"section": section, "content": piece})


def chunk_markdown(text: str) -> list[dict[str, str]]:
    """Split Markdown deterministically and guarantee bounded, lossless chunk content."""
    chunks: list[dict[str, str]] = []
    for part in re.split(r"(?=^## )", text, flags=re.MULTILINE):
        if not part:
            continue
        heading = re.match(r"^(#{2,3})\s+(.+)", part)
        section = heading.group(2).strip() if heading else "Introduction"
        if len(part) <= MAX_CHUNK_CHARS:
            _append_chunk(chunks, section=section, content=part)
            continue
        for subsection in re.split(r"(?=^### )", part, flags=re.MULTILINE):
            if not subsection:
                continue
            match = re.match(r"^###\s+(.+)", subsection)
            subsection_name = f"{section} > {match.group(1).strip()}" if match else section
            _append_chunk(chunks, section=subsection_name, content=subsection)

    merged: list[dict[str, str]] = []
    for chunk in chunks:
        if (
            merged
            and merged[-1]["section"] == chunk["section"]
            and len(merged[-1]["content"]) < 100
            and len(merged[-1]["content"]) + len(chunk["content"]) <= MAX_CHUNK_CHARS
        ):
            previous = merged.pop()
            chunk = {
                "section": chunk["section"],
                "content": previous["content"] + chunk["content"],
            }
        if len(chunk["content"]) > MAX_RETURNED_CHUNK_CHARS:
            raise ValueError("Documentation chunk exceeds its response bound")
        merged.append(chunk)
    return merged


__all__ = [
    "MAX_DISCOVERED_DOCS",
    "MAX_DISCOVERY_ENTRIES",
    "SERVICES",
    "DiscoveredDoc",
    "DOCUMENT_SOURCE_EXTENSIONS",
    "chunk_markdown",
    "discover_docs",
    "read_document_source_bytes",
    "sha256_text",
    "validate_document_content",
    "validate_document_source_path",
]
