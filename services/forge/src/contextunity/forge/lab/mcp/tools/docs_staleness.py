"""Documentation index staleness checks."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import NotRequired, TypedDict

from contextunity.core import BrainClient
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.narrowing import as_str
from contextunity.core.types import is_json_dict

from contextunity.forge.documentation.refresh import SOURCE_TYPE

logger = get_contextunit_logger(__name__)
MAX_INDEXED_DOCUMENTS = 10_000
MAX_INDEXED_RESPONSE_BYTES = 64 * 1_024 * 1_024


class StaleDocResult(TypedDict):
    source_path: str
    reason: str
    stored_hash: str
    current_hash: NotRequired[str]


async def _all_indexed(brain: BrainClient, *, tenant: str) -> dict[str, str]:
    try:
        cells = await brain.query_all_cells(
            tenant_id=tenant,
            source_type=SOURCE_TYPE,
            cell_kind="documentation",
            max_items=MAX_INDEXED_DOCUMENTS + 1,
            max_response_bytes=MAX_INDEXED_RESPONSE_BYTES,
        )
        if len(cells) > MAX_INDEXED_DOCUMENTS:
            raise RuntimeError("Indexed documentation exceeds bounded staleness limit")
        indexed: dict[str, str] = {}
        for cell in cells:
            if (
                as_str(cell.get("cell_kind")) != "documentation"
                or as_str(cell.get("source_type")) != SOURCE_TYPE
            ):
                raise RuntimeError("Indexed documentation has an invalid persisted identity")
            metadata = cell.get("metadata")
            if not is_json_dict(metadata):
                continue
            source_path = as_str(metadata.get("source_path"))
            file_hash = as_str(metadata.get("file_hash"))
            if source_path and file_hash:
                indexed[source_path] = file_hash
        return indexed
    except Exception as error:
        logger.error("Failed to get indexed documentation")
        raise RuntimeError("Brain documentation query failed") from error


async def check_index_staleness(
    brain: BrainClient,
    *,
    tenant: str,
    monorepo_path: Path,
    workspace_path: Path,
) -> list[StaleDocResult]:
    """Compare indexed file hashes with sources bounded by the workspace root."""
    monorepo_root = monorepo_path.resolve()
    workspace_root = workspace_path.resolve()
    stale: list[StaleDocResult] = []
    for rel_path, stored_hash in (await _all_indexed(brain, tenant=tenant)).items():
        source = Path(rel_path)
        if source.is_absolute() or ".." in source.parts:
            stale.append(
                {
                    "source_path": rel_path,
                    "reason": "invalid_source_path",
                    "stored_hash": stored_hash[:12],
                }
            )
            continue
        candidates = ((monorepo_root / rel_path).resolve(), (workspace_root / rel_path).resolve())
        full_path = next((path for path in candidates if path.is_file()), candidates[0])
        if not full_path.is_relative_to(workspace_root):
            stale.append(
                {
                    "source_path": rel_path,
                    "reason": "invalid_source_path",
                    "stored_hash": stored_hash[:12],
                }
            )
        elif not full_path.is_file():
            stale.append(
                {"source_path": rel_path, "reason": "deleted", "stored_hash": stored_hash[:12]}
            )
        else:
            current_hash = hashlib.sha256(full_path.read_bytes()).hexdigest()
            if current_hash != stored_hash:
                stale.append(
                    {
                        "source_path": rel_path,
                        "reason": "modified",
                        "stored_hash": stored_hash[:12],
                        "current_hash": current_hash[:12],
                    }
                )
    return stale


__all__ = ["StaleDocResult", "check_index_staleness"]
