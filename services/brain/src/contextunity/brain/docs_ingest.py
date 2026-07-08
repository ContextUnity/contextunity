"""Documentation-as-memory ingestion under the canonical ``_doc`` tenant."""

from __future__ import annotations

import ast
import hashlib
import re
import textwrap
import uuid
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Sequence

from contextunity.core.types import JsonDict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.contracts import BrainStorageProtocol

DOC_TENANT_ID = "_doc"
DEFAULT_VISIBILITY = "internal"
DEFAULT_LIFECYCLE = "draft"
DOCUMENTATION_CELL_KIND = "documentation"

ALLOWED_DOC_TYPES = frozenset(
    {
        "adr",
        "agents_md",
        "api",
        "architecture",
        "changelog",
        "config",
        "config_ref",
        "phase_plan",
        "proto_rpc",
        "proto_service",
        "rpc_reference",
        "runbook",
        "test_runbook",
        "tutorial",
    }
)

_DOC_COMMENT_RE = re.compile(r"^\s*#\s*\[DOC:([A-Za-z][A-Za-z0-9_-]*)\]\s*(.+?)\s*$")
_SERVICE_RE = re.compile(
    r"\bservice\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{(?P<body>.*?)\n\s*\}", re.DOTALL
)
_RPC_RE = re.compile(
    r"\brpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*"
    r"\(\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\)\s*"
    r"returns\s*\(\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\)",
    re.MULTILINE,
)
_YAML_KEY_RE = re.compile(r"^(?P<indent>\s*)(?P<key>[A-Za-z_][A-Za-z0-9_-]*)\s*:")


@dataclass(frozen=True)
class DocumentationCellSource:
    """Validated source record ready to be written as a documentation BrainCell."""

    content: str
    source_path: str
    doc_type: str
    symbol: str
    phase: int = 3
    visibility: str = DEFAULT_VISIBILITY
    lifecycle: str = DEFAULT_LIFECYCLE
    metadata: JsonDict = field(default_factory=dict)


def _validate_doc_type(doc_type: str) -> str:
    normalized = doc_type.strip()
    if normalized not in ALLOWED_DOC_TYPES:
        allowed = ", ".join(sorted(ALLOWED_DOC_TYPES))
        raise BrainValidationError(
            f"unsupported documentation type '{doc_type}'; allowed: {allowed}"
        )
    return normalized


def _stable_identity(source_path: str, symbol: str | None) -> str:
    normalized_path = PurePosixPath(source_path).as_posix()
    normalized_symbol = (symbol or "").strip()
    return f"{normalized_path}#{normalized_symbol}" if normalized_symbol else normalized_path


def _deterministic_doc_id(source_path: str, symbol: str | None = None) -> str:
    return str(
        uuid.uuid5(uuid.NAMESPACE_URL, f"contextunity.doc.{_stable_identity(source_path, symbol)}")
    )


def content_hash_of(content: str) -> str:
    """Return a stable source hash for documentation content."""
    return f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"


def _metadata_for(source: DocumentationCellSource, source_hash: str) -> JsonDict:
    metadata: JsonDict = dict(source.metadata)
    metadata.update(
        {
            "doc_type": source.doc_type,
            "source_path": source.source_path,
            "source_hash": source_hash,
            "symbol": source.symbol,
            "phase": source.phase,
            "visibility": source.visibility,
            "lifecycle": source.lifecycle,
            "lifecycle_state": source.lifecycle,
        }
    )
    return metadata


async def ingest_documentation_cell(
    storage: BrainStorageProtocol,
    *,
    content: str,
    source_path: str,
    doc_type: str,
    phase: int,
    symbol: str | None = None,
    visibility: str = DEFAULT_VISIBILITY,
    lifecycle: str = DEFAULT_LIFECYCLE,
    metadata: JsonDict | None = None,
) -> str:
    """Upsert one documentation BrainCell under ``_doc`` through ``upsert_cell``."""
    clean_doc_type = _validate_doc_type(doc_type)
    clean_symbol = symbol or PurePosixPath(source_path).name
    doc_id = _deterministic_doc_id(source_path, clean_symbol)
    source_hash = content_hash_of(content)
    source = DocumentationCellSource(
        content=content,
        source_path=PurePosixPath(source_path).as_posix(),
        doc_type=clean_doc_type,
        symbol=clean_symbol,
        phase=phase,
        visibility=visibility,
        lifecycle=lifecycle,
        metadata=dict(metadata or {}),
    )
    await storage.upsert_cell(
        tenant_id=DOC_TENANT_ID,
        cell_id=doc_id,
        cell_kind=DOCUMENTATION_CELL_KIND,
        content=content,
        metadata=_metadata_for(source, source_hash),
        content_hash=source_hash,
        source_type="documentation",
        source_ref=_stable_identity(source.source_path, source.symbol),
        confidence=1.0,
        visibility=visibility,
    )
    return doc_id


