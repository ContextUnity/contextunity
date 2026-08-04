"""Brain-backed documentation replacement implementation."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

from contextunity.core import BrainClient
from contextunity.core.documentation import (
    DEFAULT_DOCUMENTATION_VISIBILITY,
    DEFAULT_LIFECYCLE,
    DEFAULT_VISIBILITY,
    DOCUMENTATION_CELL_KIND,
    content_hash_of,
)
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.narrowing import as_str
from contextunity.core.sdk.payload import get_int, get_json_dict, get_str
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from .sources import (
    DiscoveredDoc,
    chunk_markdown,
    deterministic_chunk_id,
    read_document_source_bytes,
    validate_document_content,
    validate_document_source_path,
)

logger = get_contextunit_logger(__name__)
SOURCE_TYPE = "documentation"
MAX_PRIOR_CHUNKS = 1_000
PRIOR_CHUNK_PAGE_SIZE = 100


class RefreshRejectedDetail(TypedDict):
    source_path: str
    status: Literal["rejected"]
    reason: str
    max_bytes: NotRequired[int]


class RefreshUnchangedDetail(TypedDict):
    source_path: str
    status: Literal["unchanged"]


class RefreshUpdatedDetail(TypedDict):
    source_path: str
    status: Literal["updated"]
    chunks: int
    hash: str


class RefreshErrorDetail(TypedDict):
    source_path: str
    status: Literal["error"]
    error: str


type RefreshDetail = (
    RefreshRejectedDetail | RefreshUnchangedDetail | RefreshUpdatedDetail | RefreshErrorDetail
)


class RefreshStats(TypedDict):
    scanned: int
    updated: int
    unchanged: int
    errors: int
    total_chunks: int
    enqueued: int
    details: list[RefreshDetail]


def new_refresh_stats() -> RefreshStats:
    return {
        "scanned": 0,
        "updated": 0,
        "unchanged": 0,
        "errors": 0,
        "total_chunks": 0,
        "enqueued": 0,
        "details": [],
    }


async def _get_indexed_cells(
    brain: BrainClient, *, tenant: str, source_path: str
) -> list[ContextUnitPayload]:
    cells: dict[str, ContextUnitPayload] = {}
    for offset in range(0, MAX_PRIOR_CHUNKS, PRIOR_CHUNK_PAGE_SIZE):
        page = await brain.query_cells(
            tenant_id=tenant,
            source_type=SOURCE_TYPE,
            cell_kind="documentation",
            metadata_filter={"source_path": source_path},
            limit=PRIOR_CHUNK_PAGE_SIZE,
            offset=offset,
        )
        before = len(cells)
        for cell in page:
            cell_id = get_str(cell, "id")
            if cell_id:
                cells[cell_id] = cell
        if len(page) < PRIOR_CHUNK_PAGE_SIZE or len(cells) == before:
            return list(cells.values())
    overflow = await brain.query_cells(
        tenant_id=tenant,
        source_type=SOURCE_TYPE,
        cell_kind="documentation",
        metadata_filter={"source_path": source_path},
        limit=1,
        offset=MAX_PRIOR_CHUNKS,
    )
    if overflow:
        raise RuntimeError("Prior documentation chunk set exceeds cleanup bound")
    return list(cells.values())


def _indexed_hash(cells: list[ContextUnitPayload]) -> str | None:
    for cell in cells:
        stored = get_str(get_json_dict(cell, "metadata"), "file_hash")
        if stored:
            return stored
    return None


def _surplus_targets(
    cells: list[ContextUnitPayload], *, source_path: str, first_surplus: int
) -> list[JsonDict]:
    indexed_targets: list[tuple[int, JsonDict]] = []
    for cell in cells:
        metadata = get_json_dict(cell, "metadata")
        index = get_int(metadata, "chunk_index", -1)
        cell_id = get_str(cell, "id")
        content_hash = get_str(cell, "content_hash")
        if (
            index >= first_surplus
            and get_str(metadata, "source_path") == source_path
            and cell_id == deterministic_chunk_id(source_path, index)
            and content_hash
        ):
            indexed_targets.append((index, {"cell_id": cell_id, "content_hash": content_hash}))
    return [target for _index, target in sorted(indexed_targets, key=lambda item: item[0])]


async def refresh_discovered_docs(
    *,
    docs: list[DiscoveredDoc],
    force: bool,
    brain: BrainClient,
    tenant: str,
    max_file_bytes: int,
    workspace_root: Path,
    stats: RefreshStats | None = None,
    expected_revision: str | None = None,
) -> RefreshStats:
    """Replace changed documentation and remove obsolete deterministic chunks."""
    stats = stats or new_refresh_stats()
    for doc in docs:
        stats["scanned"] += 1
        rel_path = doc["rel_path"]
        try:
            validate_document_source_path(rel_path)
            try:
                expected_path = workspace_root.joinpath(*Path(rel_path).parts)
                if Path(doc["path"]) != expected_path:
                    raise ValueError("invalid_source_path")
                raw_content = read_document_source_bytes(
                    workspace_root,
                    rel_path,
                    max_file_bytes=max_file_bytes,
                )
            except ValueError as error:
                reason = str(error)
                if reason not in {"file_too_large", "invalid_source_path"}:
                    raise
                stats["errors"] += 1
                detail: RefreshRejectedDetail = {
                    "source_path": rel_path,
                    "status": "rejected",
                    "reason": reason,
                }
                if reason == "file_too_large":
                    detail["max_bytes"] = max_file_bytes
                stats["details"].append(detail)
                continue
            file_hash = hashlib.sha256(raw_content).hexdigest()
            content = raw_content.decode("utf-8")
            validate_document_content(content)
            if expected_revision is not None and file_hash != expected_revision:
                stats["errors"] += 1
                stats["details"].append(
                    {
                        "source_path": rel_path,
                        "status": "rejected",
                        "reason": "source_revision_changed",
                    }
                )
                continue

            prior_cells = await _get_indexed_cells(brain, tenant=tenant, source_path=rel_path)
            if not force and _indexed_hash(prior_cells) == file_hash:
                stats["unchanged"] += 1
                stats["details"].append({"source_path": rel_path, "status": "unchanged"})
                continue

            chunks = chunk_markdown(content)
            if not chunks:
                stats["errors"] += 1
                stats["details"].append(
                    {"source_path": rel_path, "status": "rejected", "reason": "empty_document"}
                )
                continue

            for index, chunk in enumerate(chunks):
                chunk_hash = content_hash_of(chunk["content"])
                metadata: JsonDict = {
                    "doc_type": doc["doc_type"],
                    "source_path": rel_path,
                    "source_hash": chunk_hash,
                    "section": chunk["section"],
                    "phase": 3,
                    "documentation_visibility": DEFAULT_DOCUMENTATION_VISIBILITY,
                    "lifecycle": DEFAULT_LIFECYCLE,
                    "lifecycle_state": DEFAULT_LIFECYCLE,
                    "service": doc["service"],
                    "source_group": doc.get("source_group", doc["service"]),
                    "file_hash": file_hash,
                    "chunk_index": index,
                    "total_chunks": len(chunks),
                }
                result = await brain.upsert_cell(
                    tenant_id=tenant,
                    cell_id=deterministic_chunk_id(rel_path, index),
                    cell_kind=DOCUMENTATION_CELL_KIND,
                    content=chunk["content"],
                    source_type=SOURCE_TYPE,
                    source_ref=f"{rel_path}#{chunk['section']}",
                    content_hash=chunk_hash,
                    confidence=1.0,
                    visibility=DEFAULT_VISIBILITY,
                    metadata=metadata,
                )
                stored_id = as_str(result.get("id")) if is_json_dict(result) else ""
                stored_hash = as_str(result.get("content_hash")) if is_json_dict(result) else ""
                if not stored_id or not stored_hash:
                    raise RuntimeError("Brain UpsertCell omitted id or content_hash")
                enqueue = await brain.enqueue_cell_embedding(
                    tenant_id=tenant,
                    cell_id=stored_id,
                    content_hash=stored_hash,
                )
                status = as_str(enqueue.get("status")) if is_json_dict(enqueue) else ""
                if status not in {"pending", "processing", "ready"}:
                    raise RuntimeError("Brain rejected documentation embedding enqueue")
                stats["enqueued"] += 1

            surplus = _surplus_targets(
                prior_cells,
                source_path=rel_path,
                first_surplus=len(chunks),
            )
            if surplus:
                deleted = await brain.delete_documentation_cells(
                    tenant_id=tenant,
                    targets=surplus,
                )
                if get_str(deleted, "status") != "deleted" or get_int(
                    deleted, "deleted_count"
                ) != len(surplus):
                    raise RuntimeError("Brain rejected obsolete documentation cleanup")

            stats["updated"] += 1
            stats["total_chunks"] += len(chunks)
            stats["details"].append(
                {
                    "source_path": rel_path,
                    "status": "updated",
                    "chunks": len(chunks),
                    "hash": file_hash[:12],
                }
            )
            logger.info("Indexed %s: %d chunks (hash: %s)", rel_path, len(chunks), file_hash[:12])
        except Exception as error:
            stats["errors"] += 1
            stats["details"].append(
                {"source_path": rel_path, "status": "error", "error": type(error).__name__}
            )
            logger.exception("Failed to index documentation source %s", rel_path)
    return stats


__all__ = ["RefreshDetail", "RefreshStats", "new_refresh_stats", "refresh_discovered_docs"]
