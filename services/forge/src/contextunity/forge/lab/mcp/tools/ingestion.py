"""Ingestion & maintenance tools — smart indexing of documentation.

Scans AGENTS.md files, chunks by markdown sections, and upserts
to Brain's ``_doc`` tenant for semantic search.

Token wiring: ingestion bearer from ``resolve_operator_bearer_string()``
(``CU_FORGE_MCP_BEARER``). No local ``mint_service_token`` calls.

Monorepo layout (corrected — audit S5):
    contextunity.brain   → services/brain
    contextunity.core    → packages/core
    contextunity.commerce → extensions/commerce
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict

from contextunity.core import BrainClient
from contextunity.core.documentation import (
    DEFAULT_LIFECYCLE,
    DEFAULT_VISIBILITY,
    DOCUMENTATION_CELL_KIND,
    content_hash_of,
)
from contextunity.core.logging import get_contextunit_logger
from contextunity.core.narrowing import as_str
from contextunity.core.tenant_policy import resolve_documentation_tenant
from contextunity.core.types import JsonDict, is_json_dict
from fastmcp import FastMCP

from contextunity.forge.config import get_config
from contextunity.forge.lab.brain_client import brain_client_from_operator_bearer

logger = get_contextunit_logger(__name__)

SOURCE_TYPE = "documentation"


class DiscoveredDoc(TypedDict):
    service: str
    rel_path: str
    path: str


class RefreshStats(TypedDict):
    scanned: int
    updated: int
    unchanged: int
    errors: int
    total_chunks: int
    details: list[JsonDict]


# Corrected monorepo service map (audit S5)
SERVICES: dict[str, tuple[str, str]] = {
    "contextunity.core": ("packages/core", "AGENTS.md"),
    "contextunity.brain": ("services/brain", "AGENTS.md"),
    "contextunity.commerce": ("extensions/commerce", "AGENTS.md"),
    "contextunity.router": ("services/router", "AGENTS.md"),
    "contextunity.forge": ("services/forge", "AGENTS.md"),
    "contextunity.worker": ("services/worker", "AGENTS.md"),
    "contextunity.shield": ("services/shield", "AGENTS.md"),
}


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# Namespace UUID for deterministic chunk IDs (UUID5)
_FORGE_LAB_NS = uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")


def _deterministic_chunk_id(source_path: str, chunk_index: int) -> str:
    """Generate deterministic UUID for a doc chunk.

    Same source_path + chunk_index always produces same UUID.
    This enables true upsert via ON CONFLICT (id) in Postgres.
    """
    key = f"{source_path}:{chunk_index}"
    return str(uuid.uuid5(_FORGE_LAB_NS, key))


def _discover_docs(
    service_filter: str | None = None,
) -> list[DiscoveredDoc]:
    """Find all AGENTS.md files on disk.

    Returns list of dicts with keys: service, path, rel_path.
    """
    config = get_config()
    targets = [service_filter] if service_filter else list(SERVICES.keys())
    docs: list[DiscoveredDoc] = []

    for svc in targets:
        if svc not in SERVICES:
            logger.warning("Unknown service: %s", svc)
            continue
        svc_dir, pat = SERVICES[svc]
        fulldoc = config.monorepo_path / svc_dir / pat
        if fulldoc.is_file():
            rel = fulldoc.relative_to(config.monorepo_path)
            docs.append(
                {
                    "service": svc,
                    "path": str(fulldoc),
                    "rel_path": str(rel),
                }
            )
        else:
            logger.warning("Fulldoc not found: %s", fulldoc)

    return docs


def _chunk_markdown(text: str) -> list[dict[str, str]]:
    """Split markdown into chunks by ## and ### headings.

    Each chunk gets a 'section' (heading text) and 'content'.
    We keep paragraphs together and never exceed ~1500 chars.
    Tiny fragments (< 100 chars) are merged with the next chunk.
    """
    # Split on ## headings (keep the heading with its content)
    parts = re.split(r"(?=^## )", text, flags=re.MULTILINE)
    chunks: list[dict[str, str]] = []

    for part in parts:
        part = part.strip()
        if not part:
            continue

        # Extract section heading
        heading_match = re.match(r"^(#{2,3})\s+(.+)", part)
        section = heading_match.group(2).strip() if heading_match else "Introduction"

        # If part is small enough, keep as single chunk
        if len(part) <= 1500:
            chunks.append({"section": section, "content": part})
            continue

        # Split further by ### sub-headings
        sub_parts = re.split(r"(?=^### )", part, flags=re.MULTILINE)
        for sub in sub_parts:
            sub = sub.strip()
            if not sub:
                continue
            sub_heading_match = re.match(r"^###\s+(.+)", sub)
            sub_section = (
                f"{section} > {sub_heading_match.group(1).strip()}"
                if sub_heading_match
                else section
            )

            # If still too large, split by double newline
            if len(sub) <= 1500:
                chunks.append({"section": sub_section, "content": sub})
            else:
                paragraphs = sub.split("\n\n")
                buf = ""
                for para in paragraphs:
                    if len(buf) + len(para) > 1400 and buf:
                        chunks.append(
                            {
                                "section": sub_section,
                                "content": buf.strip(),
                            }
                        )
                        buf = ""
                    buf += para + "\n\n"
                if buf.strip():
                    chunks.append(
                        {
                            "section": sub_section,
                            "content": buf.strip(),
                        }
                    )

    # Post-process: merge tiny chunks (< 100 chars) into the next chunk
    merged: list[dict[str, str]] = []
    for chunk in chunks:
        if merged and len(merged[-1]["content"]) < 100:
            # Merge prev tiny chunk into this one
            prev = merged.pop()
            chunk = {
                "section": chunk["section"],
                "content": prev["content"] + "\n\n" + chunk["content"],
            }
        merged.append(chunk)

    return merged


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient]:
    """Open a Brain client bound to the bearer of this MCP tool call."""
    client = brain_client_from_operator_bearer(label="ingestion")
    try:
        yield client
    finally:
        await client.close()


def _tenant() -> str:
    """Return the configured doc tenant (ForgeConfig.brain_tenant, defaults to ``_doc``)."""
    configured = get_config().brain_tenant
    resolved = resolve_documentation_tenant(configured)
    if resolved != configured:
        logger.warning(
            "Unsupported documentation tenant %r; using safe fallback %r",
            configured,
            resolved,
        )
    return resolved


async def refresh_docs(
    service: str | None = None,
    force: bool = False,
) -> RefreshStats:
    """Smart scan and re-index changed documentation for this MCP request."""
    async with _open_brain() as brain:
        return await _refresh_docs(service=service, force=force, brain=brain)


async def _refresh_docs(
    *,
    service: str | None,
    force: bool,
    brain: BrainClient,
) -> RefreshStats:
    """Smart scan & re-index changed documentation.

    Scans AGENTS.md files, compares SHA-256 hashes with previously
    indexed versions, and only re-indexes changed files.

    Args:
        service: Only refresh docs for this service (optional).
        force: Re-index all docs regardless of hash (default: False).

    Returns:
        Dict with scanned, unchanged, updated, errors counts
        and details per doc.
    """
    docs = _discover_docs(service)
    stats: RefreshStats = {
        "scanned": 0,
        "updated": 0,
        "unchanged": 0,
        "errors": 0,
        "total_chunks": 0,
        "details": [],
    }

    for doc in docs:
        stats["scanned"] += 1
        path = Path(doc["path"])
        rel_path: str = doc["rel_path"]
        svc: str = doc["service"]
        try:
            content = path.read_text(encoding="utf-8")
            file_hash = _sha256(content)

            # Check if already indexed with same hash
            if not force:
                existing = await _get_indexed_hash(
                    brain,
                    rel_path,
                )
                if existing == file_hash:
                    stats["unchanged"] += 1
                    stats["details"].append(
                        {
                            "source_path": rel_path,
                            "status": "unchanged",
                        }
                    )
                    continue

            # Chunk the doc
            chunks = _chunk_markdown(content)
            chunk_count = len(chunks)

            # Upsert documentation BrainCells with deterministic IDs
            for i, chunk in enumerate(chunks):
                chunk_id = _deterministic_chunk_id(rel_path, i)
                chunk_hash = content_hash_of(chunk["content"])
                symbol = chunk["section"]
                metadata: JsonDict = {
                    "doc_type": "agents_md",
                    "source_path": rel_path,
                    "source_hash": chunk_hash,
                    "symbol": symbol,
                    "phase": 3,
                    "visibility": DEFAULT_VISIBILITY,
                    "lifecycle": DEFAULT_LIFECYCLE,
                    "lifecycle_state": DEFAULT_LIFECYCLE,
                    "service": svc,
                    "file_hash": file_hash,
                    "chunk_index": i,
                    "total_chunks": chunk_count,
                }
                _ = await brain.upsert_cell(
                    tenant_id=_tenant(),
                    cell_id=chunk_id,
                    cell_kind=DOCUMENTATION_CELL_KIND,
                    content=chunk["content"],
                    source_type=SOURCE_TYPE,
                    source_ref=f"{rel_path}#{symbol}",
                    content_hash=chunk_hash,
                    confidence=1.0,
                    visibility=DEFAULT_VISIBILITY,
                    metadata=metadata,
                )

            stats["updated"] += 1
            stats["total_chunks"] += chunk_count
            stats["details"].append(
                {
                    "source_path": rel_path,
                    "status": "updated",
                    "chunks": chunk_count,
                    "hash": file_hash[:12],
                }
            )
            logger.info(
                "Indexed %s: %d chunks (hash: %s)",
                rel_path,
                chunk_count,
                file_hash[:12],
            )
        except Exception as e:
            stats["errors"] += 1
            stats["details"].append(
                {
                    "source_path": rel_path,
                    "status": "error",
                    "error": str(e),
                }
            )
            logger.error("Failed to index %s: %s", rel_path, e)

    return stats


async def check_staleness() -> list[JsonDict]:
    """Compare indexed docs vs filesystem to detect stale entries.

    Checks every indexed doc: does the source file still
    exist? Has the hash changed?

    Returns:
        List of stale documents with source_path, reason.
    """
    async with _open_brain() as brain:
        return await _check_staleness_impl(brain)


async def cleanup_stale(dry_run: bool = True) -> JsonDict:
    """Report stale docs and reject destructive cleanup until Brain authorizes deletion.

    First runs check_staleness, then deletes matching vectors.

    Args:
        dry_run: Must remain true until the Brain delete contract exists.

    Returns:
        Dict with stale items and deleted/would_delete count.
    """
    async with _open_brain() as brain:
        stale_items = await _check_staleness_impl(brain)

    if dry_run:
        return {
            "dry_run": True,
            "would_delete": len(stale_items),
            "stale": list(stale_items),
        }

    from contextunity.core.exceptions import ConfigurationError

    raise ConfigurationError(
        "cleanup_stale requires a Brain delete contract; run with dry_run=true until that "
        "separately authorized destructive surface is implemented"
    )


def register(mcp: FastMCP) -> None:
    """Register ingestion tools on the MCP server."""
    mcp.tool(name="refresh_docs", tags={"docs", "ingestion"})(refresh_docs)
    mcp.tool(name="check_staleness", tags={"docs", "maintenance"})(check_staleness)
    mcp.tool(name="cleanup_stale", tags={"docs", "maintenance"})(cleanup_stale)


async def _check_staleness_impl(brain: BrainClient) -> list[JsonDict]:
    """Shared implementation for staleness detection.

    Called by both ``check_staleness`` (MCP tool) and ``cleanup_stale``.
    """
    config = get_config()
    monorepo_root = config.monorepo_path.resolve()
    stale: list[JsonDict] = []
    indexed = await _get_all_indexed(brain)

    for rel_path, stored_hash in indexed.items():
        full_path = (monorepo_root / rel_path).resolve()
        try:
            full_path.relative_to(monorepo_root)
        except ValueError:
            stale.append(
                {
                    "source_path": rel_path,
                    "reason": "invalid_source_path",
                    "stored_hash": stored_hash[:12],
                }
            )
            continue
        if not full_path.is_file():
            stale.append(
                {
                    "source_path": rel_path,
                    "reason": "deleted",
                    "stored_hash": stored_hash[:12],
                }
            )
            continue
        current_hash = _sha256(
            full_path.read_text(encoding="utf-8"),
        )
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


async def _get_indexed_hash(
    brain: BrainClient,
    source_path: str,
) -> str | None:
    """Get the file_hash of an already-indexed doc.

    Queries documentation BrainCells for ``source_path`` and returns
    the stored ``file_hash``, or None if not found.
    """
    try:
        cells = await brain.query_cells(
            tenant_id=_tenant(),
            source_type=SOURCE_TYPE,
            metadata_filter={"source_path": source_path},
            limit=1,
        )
        if not cells:
            return None
        meta = cells[0].get("metadata")
        if not is_json_dict(meta):
            return None
        stored = as_str(meta.get("file_hash"))
        return stored or None
    except Exception as e:
        logger.debug("Hash lookup failed for %s: %s", source_path, e)
    return None


async def _get_all_indexed(
    brain: BrainClient,
) -> dict[str, str]:
    """Get all indexed source_paths → file_hash mappings.

    Returns dict {source_path: file_hash}.
    """
    try:
        cells = await brain.query_all_cells(
            tenant_id=_tenant(),
            source_type=SOURCE_TYPE,
            max_items=10_000,
        )
        indexed: dict[str, str] = {}
        for cell in cells:
            meta = cell.get("metadata")
            if not is_json_dict(meta):
                continue
            sp = as_str(meta.get("source_path"))
            fh = as_str(meta.get("file_hash"))
            if sp and fh:
                indexed[sp] = fh
        return indexed
    except Exception as e:
        logger.error("Failed to get indexed docs: %s", e)
        return {}
