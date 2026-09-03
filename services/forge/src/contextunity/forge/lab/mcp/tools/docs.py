"""Bounded local MCP reads over canonical revisioned `_doc` source records."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import PurePosixPath
from typing import Annotated, Literal

from contextunity.core import BrainClient
from contextunity.core.sdk.payload import get_int, get_str
from contextunity.core.search_cells import SearchCellsMetadataFilter, SearchScope
from contextunity.core.tenant_policy import DOC_TENANT_ID
from contextunity.core.types import ContextUnitPayload, is_json_dict
from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field

from contextunity.forge.documentation.refresh import document_workspace_scope
from contextunity.forge.documentation.service import open_brain_for_docs_read
from contextunity.forge.lab.brain_client import bounded_mcp_brain_interaction
from contextunity.forge.workspace.identity import LocalWorkspace

_SOURCE_TYPE = "documentation"
_PROFILE_ID = "documentation-symbols"
_MAX_QUERY_CHARS = 4096
_MAX_PATH_CHARS = 1024
_MAX_RECORD_KEY_CHARS = 2048
_MAX_LABEL_CHARS = 1024
_MAX_PREVIEW_CHARS = 500
_MAX_CONTENT_CHARS = 32 * 1024
_MAX_RESPONSE_BYTES = 96 * 1024


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DocSearchItem(_StrictModel):
    source_path: str = Field(max_length=_MAX_PATH_CHARS)
    record_key: str = Field(max_length=_MAX_RECORD_KEY_CHARS)
    revision_id: str = Field(max_length=128)
    label: str = Field(max_length=_MAX_LABEL_CHARS)
    content_preview: str = Field(max_length=_MAX_PREVIEW_CHARS + 2)
    content_truncated: bool
    score: float = Field(ge=0.0)


class DocSearchResponse(_StrictModel):
    result_count: int = Field(ge=0, le=100)
    truncated: bool
    ranking_mode: Literal["semantic", "lexical"]
    degraded_reason: str | None = Field(default=None, max_length=128)
    items: list[DocSearchItem] = Field(default_factory=list, max_length=100)


class DocumentRecord(_StrictModel):
    ordinal: int = Field(ge=0)
    record_key: str = Field(max_length=_MAX_RECORD_KEY_CHARS)
    label: str = Field(max_length=_MAX_LABEL_CHARS)
    content: str = Field(max_length=_MAX_CONTENT_CHARS)
    content_truncated: bool = False


class DocumentResponse(_StrictModel):
    source_path: str = Field(max_length=_MAX_PATH_CHARS)
    revision_id: str = Field(max_length=128)
    record_count: int = Field(ge=0, le=64)
    offset: int = Field(ge=0)
    next_offset: int | None = Field(default=None, ge=0)
    truncated: bool
    records: list[DocumentRecord] = Field(default_factory=list, max_length=64)


def _response_within_byte_budget(value: BaseModel) -> bool:
    return len(value.model_dump_json().encode()) <= _MAX_RESPONSE_BYTES


def _bounded_response(value: BaseModel) -> None:
    if not _response_within_byte_budget(value):
        raise ValueError("documentation response exceeds its byte budget")


def _document_response(
    *,
    source_path: str,
    revision_id: str,
    offset: int,
    records: list[DocumentRecord],
    page_has_more: bool,
) -> DocumentResponse:
    return DocumentResponse(
        source_path=source_path,
        revision_id=revision_id,
        record_count=len(records),
        offset=offset,
        next_offset=offset + len(records) if page_has_more else None,
        truncated=page_has_more,
        records=records,
    )


def _workspace_path(source_path: str) -> str:
    path = PurePosixPath(source_path)
    if (
        not source_path
        or len(source_path) > _MAX_PATH_CHARS
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in source_path
    ):
        raise ValueError("documentation source path is invalid")
    return path.as_posix()


def _project_record(
    payload: ContextUnitPayload,
) -> tuple[str, str, str, str, str, int]:
    metadata = payload.get("metadata")
    if not is_json_dict(metadata):
        raise ValueError("documentation record metadata is invalid")
    if (
        get_str(payload, "cell_kind") != "documentation"
        or get_str(payload, "source_type") != _SOURCE_TYPE
        or get_str(metadata, "kind") != "documentation"
        or get_str(metadata, "source_family") != "documentation"
        or get_str(metadata, "normalization_profile_id") != _PROFILE_ID
    ):
        raise ValueError("documentation record identity is invalid")
    source_path = get_str(metadata, "source_path")
    record_key = get_str(metadata, "source_record_key")
    revision_id = get_str(metadata, "source_revision_id")
    label = get_str(metadata, "symbol")
    ordinal = get_int(metadata, "source_record_ordinal")
    if (
        not record_key
        or len(record_key) > _MAX_RECORD_KEY_CHARS
        or not revision_id
        or not label
        or len(label) > _MAX_LABEL_CHARS
        or not get_str(metadata, "doc_type")
        or ordinal < 0
        or get_str(metadata, "source_key") != source_path
    ):
        raise ValueError("documentation record reference is invalid")
    source_path = _workspace_path(source_path)
    content = get_str(payload, "content")
    if not content or len(content) > _MAX_CONTENT_CHARS:
        raise ValueError("documentation record content is invalid")
    return source_path, record_key, revision_id, label, content, ordinal


def _preview(content: str) -> tuple[str, bool]:
    if len(content) <= _MAX_PREVIEW_CHARS:
        return content, False
    preview = content[:_MAX_PREVIEW_CHARS].rsplit(" ", 1)[0].rstrip()
    return f"{preview}…", True


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    async with open_brain_for_docs_read() as brain:
        yield brain


async def search_docs(
    query: Annotated[
        str,
        Field(
            min_length=1,
            max_length=_MAX_QUERY_CHARS,
            description="Semantic query over current canonical documentation records.",
        ),
    ],
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum returned records.")] = 10,
) -> DocSearchResponse:
    """Search current canonical documentation records in this exact workspace."""
    workspace = _workspace()
    source_truncated = False
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        capability = await brain.get_embedding_capability(tenant_id=DOC_TENANT_ID)
        degraded_reason = (
            None
            if get_str(capability, "status") == "ready"
            else get_str(capability, "reason_code") or "embedding_unavailable"
        )
        if degraded_reason is None:
            result = await brain.search_cells(
                tenant_id=DOC_TENANT_ID,
                query_text=query,
                scope=SearchScope(
                    mode="exact", path=document_workspace_scope(workspace.workspace_id)
                ),
                cell_kinds=("documentation",),
                source_types=(_SOURCE_TYPE,),
                metadata_filter=SearchCellsMetadataFilter(),
                limit=limit,
            )
            cells = result.require_applied()
            degraded_reason = result.summary.degraded_reason
            source_rows: list[tuple[ContextUnitPayload, float]] = [
                (
                    {
                        "cell_kind": cell.cell_kind,
                        "source_type": cell.source_type,
                        "content": cell.content,
                        "metadata": cell.metadata,
                    },
                    cell.score,
                )
                for cell in cells
            ]
        else:
            rows = await brain.query_cells(
                tenant_id=DOC_TENANT_ID,
                query_text=query,
                cell_kind="documentation",
                source_type=_SOURCE_TYPE,
                scope_path=document_workspace_scope(workspace.workspace_id),
                offset=0,
                limit=limit + 1,
            )
            source_truncated = len(rows) > limit
            source_rows = [(payload, 0.0) for payload in rows[:limit]]
    projected_items: list[DocSearchItem] = []
    for payload, score in source_rows:
        source_path, record_key, revision_id, label, content, _ordinal = _project_record(payload)
        preview, content_truncated = _preview(content)
        projected_items.append(
            DocSearchItem(
                source_path=source_path,
                record_key=record_key,
                revision_id=revision_id,
                label=label,
                content_preview=preview,
                content_truncated=content_truncated,
                score=score,
            )
        )
    items: list[DocSearchItem] = []
    for item in projected_items:
        candidate = [*items, item]
        response = DocSearchResponse(
            result_count=len(candidate),
            truncated=source_truncated
            or len(source_rows) == limit
            or len(candidate) < len(projected_items),
            ranking_mode="semantic" if degraded_reason is None else "lexical",
            degraded_reason=degraded_reason,
            items=candidate,
        )
        if not _response_within_byte_budget(response):
            if not items:
                raise ValueError("documentation search record exceeds the response byte budget")
            break
        items = candidate
    response = DocSearchResponse(
        result_count=len(items),
        truncated=(
            source_truncated or len(source_rows) == limit or len(items) < len(projected_items)
        ),
        ranking_mode="semantic" if degraded_reason is None else "lexical",
        degraded_reason=degraded_reason,
        items=items,
    )
    _bounded_response(response)
    return response


async def get_doc(
    source_path: Annotated[
        str,
        Field(
            min_length=1,
            max_length=_MAX_PATH_CHARS,
            description="Exact workspace-relative canonical documentation source path.",
        ),
    ],
    offset: Annotated[
        int, Field(ge=0, le=100_000, description="Current-revision record offset.")
    ] = 0,
    limit: Annotated[int, Field(ge=1, le=64, description="Maximum returned source records.")] = 32,
) -> DocumentResponse:
    """Read one exact current source revision through canonical QueryCells pagination."""
    workspace = _workspace()
    normalized_path = _workspace_path(source_path)
    async with _open_brain() as brain, bounded_mcp_brain_interaction(brain):
        rows = await brain.query_cells(
            tenant_id=DOC_TENANT_ID,
            cell_kind="documentation",
            source_type=_SOURCE_TYPE,
            scope_path=document_workspace_scope(workspace.workspace_id),
            metadata_filter={"source_key": normalized_path},
            offset=offset,
            limit=limit + 1,
        )
    projected_records: list[DocumentRecord] = []
    revision_id: str | None = None
    for page_index, payload in enumerate(rows[:limit]):
        row_path, record_key, row_revision, label, content, ordinal = _project_record(payload)
        if row_path != normalized_path or (revision_id is not None and revision_id != row_revision):
            raise ValueError("documentation page mixes source revisions")
        if ordinal != offset + page_index:
            raise ValueError("documentation page is not in canonical record order")
        revision_id = row_revision
        projected_records.append(
            DocumentRecord(ordinal=ordinal, record_key=record_key, label=label, content=content)
        )
    if not projected_records:
        raise ValueError("documentation source was not found")
    records: list[DocumentRecord] = []
    backend_has_more = len(rows) > limit
    for record in projected_records:
        candidate = [*records, record]
        page_has_more = backend_has_more or len(candidate) < len(projected_records)
        response = _document_response(
            source_path=normalized_path,
            revision_id=revision_id or "",
            offset=offset,
            records=candidate,
            page_has_more=page_has_more,
        )
        if _response_within_byte_budget(response):
            records = candidate
            continue
        if records:
            break
        raise ValueError("documentation record exceeds the response byte budget")
    response = _document_response(
        source_path=normalized_path,
        revision_id=revision_id or "",
        offset=offset,
        records=records,
        page_has_more=backend_has_more or len(records) < len(projected_records),
    )
    _bounded_response(response)
    return response


def _workspace() -> LocalWorkspace:
    from contextunity.forge.workspace.service import current_workspace

    return current_workspace()


def register(mcp: FastMCP) -> None:
    """Register local-only bounded canonical documentation reads."""
    annotations = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    mcp.tool(
        name="search_docs",
        title="Search Current Documentation",
        description=(
            "Search canonical revisioned `_doc` records for this exact workspace and return "
            "bounded previews with source, record, revision, and citation identity."
        ),
        tags={"brain", "documentation", "query"},
        annotations={**annotations, "title": "Search Current Documentation"},
    )(search_docs)
    mcp.tool(
        name="get_doc",
        title="Read Current Documentation Source",
        description=(
            "Read one exact current canonical documentation source through bounded record "
            "pagination without reconstructing retired chunk metadata."
        ),
        tags={"brain", "documentation", "query"},
        annotations={**annotations, "title": "Read Current Documentation Source"},
    )(get_doc)


__all__ = ["get_doc", "register", "search_docs"]
