"""Knowledge nodes layer."""

from typing import Any

from contextunity.core import get_contextunit_logger

from .helpers import (
    _format_row,
    get_db_cursor,
    is_sqlite,
    limit_clause,
    param_placeholder,
    table_name,
)
from .schemas import KnowledgeNode, KnowledgeStats

logger = get_contextunit_logger(__name__)


def get_knowledge_stats(tenant_id: str | None = None) -> KnowledgeStats:
    """Get knowledge node statistics from brain.knowledge_nodes."""
    try:
        with get_db_cursor() as cur:
            p = param_placeholder()
            tbl = table_name("knowledge_nodes")
            where = f"WHERE tenant_id = {p}" if tenant_id else ""
            params = [tenant_id] if tenant_id else []

            query = [f"SELECT COUNT(*) FROM {tbl}", where]
            cur.execute("\n".join(query), params)
            total = cur.fetchone()[0]

            query_kind = [
                "SELECT COALESCE(node_kind, 'unknown'), COUNT(*)",
                f"FROM {tbl}",
                where,
                "GROUP BY node_kind",
                "ORDER BY COUNT(*) DESC",
            ]
            cur.execute("\n".join(query_kind), params)
            by_kind = {row[0]: row[1] for row in cur.fetchall()}

            query_source = [
                "SELECT COALESCE(source_type, 'unknown'), COUNT(*)",
                f"FROM {tbl}",
                where,
                "GROUP BY source_type",
                "ORDER BY COUNT(*) DESC",
            ]
            cur.execute("\n".join(query_source), params)
            by_source = {row[0]: row[1] for row in cur.fetchall()}

            return {"total": total, "by_kind": by_kind, "by_source": by_source}
    except Exception as e:
        logger.warning("Failed to read brain.knowledge_nodes: %s", e)
        return {"total": 0, "by_kind": {}, "by_source": {}}


def get_knowledge_nodes(
    limit: int = 50,
    node_kind: str | None = None,
    tenant_id: str | None = None,
) -> list[KnowledgeNode]:
    """Read knowledge nodes from brain.knowledge_nodes for display."""
    try:
        with get_db_cursor() as cur:
            p = param_placeholder()
            tbl = table_name("knowledge_nodes")
            conditions = []
            params: list[Any] = []
            if node_kind:
                conditions.append(f"node_kind = {p}")
                params.append(node_kind)
            if tenant_id:
                conditions.append(f"tenant_id = {p}")
                params.append(tenant_id)

            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            lim = limit_clause(limit, params)

            # LEFT() is PG-only; use SUBSTR for SQLite
            preview_expr = "SUBSTR(content, 1, 200)" if is_sqlite() else "LEFT(content, 200)"

            query = [
                "SELECT id, node_kind, source_type, title,",
                f"       {preview_expr} AS content_preview,",
                "       content AS full_content,",
                "       tenant_id, created_at",
                f"FROM {tbl}",
                where,
                "ORDER BY created_at DESC",
                lim,
            ]
            cur.execute("\n".join(query), params)
            columns = [col[0] for col in cur.description]
            results = []
            for row in cur.fetchall():
                d = dict(zip(columns, row))
                if d.get("created_at"):
                    ca = d["created_at"]
                    d["created_at"] = ca.isoformat() if hasattr(ca, "isoformat") else str(ca)
                results.append(d)
            return results
    except Exception as e:
        logger.warning("Failed to read brain.knowledge_nodes: %s", e)
        return []


def get_knowledge_node_by_id(node_id: str) -> KnowledgeNode | None:
    """Read a single knowledge node by ID with full content."""
    try:
        with get_db_cursor() as cur:
            p = param_placeholder()
            tbl = table_name("knowledge_nodes")
            cur.execute(
                f"""
                SELECT id, node_kind, source_type, title,
                       content, tenant_id, struct_data, created_at
                FROM {tbl}
                WHERE id = {p}
                """,
                [node_id],
            )
            columns = [col[0] for col in cur.description]
            row = cur.fetchone()
            if not row:
                return None
            return _format_row(row, columns)
    except Exception as e:
        logger.warning("Failed to read knowledge node %s: %s", node_id, e)
        return None
