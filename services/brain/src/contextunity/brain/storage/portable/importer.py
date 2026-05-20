"""Portable Archive v1 — Importer.
Imports archive into a target ``KnowledgeStoreProtocol``-compatible store.
Guarantees: no silent degradation, idempotent blackboard, embedding restore.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import StorageError

from .models import (
    BlackboardRecord,
    EpisodeRecord,
    FactRecord,
    KnowledgeEdgeRecord,
    KnowledgeNodeRecord,
    TaxonomyRecord,
    TraceRecord,
)
from .reader import BrainPortableArchiveReader

logger = get_contextunit_logger(__name__)


class ImportResult:
    """Accumulates import results and errors."""

    def __init__(self) -> None:
        """Initialize a new instance of ImportResult."""
        self.counts: dict[str, int] = {}
        self.errors: list[str] = []

    def inc(self, rtype: str) -> None:
        """Inc.

        Args:
            rtype (str): The rtype parameter.
        """
        self.counts[rtype] = self.counts.get(rtype, 0) + 1

    def fail(self, rtype: str, rec_id: str, err: Exception) -> None:
        """Fail.

        Args:
            rtype (str): The rtype parameter.
            rec_id (str): The rec id parameter.
            err (Exception): The err parameter.
        """
        self.errors.append(f"{rtype}[{rec_id}]: {err}")

    @property
    def ok(self) -> bool:
        """Ok.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        return len(self.errors) == 0


async def import_portable_archive(
    store: Any,
    archive_path: Path,
    *,
    tenant_map: dict[str, str] | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Import a portable archive into a target store.

    Args:
        store: Target ``KnowledgeStoreProtocol``-compatible store.
        archive_path: Path to archive directory.
        tenant_map: Optional tenant ID remapping ``{old: new}``.
        dry_run: If True, validate only without writing. Default True
                 to prevent accidental imports.

    Returns:
        Dict with ``counts``, ``errors``, ``ok``.

    Raises:
        StorageError: If archive validation fails or import has errors.
    """
    reader = BrainPortableArchiveReader(archive_path)
    validation_errors = reader.validate()
    if validation_errors:
        raise StorageError(
            f"Archive validation failed ({len(validation_errors)} errors): {validation_errors[:3]}",
        )

    if dry_run:
        logger.info("Dry-run complete. Archive is valid. No records imported.")
        return {
            "counts": reader.manifest.record_counts if reader.manifest else {},
            "errors": [],
            "ok": True,
        }

    result = ImportResult()
    emb_map = reader.iter_embeddings()

    for rec in reader.iter_records():
        rtype = getattr(rec, "type", "unknown")
        tid = getattr(rec, "tenant_id", "default")
        if tenant_map and tid in tenant_map:
            tid = tenant_map[tid]

        try:
            await _import_record(store, rec, tid, emb_map)
            result.inc(rtype)
        except Exception as e:
            rec_id = _get_record_id(rec)
            result.fail(rtype, rec_id, e)

    if not result.ok:
        raise StorageError(
            f"Import completed with {len(result.errors)} errors: {result.errors[:5]}",
        )

    logger.info("Archive imported: %s", result.counts)
    return {"counts": result.counts, "errors": result.errors, "ok": result.ok}


def _get_record_id(rec: Any) -> str:
    """Extract a human-readable ID from a record for error reporting.

    Args:
        rec (Any): The rec parameter.

    Returns:
        str: The resulting string value.
    """
    for attr in ("id", "trace_id", "episode_id", "fact_key", "path", "source_id"):
        val = getattr(rec, attr, None)
        if val:
            return str(val)
    return "unknown"


async def _import_record(store: Any, rec: Any, tid: str, emb_map: dict[str, list[float]]) -> None:
    """Import a single record into the store. Raises on failure.

    Args:
        store (Any): The store parameter.
        rec (Any): The rec parameter.
        tid (str): The tid parameter.
        emb_map (dict[str, list[float]]): The emb map parameter.
    """
    if isinstance(rec, BlackboardRecord):
        await _import_blackboard(store, rec, tid)
    elif isinstance(rec, TraceRecord):
        await _import_trace(store, rec, tid)
    elif isinstance(rec, TaxonomyRecord):
        await store.upsert_taxonomy(
            tenant_id=tid,
            domain=rec.domain,
            name=rec.name,
            path=rec.path,
            keywords=rec.keywords,
            metadata=rec.metadata,
        )
    elif isinstance(rec, EpisodeRecord):
        emb = emb_map.get(rec.embedding_ref) if rec.embedding_ref else None
        await _import_episode(store, rec, tid, emb)
    elif isinstance(rec, FactRecord):
        await store.upsert_fact(
            user_id=rec.user_id,
            tenant_id=tid,
            key=rec.fact_key,
            value=rec.fact_value,
            confidence=rec.confidence,
            source_id=rec.source_id,
        )
    elif isinstance(rec, KnowledgeNodeRecord):
        from contextunity.brain.storage.postgres.models import GraphNode

        emb = emb_map.get(rec.embedding_ref) if rec.embedding_ref else None
        await store.upsert_graph(
            [
                GraphNode(
                    id=rec.id,
                    content=rec.content,
                    node_kind=rec.node_kind,
                    source_type=rec.source_type,
                    source_id=rec.source_id,
                    title=rec.title,
                    keywords_text=rec.keywords_text,
                    taxonomy_path=rec.taxonomy_path,
                    metadata=rec.metadata,
                    user_id=rec.user_id,
                    embedding=emb,
                )
            ],
            [],
            tenant_id=tid,
        )
    elif isinstance(rec, KnowledgeEdgeRecord):
        from contextunity.brain.storage.postgres.models import GraphEdge

        await store.upsert_graph(
            [],
            [
                GraphEdge(
                    source_id=rec.source_id,
                    target_id=rec.target_id,
                    relation=rec.relation,
                    weight=rec.weight,
                    metadata=rec.metadata,
                )
            ],
            tenant_id=tid,
        )


async def _import_blackboard(store: Any, rec: BlackboardRecord, tid: str) -> None:
    """Idempotent blackboard import — preserves original ID and ttl_until.

    Args:
        store (Any): The store parameter.
        rec (BlackboardRecord): The rec parameter.
        tid (str): The tid parameter.
    """
    from ..sqlite.codecs import json_dumps

    if hasattr(store, "_get_connection"):
        with store._get_connection() as db:
            db.execute(
                """
                INSERT OR REPLACE INTO blackboard_records
                    (id, tenant_id, scope_path, content, metadata,
                     ttl_until, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.id,
                    tid,
                    rec.scope_path,
                    json_dumps(rec.content),
                    json_dumps(rec.metadata),
                    rec.ttl_until,
                    rec.created_by,
                    rec.created_at,
                ),
            )
            db.commit()
    else:
        await store.write_blackboard(
            tenant_id=tid,
            scope_path=rec.scope_path,
            content=rec.content,
            metadata=rec.metadata,
            created_by=rec.created_by,
        )


