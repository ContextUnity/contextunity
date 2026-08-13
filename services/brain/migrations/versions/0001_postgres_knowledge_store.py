"""Create knowledge store tables."""

from __future__ import annotations

from alembic import op

from contextunity.brain.core.config import get_env

# revision identifiers, used by Alembic.
revision = "0001_postgres_knowledge_store"
down_revision = None
branch_labels = None
depends_on = None


def _original_0001_schema(vector_dim: int) -> tuple[str, ...]:
    """Return the frozen legacy 0001 schema, never the composed runtime schema.

    Later migrations own canonical naming, lifecycle provenance, CellEdge
    revisions, debug data, and private graph-enrichment tables.  Keeping this
    literal historical snapshot prevents a new runtime bootstrap addition from
    silently changing the Alembic root of a fresh migration chain.
    """
    return (
        f"""
        CREATE TABLE knowledge_nodes (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            user_id TEXT NULL,
            node_kind TEXT NOT NULL,
            source_type TEXT NULL,
            source_id TEXT NULL,
            title TEXT NULL,
            content TEXT NOT NULL,
            struct_data JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            taxonomy_path LTREE NULL,
            embedding VECTOR({vector_dim}) NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX knowledge_nodes_taxonomy_path_gist ON knowledge_nodes USING GIST (taxonomy_path);",
        "CREATE INDEX knowledge_nodes_embedding_hnsw ON knowledge_nodes USING hnsw (embedding vector_cosine_ops);",
        "CREATE INDEX knowledge_nodes_source_type_idx ON knowledge_nodes (source_type);",
        "CREATE INDEX knowledge_nodes_source_id_idx ON knowledge_nodes (source_id);",
        "CREATE INDEX knowledge_nodes_node_kind_idx ON knowledge_nodes (node_kind);",
        "CREATE INDEX knowledge_nodes_tenant_idx ON knowledge_nodes (tenant_id);",
        """
        CREATE TABLE knowledge_edges (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
            target_id TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
            relation TEXT NOT NULL,
            weight DOUBLE PRECISION NOT NULL DEFAULT 1.0,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX knowledge_edges_source_idx ON knowledge_edges (source_id);",
        "CREATE INDEX knowledge_edges_target_idx ON knowledge_edges (target_id);",
        "CREATE INDEX knowledge_edges_relation_idx ON knowledge_edges (relation);",
        "CREATE INDEX knowledge_edges_tenant_idx ON knowledge_edges (tenant_id);",
        """
        CREATE TABLE knowledge_aliases (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id TEXT NOT NULL,
            node_id TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
            alias TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, alias)
        );
        """,
        "CREATE INDEX knowledge_aliases_node_id_idx ON knowledge_aliases (node_id);",
        "CREATE INDEX knowledge_aliases_tenant_idx ON knowledge_aliases (tenant_id);",
    )


def upgrade() -> None:
    vector_dim = int(get_env("PGVECTOR_DIM") or 768)
    for stmt in _original_0001_schema(vector_dim):
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS knowledge_aliases;")
    op.execute("DROP TABLE IF EXISTS knowledge_edges;")
    op.execute("DROP TABLE IF EXISTS knowledge_nodes;")
