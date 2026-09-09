"""Generic Brain document publication from admitted Forge source bytes."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Protocol

from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    CellSourceSubject,
    DocumentSourceRef,
    NormalizationProfile,
)

from . import normalization
from .sources import DiscoveredDoc, read_document_source_bytes, validate_document_source_path


class DocumentIngestClient(Protocol):
    async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult: ...


def document_workspace_scope(workspace_id: str) -> str:
    """Return the canonical Brain scope for one admitted Forge workspace."""
    return "workspace." + workspace_id.replace("-", "_")


async def ingest_discovered_document(
    *,
    doc: DiscoveredDoc,
    brain: DocumentIngestClient,
    tenant: str,
    workspace_id: str,
    workspace_root: Path,
    max_file_bytes: int,
    input_revision: str,
    operation_id: uuid.UUID,
    expected_revision_id: uuid.UUID | None,
    reactivate_deleted: bool,
) -> CellSourceResult:
    """Normalize one complete source and apply it through Brain's lifecycle API."""
    source_path = doc["rel_path"]
    validate_document_source_path(source_path)
    expected_path = workspace_root.joinpath(*Path(source_path).parts)
    if Path(doc["path"]) != expected_path:
        raise ValueError("invalid_source_path")
    raw = read_document_source_bytes(
        workspace_root,
        source_path,
        max_file_bytes=max_file_bytes,
    )
    if hashlib.sha256(raw).hexdigest() != input_revision:
        raise ValueError("source_revision_changed")
    document_key = f"forge:{workspace_id}:{source_path}"
    workspace_scope = document_workspace_scope(workspace_id)
    records = normalization.normalize_document_records(
        source_path=source_path,
        raw=raw,
        input_revision=input_revision,
        document_key=document_key,
    )
    return await brain.ingest_document(
        command=CellSourceCommand(
            operation_id=operation_id,
            subject=CellSourceSubject(tenant_id=tenant),
            expected_revision_id=expected_revision_id,
            reactivate_deleted=reactivate_deleted,
            source=DocumentSourceRef(source_path=source_path),
            scope_path=workspace_scope,
            visibility="tenant",
            redaction_status="not_redacted",
            normalization_profile=NormalizationProfile(
                profile_id=normalization.DOCUMENTATION_NORMALIZATION_PROFILE_ID,
                profile_version=normalization.DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
            ),
            records=records,
        )
    )


__all__ = ["document_workspace_scope", "ingest_discovered_document"]