async def ingest_documentation_sources(
    storage: BrainStorageProtocol,
    sources: Sequence[DocumentationCellSource],
) -> list[str]:
    """Write validated documentation source records as BrainCells."""
    ids: list[str] = []
    for source in sources:
        ids.append(
            await ingest_documentation_cell(
                storage,
                content=source.content,
                source_path=source.source_path,
                doc_type=source.doc_type,
                phase=source.phase,
                symbol=source.symbol,
                visibility=source.visibility,
                lifecycle=source.lifecycle,
                metadata=source.metadata,
            )
        )
    return ids


def extract_doc_comment_cells(
    source_path: str,
    content: str,
    *,
    phase: int = 3,
    visibility: str = DEFAULT_VISIBILITY,
    lifecycle: str = DEFAULT_LIFECYCLE,
) -> list[DocumentationCellSource]:
    """Extract ``[DOC:type]`` code comments into documentation source records."""
    cells: list[DocumentationCellSource] = []
    source = textwrap.dedent(content)
    for line_no, line in enumerate(source.splitlines(), start=1):
        match = _DOC_COMMENT_RE.match(line)
        if match is None:
            continue
        doc_type = _validate_doc_type(match.group(1))
        text = match.group(2).strip()
        symbol = f"line:{line_no}"
        cells.append(
            DocumentationCellSource(
                content=text,
                source_path=source_path,
                doc_type=doc_type,
                symbol=symbol,
                phase=phase,
                visibility=visibility,
                lifecycle=lifecycle,
                metadata={"line": line_no},
            )
        )
    return cells


def extract_proto_documentation_cells(
    source_path: str,
    content: str,
    *,
    phase: int = 3,
    visibility: str = DEFAULT_VISIBILITY,
    lifecycle: str = DEFAULT_LIFECYCLE,
) -> list[DocumentationCellSource]:
    """Extract proto services and RPCs into documentation source records."""
    cells: list[DocumentationCellSource] = []
    source = textwrap.dedent(content)
    for service_match in _SERVICE_RE.finditer(source):
        service_name = service_match.group(1)
        body = service_match.group("body")
        cells.append(
            DocumentationCellSource(
                content=f"Proto service {service_name}.",
                source_path=source_path,
                doc_type="proto_service",
                symbol=service_name,
                phase=phase,
                visibility=visibility,
                lifecycle=lifecycle,
            )
        )
        for rpc_match in _RPC_RE.finditer(body):
            rpc_name = rpc_match.group(1)
            request_type = rpc_match.group(2)
            response_type = rpc_match.group(3)
            symbol = f"{service_name}.{rpc_name}"
            cells.append(
                DocumentationCellSource(
                    content=f"Proto RPC {symbol}: {request_type} -> {response_type}.",
                    source_path=source_path,
                    doc_type="rpc_reference",
                    symbol=symbol,
                    phase=phase,
                    visibility=visibility,
                    lifecycle=lifecycle,
                    metadata={
                        "request_type": request_type,
                        "response_type": response_type,
                    },
                )
            )
    return cells


def extract_yaml_config_cells(
    source_path: str,
    content: str,
    *,
    phase: int = 3,
    visibility: str = DEFAULT_VISIBILITY,
    lifecycle: str = DEFAULT_LIFECYCLE,
) -> list[DocumentationCellSource]:
    """Extract YAML config keys into documentation source records."""
    cells: list[DocumentationCellSource] = []
    stack: list[tuple[int, str]] = []
    source = textwrap.dedent(content)
    for line_no, line in enumerate(source.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _YAML_KEY_RE.match(line)
        if match is None:
            continue
        indent = len(match.group("indent"))
        key = match.group("key")
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, key))
        symbol = ".".join(part for _, part in stack)
        cells.append(
            DocumentationCellSource(
                content=f"Config key {symbol} in {source_path}.",
                source_path=source_path,
                doc_type="config_ref",
                symbol=symbol,
                phase=phase,
                visibility=visibility,
                lifecycle=lifecycle,
                metadata={"line": line_no, "config_key": symbol},
            )
        )
    return cells


