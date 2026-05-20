"""Portable Archive v1 — Writer.
Exports store data into a validated JSONL archive.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from contextunity.core import get_contextunit_logger
from pydantic import BaseModel

from .models import (
    BlackboardRecord,
    EmbeddingRecord,
    EpisodeRecord,
    FactRecord,
    KnowledgeEdgeRecord,
    KnowledgeNodeRecord,
    PortableManifest,
    TaxonomyRecord,
    TraceRecord,
)

logger = get_contextunit_logger(__name__)


class BrainPortableArchiveWriter:
    """Writes a portable archive from a storage backend."""

    def __init__(self, output_dir: Path, vector_dim: int = 1536):
        """Initialize a new instance of BrainPortableArchiveWriter.

        Args:
            output_dir (Path): The output dir parameter.
            vector_dim (int): The vector dim parameter.
        """
        self.output_dir = output_dir
        self.vector_dim = vector_dim
        self._counts: dict[str, int] = {}
        self._tenants: set[str] = set()
        self._emb_count: int = 0

    async def export(
        self,
        store: Any,
        tenant_ids: list[str],
    ) -> PortableManifest:
        """Export selected tenants from store to archive directory.

        Args:
            store (Any): The store parameter.
            tenant_ids (list[str]): The tenant ids parameter.

        Returns:
            PortableManifest: An instance of PortableManifest.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)
        records_path = self.output_dir / "records.jsonl"
        embeddings_path = self.output_dir / "embeddings.jsonl"

        with (
            open(records_path, "w") as rf,
            open(embeddings_path, "w") as ef,
        ):
            for tenant_id in tenant_ids:
                self._tenants.add(tenant_id)
                await self._export_blackboard(store, tenant_id, rf)
                await self._export_taxonomy(store, tenant_id, rf)
                await self._export_traces(store, tenant_id, rf)
                await self._export_episodes(store, tenant_id, rf, ef)
                await self._export_facts(store, tenant_id, rf)
                await self._export_graph(store, tenant_id, rf, ef)

        manifest = PortableManifest(
            vector_dim=self.vector_dim,
            record_counts=self._counts,
            tenants=sorted(self._tenants),
        )
        (self.output_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2))
        logger.info(
            "Archive exported: %s (%s records, %d embeddings, %d tenants)",
            self.output_dir,
            sum(self._counts.values()),
            self._emb_count,
            len(self._tenants),
        )
        return manifest

    def _write(self, f, record: BaseModel) -> None:
        """write.

        Args:
            f (Any): The f parameter.
            record (BaseModel): The record parameter.
        """
        type_name = getattr(record, "type", "unknown")
        self._counts[type_name] = self._counts.get(type_name, 0) + 1
        f.write(record.model_dump_json() + "\n")

    def _write_embedding(self, ef, ref: str, raw: bytes) -> None:
        """write embedding.

        Args:
            ef (Any): The ef parameter.
            ref (str): The ref parameter.
            raw (bytes): The raw parameter.
        """
        dim = len(raw) // 4
        vec = list(struct.unpack(f"<{dim}f", raw))
        ef.write(EmbeddingRecord(ref=ref, vector=vec).model_dump_json() + "\n")
        self._emb_count += 1

    async def _export_blackboard(self, store, tenant_id, f):
        """export blackboard.

        Args:
            store (Any): The store parameter.
            tenant_id (Any): The tenant id parameter.
            f (Any): The f parameter.
        """
        if not hasattr(store, "_get_connection"):
            return
        from ..sqlite.codecs import json_loads

        with store._get_connection() as db:
            cursor = db.execute(
                "SELECT * FROM blackboard_records WHERE tenant_id = ?",
                (tenant_id,),
            )
            for row in cursor.fetchall():
                d = dict(row)
                self._write(
                    f,
                    BlackboardRecord(
                        tenant_id=tenant_id,
                        id=d["id"],
                        scope_path=d["scope_path"],
                        content=json_loads(d["content"]),
                        metadata=json_loads(d.get("metadata")),
                        created_by=d.get("created_by"),
                        created_at=d["created_at"],
                        ttl_until=d.get("ttl_until"),
                    ),
                )

    async def _export_taxonomy(self, store, tenant_id, f):
        """export taxonomy.

        Args:
            store (Any): The store parameter.
            tenant_id (Any): The tenant id parameter.
            f (Any): The f parameter.
        """
        items = await store.get_all_taxonomy(tenant_id=tenant_id)
        for item in items:
            self._write(
                f,
                TaxonomyRecord(
                    tenant_id=tenant_id,
                    domain=item["domain"],
                    name=item["name"],
                    path=item["path"],
                    keywords=item.get("keywords", []),
                    metadata=item.get("metadata", {}),
                ),
            )

    async def _export_traces(self, store, tenant_id, f):
        """export traces.

        Args:
            store (Any): The store parameter.
            tenant_id (Any): The tenant id parameter.
            f (Any): The f parameter.
        """
        traces = await store.get_traces(tenant_id=tenant_id, limit=10000)
        for t in traces:
            self._write(
                f,
                TraceRecord(
                    tenant_id=tenant_id,
                    trace_id=t["id"],
                    agent_id=t["agent_id"],
                    session_id=t.get("session_id"),
                    user_id=t.get("user_id"),
                    graph_name=t.get("graph_name"),
                    tool_calls=t.get("tool_calls", []),
                    token_usage=t.get("token_usage", {}),
                    timing_ms=t.get("timing_ms"),
                    metadata=t.get("metadata", {}),
                    provenance=t.get("provenance"),
                    created_at=t.get("created_at", ""),
                ),
            )

    async def _export_episodes(self, store, tenant_id, f, ef):
        """export episodes.

        Args:
            store (Any): The store parameter.
            tenant_id (Any): The tenant id parameter.
            f (Any): The f parameter.
            ef (Any): The ef parameter.
        """
        if not hasattr(store, "_get_connection"):
            return
        from ..sqlite.codecs import json_loads

        with store._get_connection() as db:
            cursor = db.execute(
                """
                SELECT id, user_id, session_id, content, metadata, created_at
                FROM episodic_events WHERE tenant_id = ?
                ORDER BY created_at
                """,
                (tenant_id,),
            )
            for row in cursor.fetchall():
                d = dict(row)
                emb_ref = f"emb:episode:{d['id']}"
                has_emb = False
                if store.has_sqlite_vec():
                    cur = db.execute(
                        "SELECT embedding FROM vec_episodic_events WHERE event_id = ?",
                        (d["id"],),
                    )
                    emb_row = cur.fetchone()
                    if emb_row and emb_row["embedding"]:
                        self._write_embedding(ef, emb_ref, emb_row["embedding"])
                        has_emb = True
                self._write(
                    f,
                    EpisodeRecord(
                        tenant_id=tenant_id,
                        user_id=d["user_id"],
                        episode_id=d["id"],
                        content=d["content"],
                        session_id=d.get("session_id"),
                        metadata=json_loads(d.get("metadata")),
                        created_at=d.get("created_at", ""),
                        embedding_ref=emb_ref if has_emb else None,
                    ),
                )

    async def _export_facts(self, store, tenant_id, f):
        """export facts.

        Args:
            store (Any): The store parameter.
            tenant_id (Any): The tenant id parameter.
            f (Any): The f parameter.
        """
        if not hasattr(store, "_get_connection"):
            return
        with store._get_connection() as db:
            cursor = db.execute(
                "SELECT DISTINCT user_id FROM user_facts WHERE tenant_id = ?",
                (tenant_id,),
            )
            user_ids = [row["user_id"] for row in cursor.fetchall()]

        for uid in user_ids:
            facts = await store.get_user_facts(user_id=uid, tenant_id=tenant_id)
            for fact in facts:
                self._write(
                    f,
                    FactRecord(
                        tenant_id=tenant_id,
                        user_id=uid,
                        fact_key=fact["fact_key"],
                        fact_value=fact["fact_value"],
                        confidence=fact.get("confidence", 1.0),
                        source_id=fact.get("source_id"),
                    ),
                )

    async def _export_graph(self, store, tenant_id, rf, ef):
        """export graph.

        Args:
            store (Any): The store parameter.
            tenant_id (Any): The tenant id parameter.
            rf (Any): The rf parameter.
            ef (Any): The ef parameter.
        """
        if not hasattr(store, "_get_connection"):
            return
        from ..sqlite.codecs import json_loads

        with store._get_connection() as db:
            cursor = db.execute(
                "SELECT * FROM knowledge_nodes WHERE tenant_id = ?",
                (tenant_id,),
            )
            for row in cursor.fetchall():
                d = dict(row)
                emb_ref = f"emb:node:{d['id']}"
                has_emb = False
                if store.has_sqlite_vec():
                    cur = db.execute(
                        "SELECT embedding FROM vec_knowledge_nodes WHERE node_id = ?",
                        (d["id"],),
                    )
                    emb_row = cur.fetchone()
                    if emb_row and emb_row["embedding"]:
                        self._write_embedding(ef, emb_ref, emb_row["embedding"])
                        has_emb = True
                self._write(
                    rf,
                    KnowledgeNodeRecord(
                        tenant_id=tenant_id,
                        id=d["id"],
                        content=d["content"],
                        node_kind=d.get("node_kind", "concept"),
                        source_type=d.get("source_type"),
                        source_id=d.get("source_id"),
                        title=d.get("title"),
                        keywords_text=d.get("keywords_text"),
                        taxonomy_path=d.get("taxonomy_path"),
                        metadata=json_loads(d.get("struct_data")),
                        user_id=d.get("user_id"),
                        embedding_ref=emb_ref if has_emb else None,
                    ),
                )

            cursor = db.execute(
                "SELECT * FROM knowledge_edges WHERE tenant_id = ?",
                (tenant_id,),
            )
            for row in cursor.fetchall():
                d = dict(row)
                self._write(
                    rf,
                    KnowledgeEdgeRecord(
                        tenant_id=tenant_id,
                        source_id=d["source_id"],
                        target_id=d["target_id"],
                        relation=d["relation"],
                        weight=d.get("weight", 1.0),
                        metadata=json_loads(d.get("metadata")),
                    ),
                )


__all__ = ["BrainPortableArchiveWriter"]