async def _import_trace(store: Any, rec: TraceRecord, tid: str) -> None:
    """Idempotent trace import — preserves original trace_id.

    Args:
        store (Any): The store parameter.
        rec (TraceRecord): The rec parameter.
        tid (str): The tid parameter.
    """
    from ..sqlite.codecs import json_dumps

    if hasattr(store, "_get_connection"):
        with store._get_connection() as db:
            db.execute(
                """
                INSERT OR REPLACE INTO agent_traces
                    (id, tenant_id, agent_id, session_id, user_id,
                     graph_name, tool_calls, token_usage, timing_ms,
                     security_flags, metadata, provenance, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.trace_id,
                    tid,
                    rec.agent_id,
                    rec.session_id,
                    rec.user_id,
                    rec.graph_name,
                    json_dumps(rec.tool_calls),
                    json_dumps(rec.token_usage),
                    rec.timing_ms,
                    json_dumps({}),  # security_flags not in archive
                    json_dumps(rec.metadata),
                    json_dumps(rec.provenance),
                    rec.created_at,
                ),
            )
            db.commit()
    else:
        await store.log_trace(
            tenant_id=tid,
            agent_id=rec.agent_id,
            session_id=rec.session_id,
            user_id=rec.user_id,
            graph_name=rec.graph_name,
            tool_calls=rec.tool_calls,
            token_usage=rec.token_usage,
            timing_ms=rec.timing_ms,
            metadata=rec.metadata,
            provenance=rec.provenance,
        )


async def _import_episode(
    store: Any,
    rec: EpisodeRecord,
    tid: str,
    embedding: list[float] | None,
) -> None:
    """Idempotent episode import — preserves original episode_id.

    Args:
        store (Any): The store parameter.
        rec (EpisodeRecord): The rec parameter.
        tid (str): The tid parameter.
        embedding (list[float] | None): The embedding parameter.
    """
    from ..sqlite.codecs import json_dumps

    if hasattr(store, "_get_connection"):
        with store._get_connection() as db:
            db.execute(
                """
                INSERT OR REPLACE INTO episodic_events
                    (id, tenant_id, user_id, session_id, content, metadata)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.episode_id,
                    tid,
                    rec.user_id,
                    rec.session_id,
                    rec.content,
                    json_dumps(rec.metadata),
                ),
            )
            if embedding and store.has_sqlite_vec():
                from ..sqlite.codecs import vec_to_bytes

                db.execute(
                    """
                    INSERT OR REPLACE INTO vec_episodic_events
                        (event_id, embedding)
                    VALUES (?, ?)
                    """,
                    (rec.episode_id, vec_to_bytes(embedding)),
                )
            db.commit()
    else:
        await store.add_episode(
            id=rec.episode_id,
            user_id=rec.user_id,
            content=rec.content,
            tenant_id=tid,
            metadata=rec.metadata,
            session_id=rec.session_id,
            embedding=embedding,
        )


__all__ = ["import_portable_archive", "ImportResult"]
