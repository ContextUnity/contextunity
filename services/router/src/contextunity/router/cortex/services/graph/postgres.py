"""PostgresGraphService - Postgres-backed knowledge graph access.
Uses PostgreSQL for graph storage instead of local pickle files.
"""

from __future__ import annotations

from pathlib import Path

from contextunity.core import get_contextunit_logger
from psycopg_pool import ConnectionPool

from .local import GraphService

logger = get_contextunit_logger(__name__)


class PostgresGraphService(GraphService):
    """PostgreSQL-backed knowledge graph service.

    Replaces local pickle-based graph storage with SQL-driven fact retrieval
    using recursive CTE traversal. Inherits taxonomy and ontology loading
    from the base GraphService.
    """

    def __init__(
        self,
        *,
        dsn: str,
        tenant_id: str,
        user_id: str | None = None,
        taxonomy_path: Path | None = None,
        ontology_path: Path | None = None,
        max_hops: int = 2,
        max_facts: int = 30,
    ) -> None:
        """Initialize the PostgreSQL graph service.

        Args:
            dsn: PostgreSQL connection string.
            tenant_id: Tenant identifier for row-level isolation.
            user_id: Optional user identifier for per-user graph scoping.
            taxonomy_path: Path to taxonomy.json for keyword-category lookup.
            ontology_path: Path to ontology.json for relation label filtering.
            max_hops: Maximum depth for recursive edge traversal (default 2).
            max_facts: Maximum number of fact strings to return (default 30).
        """
        super().__init__(graph_path=None, taxonomy_path=taxonomy_path, ontology_path=ontology_path)
        self._pool = ConnectionPool(dsn, min_size=1, max_size=5)
        self._tenant_id = tenant_id
        self._user_id = user_id
        self._max_hops = max(1, int(max_hops))
        self._max_facts = max(1, int(max_facts))

    def get_facts(self, concepts: list[str]) -> list[str]:
        """Retrieve relationship facts from the PostgreSQL knowledge graph.

        Resolves concept strings to node IDs via alias or direct lookup,
        then traverses edges up to ``max_hops`` deep using a recursive CTE.

        Args:
            concepts: List of concept strings to look up.

        Returns:
            A list of human-readable fact strings (e.g., "Fact: Fear causes Poverty").
        """
        if not concepts:
            return []
        if not self._tenant_id:
            return []

        concept_keys = [c.strip().lower() for c in concepts if isinstance(c, str) and c.strip()]
        if not concept_keys:
            return []

        allowed = sorted(self._fact_labels) if self._fact_labels else None
        with self._pool.connection() as conn:
            entrypoints = self._resolve_entrypoints(conn, concept_keys)
            if not entrypoints:
                return []
            rows = self._fetch_facts(conn, entrypoints=entrypoints, allowed_relations=allowed)
            facts: list[str] = []
            seen: set[tuple[str, str, str]] = set()
            for row in rows:
                src = str(row.get("source_content") or "").strip()
                tgt = str(row.get("target_content") or "").strip()
                rel = str(row.get("relation") or "").strip()
                if not src or not tgt or not rel:
                    continue
                key = (src.lower(), rel.lower(), tgt.lower())
                if key in seen:
                    continue
                seen.add(key)
                facts.append(f"Fact: {src} {rel} {tgt}")
                if len(facts) >= self._max_facts:
                    break
            return facts

    def _resolve_entrypoints(self, conn, concept_keys: list[str]) -> list[str]:
        """Resolve lowercased concept keys to database node IDs.

        First checks the ``knowledge_aliases`` table, then falls back to
        direct content matching in ``knowledge_nodes``.

        Args:
            conn: Active psycopg connection from the pool.
            concept_keys: Lowercased and stripped concept strings.

        Returns:
            A list of node ID strings, possibly empty.
        """
        rows = conn.execute(
            """
            SELECT node_id
            FROM knowledge_aliases
            WHERE tenant_id = %s
              AND alias = ANY(%s::text[])
            """,
            [self._tenant_id, concept_keys],
        )
        entrypoints = [r[0] for r in rows.fetchall()]
        if entrypoints:
            return entrypoints

        rows = conn.execute(
            """
            SELECT id
            FROM knowledge_nodes
            WHERE tenant_id = %s
              AND node_kind = 'concept'
              AND lower(content) = ANY(%s::text[])
            """,
            [self._tenant_id, concept_keys],
        )
        return [r[0] for r in rows.fetchall()]

    def _fetch_facts(self, conn, *, entrypoints: list[str], allowed_relations: list[str] | None):
        """Execute a recursive CTE traversal to fetch edge facts.

        Walks edges from entrypoint nodes up to ``max_hops`` levels deep,
        optionally filtering by allowed relation labels from the ontology.

        Args:
            conn: Active psycopg connection from the pool.
            entrypoints: Starting node IDs for the traversal.
            allowed_relations: Optional relation label allowlist. None means all relations.

        Returns:
            A database cursor with rows containing source_content, target_content,
            and relation columns.
        """
        return conn.execute(
            """
            WITH RECURSIVE walk AS (
                SELECT source_id, target_id, relation, 1 AS depth
                FROM knowledge_edges
                WHERE tenant_id = %s
                  AND source_id = ANY(%s::text[])
                  AND (%s::text[] IS NULL OR relation = ANY(%s::text[]))
                UNION ALL
                SELECT e.source_id, e.target_id, e.relation, w.depth + 1
                FROM walk w
                JOIN knowledge_edges e ON e.source_id = w.target_id
                WHERE w.depth < %s
                  AND e.tenant_id = %s
                  AND (%s::text[] IS NULL OR e.relation = ANY(%s::text[]))
            )
            SELECT w.source_id, w.target_id, w.relation,
                   ns.content AS source_content, nt.content AS target_content
            FROM walk w
            JOIN knowledge_nodes ns ON ns.id = w.source_id
            JOIN knowledge_nodes nt ON nt.id = w.target_id
            LIMIT %s
            """,
            [
                self._tenant_id,
                entrypoints,
                allowed_relations,
                allowed_relations,
                self._max_hops,
                self._tenant_id,
                allowed_relations,
                allowed_relations,
                self._max_facts,
            ],
        )


__all__ = ["PostgresGraphService"]