def extract_pydantic_config_cells(
    source_path: str,
    content: str,
    *,
    phase: int = 3,
    visibility: str = DEFAULT_VISIBILITY,
    lifecycle: str = DEFAULT_LIFECYCLE,
) -> list[DocumentationCellSource]:
    """Extract Pydantic-style config class fields into documentation source records."""
    try:
        tree = ast.parse(textwrap.dedent(content))
    except SyntaxError as exc:
        raise BrainValidationError(
            f"invalid Python source for documentation ingestion: {source_path}"
        ) from exc

    cells: list[DocumentationCellSource] = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        if not (node.name.endswith("Config") or node.name.endswith("Settings")):
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
                continue
            field_name = stmt.target.id
            annotation = ast.unparse(stmt.annotation)
            symbol = f"{node.name}.{field_name}"
            cells.append(
                DocumentationCellSource(
                    content=f"Pydantic config field {symbol}: {annotation}.",
                    source_path=source_path,
                    doc_type="config_ref",
                    symbol=symbol,
                    phase=phase,
                    visibility=visibility,
                    lifecycle=lifecycle,
                    metadata={
                        "class_name": node.name,
                        "field_name": field_name,
                        "annotation": annotation,
                    },
                )
            )
    return cells


def build_test_generated_documentation_cell(
    *,
    source_path: str,
    test_name: str,
    content: str,
    doc_type: str,
    phase: int = 3,
    visibility: str = DEFAULT_VISIBILITY,
    lifecycle: str = DEFAULT_LIFECYCLE,
) -> DocumentationCellSource:
    """Build a changelog/runbook source record generated by a test."""
    clean_doc_type = _validate_doc_type(doc_type)
    if clean_doc_type not in {"changelog", "runbook", "test_runbook"}:
        raise BrainValidationError(
            "test-generated documentation must be changelog, runbook, or test_runbook"
        )
    return DocumentationCellSource(
        content=content,
        source_path=source_path,
        doc_type=clean_doc_type,
        symbol=test_name,
        phase=phase,
        visibility=visibility,
        lifecycle=lifecycle,
        metadata={"generated_from": "test", "test_name": test_name},
    )


def extract_documentation_cells(
    source_path: str,
    content: str,
    *,
    phase: int = 3,
    visibility: str = DEFAULT_VISIBILITY,
    lifecycle: str = DEFAULT_LIFECYCLE,
) -> list[DocumentationCellSource]:
    """Extract all supported documentation records from one source file."""
    suffix = PurePosixPath(source_path).suffix.lower()
    cells: list[DocumentationCellSource] = []
    if suffix == ".proto":
        cells.extend(
            extract_proto_documentation_cells(
                source_path, content, phase=phase, visibility=visibility, lifecycle=lifecycle
            )
        )
    if suffix in {".yml", ".yaml"}:
        cells.extend(
            extract_yaml_config_cells(
                source_path, content, phase=phase, visibility=visibility, lifecycle=lifecycle
            )
        )
    if suffix == ".py":
        cells.extend(
            extract_pydantic_config_cells(
                source_path, content, phase=phase, visibility=visibility, lifecycle=lifecycle
            )
        )
    cells.extend(
        extract_doc_comment_cells(
            source_path, content, phase=phase, visibility=visibility, lifecycle=lifecycle
        )
    )
    return cells


__all__ = [
    "ALLOWED_DOC_TYPES",
    "DOC_TENANT_ID",
    "DOCUMENTATION_CELL_KIND",
    "DocumentationCellSource",
    "build_test_generated_documentation_cell",
    "content_hash_of",
    "extract_doc_comment_cells",
    "extract_documentation_cells",
    "extract_proto_documentation_cells",
    "extract_pydantic_config_cells",
    "extract_yaml_config_cells",
    "ingest_documentation_cell",
    "ingest_documentation_sources",
]
