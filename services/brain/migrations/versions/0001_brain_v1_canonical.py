"""Install the canonical Brain PostgreSQL schema and RLS catalog."""

from __future__ import annotations

from alembic import op

from contextunity.brain.core.config import get_env

revision = "0001_brain_v1_canonical"
down_revision = None
branch_labels = None
depends_on = None

# Frozen from the canonical catalog at PGVECTOR_DIM=768. Keep this migration
# independent from mutable runtime DDL builders and catalog validation code.
_FROZEN_VECTOR_DIMENSION = 768
_FROZEN_CATALOG_SQL: tuple[str, ...] = (
    "CREATE EXTENSION IF NOT EXISTS vector;",
    "CREATE EXTENSION IF NOT EXISTS ltree;",
    "CREATE EXTENSION IF NOT EXISTS pgcrypto;",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cells (\n"
    "            id              TEXT PRIMARY KEY,\n"
    "            tenant_id       TEXT NOT NULL,\n"
    "            user_id         TEXT NULL,\n"
    "            cell_kind       TEXT NOT NULL CHECK (cell_kind IN (\n"
    "                'chunk','concept','fact','preference','config','document',\n"
    "                'documentation','entity','summary'\n"
    "            )),\n"
    "\n"
    "            source_type     TEXT NULL CHECK (\n"
    "                source_type IS NULL OR (length(source_type) BETWEEN 1 AND 128)\n"
    "            ),\n"
    "            source_ref      TEXT NULL,\n"
    "            source_id          TEXT NULL,\n"
    "            source_revision_id UUID NULL,\n"
    "            source_record_key  TEXT NULL,\n"
    "            title              TEXT NULL,\n"
    "            content         TEXT NOT NULL,\n"
    "            struct_data     JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(struct_data) "
    "= 'object'),\n"
    "            keywords_text   TEXT NULL,\n"
    "\n"
    "            content_hash    TEXT NOT NULL,\n"
    "            scope_path      LTREE NULL,\n"
    "\n"
    "            search_vector   TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', content)) "
    "STORED,\n"
    "            keywords_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', "
    "COALESCE(keywords_text, ''))) STORED,\n"
    "            embedding       VECTOR(768) NULL,\n"
    "\n"
    "            confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.5,\n"
    "            visibility      TEXT NOT NULL DEFAULT 'tenant'\n"
    "                            CHECK (visibility IN ('private', 'tenant', 'public')),\n"
    "            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS cells_scope_path_gist\n"
    "          ON cells USING GIST (scope_path);\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS cells_tenant_scope_path_idx\n"
    "          ON cells (tenant_id, scope_path);\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS cells_embedding_hnsw\n"
    "          ON cells USING hnsw (embedding vector_cosine_ops);\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS cells_search_vector_gin\n"
    "          ON cells USING GIN (search_vector);\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS cells_keywords_vector_gin\n"
    "          ON cells USING GIN (keywords_vector);\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS cells_source_type_idx ON cells (source_type);",
    "CREATE INDEX IF NOT EXISTS cells_source_id_idx ON cells (source_id);",
    "CREATE INDEX IF NOT EXISTS cells_cell_kind_idx ON cells (cell_kind);",
    "CREATE INDEX IF NOT EXISTS cells_tenant_idx ON cells (tenant_id);",
    "CREATE UNIQUE INDEX IF NOT EXISTS cells_tenant_id_uq ON cells (tenant_id, id);",
    "\n"
    "        CREATE UNIQUE INDEX IF NOT EXISTS cells_source_manifest_provenance_uq\n"
    "          ON cells (\n"
    "              tenant_id, source_id, source_revision_id, source_record_key, id, content_hash\n"
    "          );\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS cells_struct_data_gin\n"
    "          ON cells USING GIN (struct_data);\n"
    "        ",
    "\n"
    "        CREATE UNIQUE INDEX IF NOT EXISTS cells_chunk_content_hash_uq\n"
    "          ON cells (cell_kind, content_hash)\n"
    "          WHERE cell_kind = 'chunk' AND content_hash IS NOT NULL;\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS cells_source_revision_idx ON cells (tenant_id, source_id, "
    "source_revision_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_sources (\n"
    "            source_id            TEXT PRIMARY KEY,\n"
    "            tenant_id            TEXT NOT NULL,\n"
    "            user_id              TEXT NULL,\n"
    "            identity_hash        TEXT NOT NULL,\n"
    "            source_family        TEXT NOT NULL CHECK (source_family IN "
    "('ingestion','documentation')),\n"
    "            ingestion_kind       TEXT NULL CHECK (ingestion_kind IS NULL OR ingestion_kind IN "
    "('knowledge','book','qa','video','web')),\n"
    "            source_key           TEXT NOT NULL,\n"
    "            scope_path           LTREE NULL,\n"
    "            visibility           TEXT NOT NULL CHECK (visibility IN ('tenant','user')),\n"
    "            redaction_status     TEXT NOT NULL CHECK (redaction_status IN "
    "('not_redacted','redacted')),\n"
    "            owner_source_type    TEXT NOT NULL,\n"
    "            state                TEXT NOT NULL CHECK (state IN ('active','deleted','purged')),\n"
    "            current_revision_id  UUID NULL,\n"
    "            revision_number      BIGINT NOT NULL CHECK (revision_number >= 0),\n"
    "            created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            deleted_at           TIMESTAMPTZ NULL,\n"
    "            purged_at            TIMESTAMPTZ NULL,\n"
    "            UNIQUE (tenant_id, identity_hash),\n"
    "            UNIQUE (tenant_id, source_id),\n"
    "            CHECK (\n"
    "                (source_family = 'documentation' AND ingestion_kind IS NULL)\n"
    "                OR (source_family = 'ingestion' AND ingestion_kind IS NOT NULL)\n"
    "            )\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS cell_sources_lookup_idx ON cell_sources (tenant_id, source_family, "
    "ingestion_kind, source_key);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_source_revisions (\n"
    "            revision_id                  UUID PRIMARY KEY,\n"
    "            source_id                    TEXT NOT NULL,\n"
    "            tenant_id                    TEXT NOT NULL,\n"
    "            revision_number              BIGINT NOT NULL CHECK (revision_number >= 1),\n"
    "            operation_id                 UUID NOT NULL,\n"
    "            command_hash                 TEXT NOT NULL,\n"
    "            operation_kind               TEXT NOT NULL CHECK (operation_kind IN "
    "('ingest','delete','purge','reactivate')),\n"
    "            normalization_profile_id      TEXT NOT NULL,\n"
    "            normalization_profile_version TEXT NOT NULL,\n"
    "            producer_source_type          TEXT NOT NULL,\n"
    "            redaction_status              TEXT NOT NULL CHECK (redaction_status IN "
    "('not_redacted','redacted')),\n"
    "            resolved_adapter_name         TEXT NULL,\n"
    "            resolved_adapter_version      TEXT NULL,\n"
    "            resolved_adapter_digest       TEXT NULL,\n"
    "            manifest_hash                 TEXT NOT NULL,\n"
    "            applied_outcome               TEXT NOT NULL CHECK (applied_outcome IN "
    "('created','replaced','reactivated','deleted','purged')),\n"
    "            result_state                  TEXT NOT NULL CHECK (result_state IN "
    "('active','deleted','purged')),\n"
    "            previous_revision_id          UUID NULL,\n"
    "            record_count                  INTEGER NOT NULL CHECK (record_count >= 0 AND "
    "record_count <= 10000),\n"
    "            embedding_jobs_queued         INTEGER NOT NULL DEFAULT 0 CHECK "
    "(embedding_jobs_queued >= 0),\n"
    "            accepted_at                   TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            UNIQUE (tenant_id, operation_id),\n"
    "            UNIQUE (source_id, revision_number),\n"
    "            UNIQUE (tenant_id, source_id, revision_id),\n"
    "            FOREIGN KEY (tenant_id, source_id)\n"
    "                REFERENCES cell_sources(tenant_id, source_id) ON DELETE RESTRICT\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS cell_source_revisions_source_idx ON cell_source_revisions (tenant_id, "
    "source_id, revision_number);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_source_revision_cells (\n"
    "            tenant_id    TEXT NOT NULL,\n"
    "            source_id    TEXT NOT NULL,\n"
    "            revision_id  UUID NOT NULL,\n"
    "            ordinal      INTEGER NOT NULL CHECK (ordinal >= 0),\n"
    "            record_key   TEXT NOT NULL,\n"
    "            cell_id      TEXT NOT NULL,\n"
    "            content_hash TEXT NOT NULL,\n"
    "            reference_label   TEXT NULL,\n"
    "            reference_locator TEXT NULL,\n"
    "            reference_anchor  TEXT NULL,\n"
    "            adapter_detail    BYTEA NULL,\n"
    "            PRIMARY KEY (revision_id, ordinal),\n"
    "            UNIQUE (revision_id, record_key),\n"
    "            UNIQUE (revision_id, cell_id),\n"
    "            FOREIGN KEY (tenant_id, source_id, revision_id)\n"
    "                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE "
    "RESTRICT,\n"
    "            CONSTRAINT cell_source_revision_cells_provenance_fk\n"
    "            FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, content_hash)\n"
    "                REFERENCES cells(\n"
    "                    tenant_id, source_id, source_revision_id, source_record_key, id, "
    "content_hash\n"
    "                ) ON DELETE RESTRICT\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS cell_source_revision_cells_source_idx ON cell_source_revision_cells "
    "(tenant_id, source_id, revision_id);",
    "COMMENT ON TABLE cell_sources IS 'contextunity:canonical-document-clean-start/v1';",
    "\n"
    "        DO $$ BEGIN\n"
    "            IF NOT EXISTS (\n"
    "                SELECT 1 FROM pg_constraint\n"
    "                WHERE conname = 'cell_sources_current_revision_fk'\n"
    "                  AND conrelid = 'cell_sources'::regclass\n"
    "            ) THEN\n"
    "                ALTER TABLE cell_sources ADD CONSTRAINT cell_sources_current_revision_fk\n"
    "                FOREIGN KEY (tenant_id, source_id, current_revision_id)\n"
    "                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)\n"
    "                DEFERRABLE INITIALLY DEFERRED;\n"
    "            END IF;\n"
    "            IF NOT EXISTS (\n"
    "                SELECT 1 FROM pg_constraint\n"
    "                WHERE conname = 'cells_source_revision_fk'\n"
    "                  AND conrelid = 'cells'::regclass\n"
    "            ) THEN\n"
    "                ALTER TABLE cells ADD CONSTRAINT cells_source_revision_fk\n"
    "                FOREIGN KEY (tenant_id, source_id, source_revision_id)\n"
    "                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)\n"
    "                DEFERRABLE INITIALLY DEFERRED;\n"
    "            END IF;\n"
    "        END $$;\n"
    "        ",
    "\n"
    "        CREATE OR REPLACE FUNCTION reject_source_managed_cell_payload_update()\n"
    "        RETURNS trigger\n"
    "        LANGUAGE plpgsql\n"
    "        AS $$\n"
    "        BEGIN\n"
    "            IF (\n"
    "                OLD.source_id IS NOT NULL\n"
    "                OR OLD.source_revision_id IS NOT NULL\n"
    "                OR OLD.source_record_key IS NOT NULL\n"
    "            ) AND (\n"
    "                NEW.id IS DISTINCT FROM OLD.id\n"
    "                OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id\n"
    "                OR NEW.user_id IS DISTINCT FROM OLD.user_id\n"
    "                OR NEW.cell_kind IS DISTINCT FROM OLD.cell_kind\n"
    "                OR NEW.source_type IS DISTINCT FROM OLD.source_type\n"
    "                OR NEW.source_ref IS DISTINCT FROM OLD.source_ref\n"
    "                OR NEW.title IS DISTINCT FROM OLD.title\n"
    "                OR NEW.content IS DISTINCT FROM OLD.content\n"
    "                OR NEW.struct_data IS DISTINCT FROM OLD.struct_data\n"
    "                OR NEW.keywords_text IS DISTINCT FROM OLD.keywords_text\n"
    "                OR NEW.content_hash IS DISTINCT FROM OLD.content_hash\n"
    "                OR NEW.scope_path IS DISTINCT FROM OLD.scope_path\n"
    "                OR NEW.confidence IS DISTINCT FROM OLD.confidence\n"
    "                OR NEW.visibility IS DISTINCT FROM OLD.visibility\n"
    "                OR NEW.source_id IS DISTINCT FROM OLD.source_id\n"
    "                OR NEW.source_revision_id IS DISTINCT FROM OLD.source_revision_id\n"
    "                OR NEW.source_record_key IS DISTINCT FROM OLD.source_record_key\n"
    "            ) THEN\n"
    "                RAISE EXCEPTION\n"
    "                    'source-managed Cell mutation requires lifecycle replacement';\n"
    "            END IF;\n"
    "            RETURN NEW;\n"
    "        END\n"
    "        $$;\n"
    "        DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard ON cells;\n"
    "        CREATE TRIGGER cells_source_managed_immutable_guard\n"
    "        BEFORE UPDATE ON cells\n"
    "        FOR EACH ROW EXECUTE FUNCTION reject_source_managed_cell_payload_update();\n"
    "\n"
    "        ",
    "\n"
    "        DO $$ BEGIN\n"
    "            IF NOT EXISTS (\n"
    "                SELECT 1 FROM pg_constraint\n"
    "                WHERE conname = 'cell_source_revision_cells_provenance_fk'\n"
    "                  AND conrelid = 'cell_source_revision_cells'::regclass\n"
    "            ) THEN\n"
    "                ALTER TABLE cell_source_revision_cells\n"
    "                    ADD CONSTRAINT cell_source_revision_cells_provenance_fk\n"
    "                    FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, "
    "content_hash)\n"
    "                    REFERENCES cells(\n"
    "                        tenant_id, source_id, source_revision_id, source_record_key, id, "
    "content_hash\n"
    "                    ) ON DELETE RESTRICT;\n"
    "            END IF;\n"
    "            ALTER TABLE cells DROP CONSTRAINT IF EXISTS cells_source_revision_shape_check;\n"
    "            ALTER TABLE cells ADD CONSTRAINT cells_source_revision_shape_check CHECK (\n"
    "                (\n"
    "                    source_id IS NULL\n"
    "                    AND source_revision_id IS NULL\n"
    "                    AND source_record_key IS NULL\n"
    "                )\n"
    "                OR (\n"
    "                    source_id IS NOT NULL\n"
    "                    AND source_revision_id IS NOT NULL\n"
    "                    AND source_record_key IS NOT NULL\n"
    "                )\n"
    "            );\n"
    "        END $$;\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_embedding_jobs (\n"
    "            job_id          TEXT PRIMARY KEY,\n"
    "            tenant_id       TEXT NOT NULL,\n"
    "            cell_id         TEXT NOT NULL REFERENCES cells(id) ON DELETE CASCADE,\n"
    "            content_hash    TEXT NOT NULL,\n"
    "            profile         TEXT NOT NULL,\n"
    "            status          TEXT NOT NULL CHECK (status IN "
    "('pending','processing','ready','failed','skipped')),\n"
    "            attempt         INTEGER NOT NULL DEFAULT 0,\n"
    "            lease_id        TEXT,\n"
    "            lease_until     TIMESTAMPTZ,\n"
    "            error_code      TEXT,\n"
    "            idempotency_key TEXT NOT NULL UNIQUE,\n"
    "            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS embedding_jobs_claim_idx ON cell_embedding_jobs (tenant_id, status, "
    "lease_until);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_edge_revisions (\n"
    "            tenant_id TEXT NOT NULL, edge_id UUID NOT NULL, revision_id UUID NOT NULL,\n"
    "            revision_number INTEGER NOT NULL CHECK (revision_number >= 1),\n"
    "            source_cell_id TEXT NOT NULL CHECK (source_cell_id ~ "
    "'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),\n"
    "            target_cell_id TEXT NOT NULL CHECK (target_cell_id ~ "
    "'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),\n"
    "            relation TEXT NOT NULL, weight DOUBLE PRECISION NOT NULL CHECK (weight >= 0.0 AND "
    "weight <= 1.0),\n"
    "            evidence_refs JSONB NOT NULL, review JSONB NOT NULL,\n"
    "            origin TEXT NOT NULL CHECK (origin IN ('api','ingestion')),\n"
    "            content_hash TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, edge_id, revision_id), UNIQUE (tenant_id, edge_id, "
    "revision_number),\n"
    "            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE "
    "RESTRICT,\n"
    "            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE "
    "RESTRICT\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS graph_enrichment_jobs (\n"
    "            job_id             UUID PRIMARY KEY,\n"
    "            tenant_id          TEXT NOT NULL,\n"
    "            source_id          TEXT NOT NULL,\n"
    "            source_revision_id UUID NOT NULL,\n"
    "            operation_id       UUID NOT NULL,\n"
    "            semantic_digest    TEXT NOT NULL CONSTRAINT "
    "graph_enrichment_jobs_semantic_digest_check CHECK (semantic_digest ~ '^[0-9a-f]{64}$'),\n"
    "            extractor_id       TEXT NOT NULL CONSTRAINT graph_enrichment_jobs_extractor_id_check "
    "CHECK (length(extractor_id) BETWEEN 1 AND 128),\n"
    "            snapshot_digest    TEXT NOT NULL CONSTRAINT "
    "graph_enrichment_jobs_snapshot_digest_check CHECK (snapshot_digest ~ '^[0-9a-f]{64}$'),\n"
    "            retry_limit        INTEGER NOT NULL CONSTRAINT "
    "graph_enrichment_jobs_retry_limit_check CHECK (retry_limit BETWEEN 0 AND 3),\n"
    "            state              TEXT NOT NULL CONSTRAINT graph_enrichment_jobs_state_check CHECK "
    "(\n"
    "                state IN ('queued','claimed','publishing','published','skipped','failed')\n"
    "            ),\n"
    "            attempt            INTEGER NOT NULL DEFAULT 0 CONSTRAINT "
    "graph_enrichment_jobs_attempt_check CHECK (attempt BETWEEN 0 AND 4),\n"
    "            lease_epoch        BIGINT NOT NULL DEFAULT 0 CONSTRAINT "
    "graph_enrichment_jobs_lease_epoch_check CHECK (lease_epoch >= 0),\n"
    "            claimant_id        TEXT NULL CONSTRAINT graph_enrichment_jobs_claimant_id_check "
    "CHECK (\n"
    "                claimant_id IS NULL OR length(claimant_id) BETWEEN 1 AND 256\n"
    "            ),\n"
    "            lease_expires_at   TIMESTAMPTZ NULL,\n"
    "            error_code         TEXT NULL CONSTRAINT graph_enrichment_jobs_error_code_check CHECK "
    "(error_code IS NULL OR error_code IN (\n"
    "                'BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED',\n"
    "                'BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED',\n"
    "                'BRAIN_GRAPH_ENRICHMENT_LEASE_LOST',\n"
    "                'BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT',\n"
    "                'BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED',\n"
    "                'BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED',\n"
    "                'BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED',\n"
    "                'BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED'\n"
    "            )),\n"
    "            created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            CONSTRAINT graph_enrichment_jobs_tenant_id_operation_id_key UNIQUE (tenant_id, "
    "operation_id),\n"
    "            CONSTRAINT graph_enrichment_jobs_tenant_id_source_id_source_revision_id_job_id_key "
    "UNIQUE (tenant_id, source_id, source_revision_id, job_id),\n"
    "            CONSTRAINT graph_enrichment_jobs_tenant_id_source_id_source_revision_id_fkey FOREIGN "
    "KEY (tenant_id, source_id, source_revision_id)\n"
    "                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)\n"
    "                ON DELETE RESTRICT,\n"
    "            CONSTRAINT graph_enrichment_jobs_lease_check CHECK (\n"
    "                (state IN ('claimed','publishing')\n"
    "                 AND claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_epoch > "
    "0)\n"
    "                OR\n"
    "                (state NOT IN ('claimed','publishing')\n"
    "                 AND claimant_id IS NULL AND lease_expires_at IS NULL)\n"
    "            ),\n"
    "            CONSTRAINT graph_enrichment_jobs_failed_error_check CHECK (state <> 'failed' OR "
    "error_code IS NOT NULL),\n"
    "            CONSTRAINT graph_enrichment_jobs_semantic_identity_key UNIQUE (tenant_id, source_id, "
    "source_revision_id, extractor_id, snapshot_digest)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS graph_enrichment_jobs_claim_idx ON graph_enrichment_jobs (tenant_id, "
    "state, lease_expires_at, created_at);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS graph_enrichment_batches (\n"
    "            batch_id UUID PRIMARY KEY, tenant_id TEXT NOT NULL, source_id TEXT NOT NULL,\n"
    "            source_revision_id UUID NOT NULL, job_id UUID NOT NULL,\n"
    "            batch_digest TEXT NOT NULL CONSTRAINT graph_enrichment_batches_batch_digest_check "
    "CHECK (batch_digest ~ '^[0-9a-f]{64}$'), canonical_bytes BYTEA NOT NULL,\n"
    "            extractor_id TEXT NOT NULL CONSTRAINT graph_enrichment_batches_extractor_id_check "
    "CHECK (length(extractor_id) BETWEEN 1 AND 128),\n"
    "            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            CONSTRAINT graph_enrichment_batches_digest_uq UNIQUE (tenant_id, source_id, "
    "source_revision_id, batch_digest),\n"
    "            CONSTRAINT graph_enrichment_batches_batch_uq UNIQUE (tenant_id, source_id, "
    "source_revision_id, batch_id),\n"
    "            CONSTRAINT graph_enrichment_batches_source_fk FOREIGN KEY (tenant_id, source_id, "
    "source_revision_id)\n"
    "                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE "
    "RESTRICT,\n"
    "            CONSTRAINT graph_enrichment_batches_job_fk FOREIGN KEY (tenant_id, source_id, "
    "source_revision_id, job_id)\n"
    "                REFERENCES graph_enrichment_jobs(tenant_id, source_id, source_revision_id, "
    "job_id) ON DELETE RESTRICT\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS graph_enrichment_batches_source_idx ON graph_enrichment_batches "
    "(tenant_id, source_id, source_revision_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_cells (\n"
    "            tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, source_revision_id UUID NOT NULL,\n"
    "            batch_id UUID NOT NULL,\n"
    "            source_local_node_key TEXT NOT NULL, cell_id TEXT NOT NULL, content_hash TEXT NOT "
    "NULL,\n"
    "            PRIMARY KEY (tenant_id, batch_id, source_local_node_key), CONSTRAINT "
    "graph_enrichment_batch_cells_tenant_id_batch_id_cell_id_key UNIQUE (tenant_id, batch_id, "
    "cell_id),\n"
    "            CONSTRAINT graph_enrichment_batch_cells_batch_fk FOREIGN KEY (tenant_id, source_id, "
    "source_revision_id, batch_id)\n"
    "                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, "
    "batch_id) ON DELETE RESTRICT,\n"
    "            CONSTRAINT graph_enrichment_batch_cells_tenant_id_cell_id_fkey FOREIGN KEY "
    "(tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_edges (\n"
    "            tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, source_revision_id UUID NOT NULL,\n"
    "            batch_id UUID NOT NULL,\n"
    "            source_local_node_key TEXT NOT NULL, target_local_node_key TEXT NOT NULL, relation "
    "TEXT NOT NULL,\n"
    "            edge_id UUID NOT NULL, revision_id UUID NOT NULL,\n"
    "            content_hash TEXT NOT NULL CONSTRAINT "
    "graph_enrichment_batch_edges_content_hash_check CHECK (content_hash ~ '^[0-9a-f]{64}$'),\n"
    "            PRIMARY KEY (tenant_id, batch_id, source_local_node_key, target_local_node_key, "
    "relation),\n"
    "            CONSTRAINT graph_enrichment_batch_edges_tenant_id_batch_id_edge_id_revision_id_key "
    "UNIQUE (tenant_id, batch_id, edge_id, revision_id),\n"
    "            CONSTRAINT graph_enrichment_batch_edges_batch_fk FOREIGN KEY (tenant_id, source_id, "
    "source_revision_id, batch_id)\n"
    "                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, "
    "batch_id) ON DELETE RESTRICT,\n"
    "            CONSTRAINT graph_enrichment_batch_edges_edge_fk FOREIGN KEY (tenant_id, edge_id, "
    "revision_id) REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id) ON DELETE RESTRICT\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS graph_enrichment_heads (\n"
    "            tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, source_revision_id UUID NOT NULL,\n"
    "            batch_id UUID NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, source_id),\n"
    "            CONSTRAINT graph_enrichment_heads_batch_fk FOREIGN KEY (tenant_id, source_id, "
    "source_revision_id, batch_id)\n"
    "                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, "
    "batch_id) ON DELETE RESTRICT\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE OR REPLACE FUNCTION reject_graph_enrichment_immutable_update()\n"
    "        RETURNS trigger LANGUAGE plpgsql AS $$\n"
    "        BEGIN\n"
    "            RAISE EXCEPTION 'graph enrichment batches and mappings are immutable';\n"
    "        END\n"
    "        $$;\n"
    "        DROP TRIGGER IF EXISTS graph_enrichment_batches_no_update ON graph_enrichment_batches;\n"
    "        DROP TRIGGER IF EXISTS graph_enrichment_batch_cells_no_update ON "
    "graph_enrichment_batch_cells;\n"
    "        DROP TRIGGER IF EXISTS graph_enrichment_batch_edges_no_update ON "
    "graph_enrichment_batch_edges;\n"
    "        CREATE TRIGGER graph_enrichment_batches_no_update BEFORE UPDATE ON "
    "graph_enrichment_batches\n"
    "            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();\n"
    "        CREATE TRIGGER graph_enrichment_batch_cells_no_update BEFORE UPDATE ON "
    "graph_enrichment_batch_cells\n"
    "            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();\n"
    "        CREATE TRIGGER graph_enrichment_batch_edges_no_update BEFORE UPDATE ON "
    "graph_enrichment_batch_edges\n"
    "            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_edges (\n"
    "            tenant_id           TEXT NOT NULL,\n"
    "            edge_id             UUID NOT NULL,\n"
    "            source_cell_id      TEXT NOT NULL CHECK (source_cell_id ~ "
    "'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),\n"
    "            target_cell_id      TEXT NOT NULL CHECK (target_cell_id ~ "
    "'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),\n"
    "            relation            TEXT NOT NULL,\n"
    "            current_revision_id UUID NOT NULL,\n"
    "            created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, edge_id),\n"
    "            UNIQUE (tenant_id, source_cell_id, target_cell_id, relation),\n"
    "            FOREIGN KEY (tenant_id, edge_id, current_revision_id)\n"
    "                REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id)\n"
    "                DEFERRABLE INITIALLY DEFERRED,\n"
    "            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE "
    "RESTRICT,\n"
    "            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE "
    "RESTRICT\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS cell_edges_source_idx ON cell_edges (tenant_id, source_cell_id);",
    "CREATE INDEX IF NOT EXISTS cell_edges_target_idx ON cell_edges (tenant_id, target_cell_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_edge_commands (\n"
    "            tenant_id               TEXT NOT NULL,\n"
    "            command_id              UUID NOT NULL,\n"
    "            semantic_digest         TEXT NOT NULL,\n"
    "            format_version          TEXT NOT NULL,\n"
    "            canonical_payload_bytes BYTEA NOT NULL,\n"
    "            decision                TEXT NOT NULL CHECK (decision IN ('applied','rejected')),\n"
    "            result_payload          JSONB NOT NULL,\n"
    "            created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, command_id)\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_aliases (\n"
    "            tenant_id   TEXT NOT NULL,\n"
    "            alias       TEXT NOT NULL,\n"
    "            node_id     TEXT NOT NULL,\n"
    "            source      TEXT NOT NULL,\n"
    "            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, alias),\n"
    "            FOREIGN KEY (tenant_id, node_id) REFERENCES cells(tenant_id, id) ON DELETE CASCADE\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS cell_aliases_node_id_idx ON cell_aliases (node_id);",
    "CREATE INDEX IF NOT EXISTS cell_aliases_tenant_idx ON cell_aliases (tenant_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS cell_edge_ingestions (\n"
    "            tenant_id       TEXT NOT NULL,\n"
    "            ingestion_id    UUID NOT NULL,\n"
    "            manifest_digest TEXT NOT NULL,\n"
    "        batch_kind      TEXT NOT NULL CHECK (batch_kind IN ('cell_edge_batch','portable')),\n"
    "            decision        TEXT NOT NULL CHECK (decision IN ('applied','no_change')),\n"
    "            result_payload  JSONB NOT NULL,\n"
    "            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, ingestion_id)\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS conversation_records (\n"
    "            record_id        UUID PRIMARY KEY,\n"
    "            tenant_id        TEXT NOT NULL,\n"
    "            user_id          TEXT NOT NULL,\n"
    "            session_id       TEXT NULL,\n"
    "            role             TEXT NOT NULL CHECK (role IN "
    "('user','assistant','system','tool')),\n"
    "            kind             TEXT NOT NULL CHECK (kind IN "
    "('message','turn_summary','conversation_note')),\n"
    "            content          TEXT NOT NULL,\n"
    "            content_hash     TEXT NOT NULL CHECK (content_hash ~ '^sha256:[0-9a-f]{64}$'),\n"
    "            source_hash      TEXT NOT NULL CHECK (source_hash ~ '^sha256:[0-9a-f]{64}$'),\n"
    "            graph_run_id     UUID NULL,\n"
    "            metadata_version INTEGER NOT NULL CHECK (metadata_version = 1),\n"
    "            idempotency_key  TEXT NOT NULL,\n"
    "            metadata         JSONB NOT NULL DEFAULT '{}'::jsonb,\n"
    "            created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            UNIQUE (tenant_id, idempotency_key)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS conversation_records_tenant_user_time_idx ON conversation_records "
    "(tenant_id, user_id, created_at DESC);",
    "CREATE INDEX IF NOT EXISTS conversation_records_tenant_session_time_idx ON conversation_records "
    "(tenant_id, session_id, created_at DESC);",
    "CREATE INDEX IF NOT EXISTS conversation_records_tenant_run_idx ON conversation_records "
    "(tenant_id, graph_run_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS execution_traces (\n"
    "            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),\n"
    "            tenant_id       TEXT NOT NULL,\n"
    "            agent_id        TEXT NOT NULL,\n"
    "            session_id      TEXT NULL,\n"
    "            user_id         TEXT NULL,\n"
    "            graph_name      TEXT NULL,\n"
    "            tool_calls      JSONB NOT NULL DEFAULT '[]'::jsonb,\n"
    "            token_usage     JSONB NOT NULL DEFAULT '{}'::jsonb,\n"
    "            timing_ms       INTEGER NULL,\n"
    "            security_flags  JSONB NOT NULL DEFAULT '{}'::jsonb,\n"
    "            metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,\n"
    "            provenance      TEXT[] NULL,\n"
    "            graph_run_id    UUID NULL,\n"
    "            payload_digest  TEXT NULL,\n"
    "            terminal_status TEXT NULL CHECK (terminal_status IN "
    "('succeeded','failed','cancelled')),\n"
    "            terminal_reason TEXT NULL,\n"
    "            trace_schema_version TEXT NOT NULL DEFAULT 'contextunity.execution-trace/v1'\n"
    "                CONSTRAINT execution_traces_schema_v1_check\n"
    "                CHECK (trace_schema_version = 'contextunity.execution-trace/v1'),\n"
    "            prompt_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,\n"
    "            steps           JSONB NOT NULL DEFAULT '[]'::jsonb,\n"
    "            control_evidence JSONB NOT NULL DEFAULT '{}'::jsonb\n"
    "                CONSTRAINT execution_traces_control_evidence_object_check\n"
    "                CHECK (jsonb_typeof(control_evidence) = 'object'),\n"
    "            final_verdict JSONB NOT NULL DEFAULT '{}'::jsonb\n"
    "                CONSTRAINT execution_traces_final_verdict_object_check\n"
    "                CHECK (jsonb_typeof(final_verdict) = 'object'),\n"
    "            created_at      TIMESTAMPTZ NOT NULL DEFAULT now()\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS execution_traces_tenant_idx ON execution_traces (tenant_id);",
    "CREATE INDEX IF NOT EXISTS execution_traces_agent_idx ON execution_traces (agent_id);",
    "CREATE INDEX IF NOT EXISTS execution_traces_session_idx ON execution_traces (session_id);",
    "CREATE INDEX IF NOT EXISTS execution_traces_created_idx ON execution_traces (created_at DESC);",
    "CREATE INDEX IF NOT EXISTS execution_traces_tenant_created_idx ON execution_traces (tenant_id,  "
    "created_at DESC);",
    "CREATE INDEX IF NOT EXISTS execution_traces_tenant_graph_created_idx ON execution_traces "
    "(tenant_id,  graph_name, created_at DESC);",
    "CREATE INDEX IF NOT EXISTS execution_traces_tenant_user_created_idx ON execution_traces "
    "(tenant_id,  user_id, created_at DESC);",
    "CREATE INDEX IF NOT EXISTS execution_traces_tenant_session_created_idx ON execution_traces "
    "(tenant_id,  session_id, created_at DESC);",
    "CREATE UNIQUE INDEX IF NOT EXISTS execution_traces_tenant_id_uq ON execution_traces (tenant_id, "
    "id);",
    "CREATE UNIQUE INDEX IF NOT EXISTS execution_traces_tenant_graph_run_uq ON execution_traces "
    "(tenant_id, graph_run_id) WHERE graph_run_id IS NOT NULL;",
    "\n"
    "        CREATE TABLE IF NOT EXISTS outcome_observations (\n"
    "            observation_id UUID PRIMARY KEY,\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            trace_id UUID NOT NULL,\n"
    "            graph_run_id UUID NOT NULL,\n"
    "            verdict_digest TEXT NOT NULL CHECK (verdict_digest ~ '^[0-9a-f]{64}$'),\n"
    "            observation_kind TEXT NOT NULL CHECK (observation_kind IN "
    "('verified_success','verified_failure','neutral')),\n"
    "            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),\n"
    "            source_ref TEXT NOT NULL,\n"
    "            occurred_at TIMESTAMPTZ NOT NULL,\n"
    "            idempotency_key TEXT NOT NULL,\n"
    "            canonical_digest TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),\n"
    "            policy_version TEXT NOT NULL,\n"
    "            resolution_receipt JSONB NOT NULL CHECK (jsonb_typeof(resolution_receipt) = "
    "'object'),\n"
    "            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            CONSTRAINT outcome_observations_trace_scope_fk\n"
    "                FOREIGN KEY (tenant_id, trace_id)\n"
    "                REFERENCES execution_traces(tenant_id, id) ON DELETE RESTRICT,\n"
    "            UNIQUE (tenant_id, source_authority, idempotency_key)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS outcome_observations_trace_idx ON outcome_observations (tenant_id, "
    "trace_id);",
    "CREATE UNIQUE INDEX IF NOT EXISTS outcome_observations_tenant_id_uq ON outcome_observations "
    "(tenant_id, observation_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS execution_trace_artifacts (\n"
    "            artifact_id UUID PRIMARY KEY,\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            project_id TEXT NOT NULL,\n"
    "            trace_id UUID NOT NULL,\n"
    "            graph_run_id UUID NOT NULL,\n"
    "            invocation_id UUID NOT NULL,\n"
    "            provider_attempt_id UUID NOT NULL,\n"
    "            artifact_kind TEXT NOT NULL CHECK (artifact_kind = 'model_io'),\n"
    "            content_schema TEXT NOT NULL CHECK (content_schema = "
    "'contextunity.model-io-content/v1'),\n"
    "            capture_state TEXT NOT NULL CHECK (capture_state IN "
    "('captured','disabled','redacted','rejected','unavailable')),\n"
    "            storage_state TEXT NOT NULL CHECK (storage_state IN "
    "('hot','archiving','cold','restoring','purging','purged')),\n"
    "            lifecycle_profile_id TEXT NOT NULL,\n"
    "            content_digest TEXT NOT NULL,\n"
    "            reservation_digest TEXT NOT NULL,\n"
    "            protected_envelope JSONB NULL,\n"
    "            archive_receipt JSONB NULL,\n"
    "            request_bytes BIGINT NOT NULL CHECK (request_bytes >= 0),\n"
    "            response_bytes BIGINT NOT NULL CHECK (response_bytes >= 0),\n"
    "            revision BIGINT NOT NULL CHECK (revision >= 1),\n"
    "            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            purged_at TIMESTAMPTZ NULL,\n"
    "            UNIQUE (tenant_id, project_id, graph_run_id, provider_attempt_id, artifact_kind)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS execution_trace_artifacts_trace_idx ON execution_trace_artifacts "
    "(tenant_id, project_id, trace_id);",
    "\n"
    "        CREATE UNLOGGED TABLE IF NOT EXISTS blackboard (\n"
    "            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),\n"
    "            tenant_id   TEXT NOT NULL,\n"
    "            scope_path  LTREE NOT NULL,\n"
    "            content     JSONB NOT NULL,\n"
    "            embedding   VECTOR(768) NULL,\n"
    "            metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,\n"
    "            ttl_until   TIMESTAMPTZ NULL,\n"
    "            created_by  TEXT NULL,\n"
    "            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS blackboard_scope_gist\n"
    "            ON blackboard USING GIST (scope_path);\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS blackboard_tenant_idx ON blackboard (tenant_id);",
    "\n"
    "        CREATE INDEX IF NOT EXISTS blackboard_ttl_idx\n"
    "            ON blackboard (ttl_until) WHERE ttl_until IS NOT NULL;\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS synapses (\n"
    "            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),\n"
    "            tenant_id       TEXT NOT NULL,\n"
    "            agent_id        TEXT NOT NULL,\n"
    "            graph_name      TEXT NULL,\n"
    "            graph_run_id    TEXT NULL,\n"
    "            node_id         TEXT NULL,\n"
    "            node_name       TEXT NULL,\n"
    "\n"
    "            -- What was done\n"
    "            action_type     TEXT NOT NULL,\n"
    "            action_data     JSONB NOT NULL CHECK (jsonb_typeof(action_data) = 'object'),\n"
    "            action_data_ref TEXT NULL,\n"
    "            context_summary TEXT NULL,\n"
    "            thought_trace_ref TEXT NULL,\n"
    "            content_hash    TEXT NULL,\n"
    "            client_id       TEXT NULL,\n"
    "\n"
    "            -- Node classification (for credit assignment)\n"
    "            node_role       TEXT NOT NULL DEFAULT 'worker'\n"
    "                            CHECK (node_role IN ('planner','worker','terminal','router')),\n"
    "            fault_class     TEXT NULL\n"
    "                            CHECK (fault_class IN "
    "('agent_fault','infra_fault','upstream_fault',\n"
    "                                                   'policy_fault','reference_fault')),\n"
    "\n"
    "            -- Lifecycle (OpenExp 8-state pattern)\n"
    "            status          TEXT NOT NULL DEFAULT 'active'\n"
    "                            CHECK (status IN ('active','confirmed','outdated',\n"
    "                                              "
    "'archived','contradicted','superseded','merged','deleted')),\n"
    "\n"
    "            -- Outcome assessment (3-layer from OpenExp)\n"
    "            q_action        DOUBLE PRECISION NOT NULL DEFAULT 0.5,\n"
    "            q_hypothesis    DOUBLE PRECISION NOT NULL DEFAULT 0.5,\n"
    "            q_relevance     DOUBLE PRECISION NOT NULL DEFAULT 0.5,\n"
    "            q_composite     DOUBLE PRECISION GENERATED ALWAYS AS (\n"
    "                                (q_action * 0.5) + (q_hypothesis * 0.3) + (q_relevance * 0.2)\n"
    "                            ) STORED,\n"
    "\n"
    "            -- Spatial + temporal\n"
    "            scope_path      LTREE NULL,\n"
    "            embedding       VECTOR(768) NULL,\n"
    "            metadata        JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metadata) = "
    "'object'),\n"
    "            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS synapses_q_composite_idx\n"
    "            ON synapses (q_composite DESC);\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS synapses_tenant_q_composite_idx\n"
    "            ON synapses (tenant_id, q_composite DESC);\n"
    "        ",
    "\n"
    "        CREATE INDEX IF NOT EXISTS synapses_scope_gist\n"
    "            ON synapses USING GIST (scope_path);\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS synapses_agent_idx ON synapses (agent_id);",
    "CREATE INDEX IF NOT EXISTS synapses_run_idx ON synapses (graph_run_id);",
    "\n"
    "        CREATE INDEX IF NOT EXISTS synapses_status_idx\n"
    "            ON synapses (status) WHERE status IN ('active', 'confirmed');\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS synapses_tenant_idx ON synapses (tenant_id);",
    "CREATE UNIQUE INDEX IF NOT EXISTS synapses_tenant_id_uq ON synapses (tenant_id, id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS outcome_synapse_effects (\n"
    "            effect_id UUID PRIMARY KEY,\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            observation_id UUID NOT NULL,\n"
    "            synapse_id UUID NOT NULL,\n"
    "            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),\n"
    "            idempotency_key TEXT NOT NULL,\n"
    "            policy_version TEXT NOT NULL,\n"
    "            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            CONSTRAINT outcome_synapse_effects_observation_scope_fk\n"
    "                FOREIGN KEY (tenant_id, observation_id)\n"
    "                REFERENCES outcome_observations(tenant_id, observation_id)\n"
    "                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,\n"
    "            CONSTRAINT outcome_synapse_effects_synapse_scope_fk\n"
    "                FOREIGN KEY (tenant_id, synapse_id)\n"
    "                REFERENCES synapses(tenant_id, id) ON DELETE RESTRICT,\n"
    "            UNIQUE (tenant_id, source_authority, idempotency_key, synapse_id)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS outcome_synapse_effects_observation_idx ON outcome_synapse_effects "
    "(tenant_id, observation_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS debug_cases (\n"
    "            case_id             UUID PRIMARY KEY,\n"
    "            tenant_id           TEXT NOT NULL,\n"
    "            fingerprint_version TEXT NOT NULL CHECK (fingerprint_version = "
    "'contextunity.udb-fingerprint/v1'),\n"
    "            fingerprint         TEXT NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{64}$'),\n"
    "            fault_class         TEXT NOT NULL CHECK (fault_class IN "
    "('agent_fault','infra_fault','upstream_fault','policy_fault','reference_fault')),\n"
    "            operation_kind      TEXT NOT NULL CHECK (operation_kind IN "
    "('brain_search','brain_read','auto_extract','secure_node','synapse_record','memory_synthesis','embedding_enrichment','model_invocation','tool_invocation','cell_edge_mutation')),\n"
    "            policy_version      TEXT NOT NULL CHECK (policy_version = "
    "'contextunity.error-evidence/v1'),\n"
    "            comparison_key      JSONB NOT NULL,\n"
    "            state               TEXT NOT NULL CHECK (state IN ('open','resolved')),\n"
    "            fault_count         INTEGER NOT NULL CHECK (fault_count >= 1),\n"
    "            success_count       INTEGER NOT NULL CHECK (success_count >= 0),\n"
    "            q_error             DOUBLE PRECISION NOT NULL CHECK (q_error >= 0.0 AND q_error <= "
    "1.0),\n"
    "            case_revision       INTEGER NOT NULL CHECK (case_revision >= 1),\n"
    "            first_occurred_at   TIMESTAMPTZ NOT NULL,\n"
    "            last_occurred_at    TIMESTAMPTZ NOT NULL,\n"
    "            resolved_at         TIMESTAMPTZ NULL,\n"
    "            UNIQUE (tenant_id, case_id),\n"
    "            UNIQUE (tenant_id, fingerprint_version, fingerprint)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS debug_cases_tenant_state_idx ON debug_cases (tenant_id, state, "
    "last_occurred_at DESC);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS debug_case_occurrences (\n"
    "            occurrence_id       UUID PRIMARY KEY,\n"
    "            case_id             UUID NOT NULL,\n"
    "            tenant_id           TEXT NOT NULL,\n"
    "            producer_id         TEXT NOT NULL,\n"
    "            idempotency_key     TEXT NOT NULL,\n"
    "            fingerprint_version TEXT NOT NULL,\n"
    "            fingerprint         TEXT NOT NULL,\n"
    "            fault_class         TEXT NOT NULL,\n"
    "            operation_kind      TEXT NOT NULL,\n"
    "            fault_code          TEXT NOT NULL,\n"
    "            policy_version      TEXT NOT NULL,\n"
    "            comparison_key      JSONB NOT NULL,\n"
    "            trace_id            UUID NULL,\n"
    "            graph_run_id        UUID NULL,\n"
    "            node_id             TEXT NULL,\n"
    "            step_id             UUID NULL,\n"
    "            occurred_at         TIMESTAMPTZ NOT NULL,\n"
    "            canonical_digest    TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),\n"
    "            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON "
    "DELETE RESTRICT,\n"
    "            UNIQUE (tenant_id, case_id, occurrence_id),\n"
    "            UNIQUE (tenant_id, producer_id, idempotency_key)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS debug_occurrences_tenant_case_idx ON debug_case_occurrences "
    "(tenant_id, case_id, occurred_at DESC);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS debug_case_recoveries (\n"
    "            recovery_id            UUID PRIMARY KEY,\n"
    "            case_id                UUID NOT NULL,\n"
    "            tenant_id              TEXT NOT NULL,\n"
    "            policy_version         TEXT NOT NULL,\n"
    "            comparison_key         JSONB NOT NULL,\n"
    "            expected_case_revision INTEGER NOT NULL,\n"
    "            exposure_id            TEXT NOT NULL,\n"
    "            kind                   TEXT NOT NULL CHECK (kind IN "
    "('verified_recovery_probe','comparable_success')),\n"
    "            verified_at            TIMESTAMPTZ NOT NULL,\n"
    "            canonical_digest       TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),\n"
    "            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON "
    "DELETE RESTRICT,\n"
    "            UNIQUE (case_id, exposure_id)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS debug_recoveries_tenant_case_idx ON debug_case_recoveries (tenant_id, "
    "case_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS debug_case_transitions (\n"
    "            transition_id          TEXT PRIMARY KEY,\n"
    "            case_id                UUID NOT NULL,\n"
    "            tenant_id              TEXT NOT NULL,\n"
    "            transition_kind        TEXT NOT NULL CHECK (transition_kind IN "
    "('resolved','reopened')),\n"
    "            expected_case_revision INTEGER NOT NULL,\n"
    "            trigger_occurrence_id  UUID NULL,\n"
    "            transitioned_at        TIMESTAMPTZ NOT NULL,\n"
    "            canonical_digest       TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),\n"
    "            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON "
    "DELETE RESTRICT,\n"
    "            FOREIGN KEY (tenant_id, case_id, trigger_occurrence_id)\n"
    "                REFERENCES debug_case_occurrences(tenant_id, case_id, occurrence_id) ON DELETE "
    "RESTRICT,\n"
    "            UNIQUE (case_id, transition_id)\n"
    "        );\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS debug_transitions_tenant_case_idx ON debug_case_transitions "
    "(tenant_id, case_id);",
    "\n"
    "        CREATE TABLE IF NOT EXISTS debug_case_mitigations (\n"
    "            attempt_id             UUID PRIMARY KEY,\n"
    "            case_id                UUID NOT NULL,\n"
    "            tenant_id              TEXT NOT NULL,\n"
    "            expected_case_revision INTEGER NOT NULL,\n"
    "            kind                   TEXT NOT NULL CHECK (kind IN "
    "('retry','mitigation','manual_probe')),\n"
    "            idempotency_key        TEXT NOT NULL,\n"
    "            attempted_at           TIMESTAMPTZ NOT NULL,\n"
    "            canonical_digest        TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),\n"
    "            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON "
    "DELETE RESTRICT,\n"
    "            UNIQUE (case_id, idempotency_key)\n"
    "        );\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engrams (\n"
    "            engram_id UUID PRIMARY KEY,\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            owner_user_id TEXT NULL,\n"
    "            project_id TEXT NOT NULL,\n"
    "            current_revision INTEGER NOT NULL CHECK (current_revision >= 1),\n"
    "            aggregate_revision INTEGER NOT NULL DEFAULT 1 CHECK (aggregate_revision >= 1),\n"
    "            lifecycle TEXT NOT NULL CHECK (lifecycle IN "
    "('draft','active','superseded','archived','rejected')),\n"
    "            eligibility TEXT NOT NULL CHECK (eligibility IN "
    "('review_required','provisional','blocked')),\n"
    "            active_content_hash TEXT NULL,\n"
    "            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            owner_kind TEXT NOT NULL CHECK (owner_kind IN ('user','project','tenant')),\n"
    "            owner_id TEXT NOT NULL CHECK (length(btrim(owner_id)) > 0)\n"
    "            ,UNIQUE (tenant_id, engram_id)\n"
    "            ,UNIQUE (tenant_id, project_id, engram_id)\n"
    "            ,CONSTRAINT engrams_tenant_owner_id_uq\n"
    "                UNIQUE (tenant_id, owner_kind, owner_id, engram_id)\n"
    "            ,CONSTRAINT engrams_owner_pair_check CHECK (\n"
    "                (owner_kind = 'user' AND owner_id = owner_user_id)\n"
    "                OR (owner_kind = 'project' AND owner_id = project_id AND owner_user_id IS NULL)\n"
    "                OR (owner_kind = 'tenant' AND owner_id = tenant_id AND owner_user_id IS NULL)\n"
    "            )\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_transitions (\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL CHECK (revision >= 2),\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            operation_id UUID NOT NULL,\n"
    "            request_digest TEXT NOT NULL,\n"
    "            transition TEXT NOT NULL CHECK (transition IN ('archive','reject','supersede')),\n"
    "            expected_revision INTEGER NOT NULL CHECK (expected_revision >= 1),\n"
    "            previous_lifecycle TEXT NOT NULL CHECK (previous_lifecycle IN ('draft','active')),\n"
    "            previous_eligibility TEXT NOT NULL CHECK (previous_eligibility IN "
    "('review_required','provisional')),\n"
    "            lifecycle TEXT NOT NULL CHECK (lifecycle IN ('superseded','archived','rejected')),\n"
    "            eligibility TEXT NOT NULL CHECK (eligibility IN ('review_required','provisional')),\n"
    "            successor_engram_id UUID NULL,\n"
    "            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (engram_id, revision),\n"
    "            FOREIGN KEY (tenant_id, engram_id) REFERENCES engrams(tenant_id, engram_id) ON "
    "DELETE RESTRICT,\n"
    "            FOREIGN KEY (tenant_id, successor_engram_id) REFERENCES engrams(tenant_id, "
    "engram_id) ON DELETE RESTRICT\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_revisions (\n"
    "            engram_id UUID NOT NULL REFERENCES engrams(engram_id) ON DELETE RESTRICT,\n"
    "            revision INTEGER NOT NULL CHECK (revision >= 1),\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            kind TEXT NOT NULL CHECK (kind IN "
    "('topology','runbook','entity','doctrine','summary','retrieval_index')),\n"
    "            markdown TEXT NOT NULL,\n"
    "            content_hash TEXT NOT NULL,\n"
    "            source_hash TEXT NOT NULL,\n"
    "            lifecycle TEXT NOT NULL CHECK (lifecycle IN "
    "('draft','active','superseded','archived','rejected')),\n"
    "            eligibility TEXT NOT NULL CHECK (eligibility IN "
    "('review_required','provisional','blocked')),\n"
    "            submitted_confidence DOUBLE PRECISION NOT NULL CHECK (submitted_confidence >= 0 AND "
    "submitted_confidence <= 1),\n"
    "            confidence DOUBLE PRECISION NOT NULL CHECK (confidence >= 0 AND confidence <= 1),\n"
    "            cap_policy_version TEXT NOT NULL,\n"
    "            scope_path LTREE NULL,\n"
    "            visibility TEXT NOT NULL CHECK (visibility IN ('private','tenant','public')),\n"
    "            source_visibility TEXT NOT NULL CHECK (source_visibility IN ('user','tenant')),\n"
    "            redaction_status TEXT NOT NULL CHECK (redaction_status IN ('not_redacted')),\n"
    "            source_type TEXT NOT NULL CHECK (source_type IN ('manual')),\n"
    "            reviewer_state TEXT NOT NULL CHECK (reviewer_state IN ('not_required','pending')),\n"
    "            cache_key TEXT NOT NULL,\n"
    "            cache_scope_mode TEXT NOT NULL CHECK (cache_scope_mode IN ('tenant','exact')),\n"
    "            cache_scope_path LTREE NULL,\n"
    "            cache_stability TEXT NOT NULL CHECK (cache_stability IN ('source_bound')),\n"
    "            provenance JSONB NOT NULL,\n"
    "            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (engram_id, revision),\n"
    "            UNIQUE (tenant_id, engram_id, revision),\n"
    "            FOREIGN KEY (tenant_id, engram_id) REFERENCES engrams(tenant_id, engram_id) ON "
    "DELETE RESTRICT\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_links (\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL,\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            cell_id TEXT NOT NULL,\n"
    "            PRIMARY KEY (engram_id, revision, cell_id),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, "
    "engram_id, revision) ON DELETE RESTRICT,\n"
    "            FOREIGN KEY (tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_evidence (\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL,\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),\n"
    "            reference_json JSONB NOT NULL,\n"
    "            PRIMARY KEY (engram_id, revision, ordinal),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, "
    "engram_id, revision) ON DELETE CASCADE\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_dependencies (\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL CHECK (revision >= 1),\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            project_id TEXT NOT NULL,\n"
    "            dependency_kind TEXT NOT NULL CHECK (dependency_kind IN "
    "('brain_cell','cell_edge_revision')),\n"
    "            dependency_id TEXT NOT NULL,\n"
    "            source_id TEXT NULL,\n"
    "            source_revision_id TEXT NULL,\n"
    "            source_content_hash TEXT NULL,\n"
    "            source_manifest_hash TEXT NULL,\n"
    "            edge_revision_id TEXT NULL,\n"
    "            content_hash TEXT NULL,\n"
    "            source_cell_id TEXT NULL,\n"
    "            target_cell_id TEXT NULL,\n"
    "            PRIMARY KEY (engram_id, revision, dependency_kind, dependency_id),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, "
    "engram_id, revision) ON DELETE RESTRICT,\n"
    "            FOREIGN KEY (tenant_id, project_id, engram_id) REFERENCES engrams(tenant_id, "
    "project_id, engram_id) ON DELETE RESTRICT,\n"
    "            CHECK (\n"
    "                (dependency_kind = 'brain_cell' AND source_id IS NOT NULL AND source_revision_id "
    "IS NOT NULL AND source_content_hash IS NOT NULL AND source_manifest_hash IS NOT NULL AND "
    "edge_revision_id IS NULL AND content_hash IS NULL AND source_cell_id IS NULL AND target_cell_id "
    "IS NULL)\n"
    "                OR (dependency_kind = 'cell_edge_revision' AND source_id IS NULL AND "
    "source_revision_id IS NULL AND source_content_hash IS NULL AND source_manifest_hash IS NULL AND "
    "edge_revision_id IS NOT NULL AND content_hash IS NOT NULL AND source_cell_id IS NOT NULL AND "
    "target_cell_id IS NOT NULL)\n"
    "            )\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_edge_subject_receipts (\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL CHECK (revision >= 1),\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            edge_id UUID NOT NULL,\n"
    "            receipt_json JSONB NOT NULL,\n"
    "            PRIMARY KEY (engram_id, revision, edge_id),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, "
    "engram_id, revision) ON DELETE CASCADE\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_replays (\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            owner_user_id TEXT NOT NULL DEFAULT '',\n"
    "            project_id TEXT NOT NULL DEFAULT '',\n"
    "            operation_id UUID NOT NULL,\n"
    "            request_digest TEXT NOT NULL,\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL,\n"
    "            PRIMARY KEY (tenant_id, owner_user_id, project_id, operation_id),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, "
    "engram_id, revision) ON DELETE RESTRICT\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_operations (\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            owner_kind TEXT NOT NULL CHECK (owner_kind IN ('user','project','tenant')),\n"
    "            owner_id TEXT NOT NULL CHECK (length(btrim(owner_id)) > 0),\n"
    "            owner_user_id TEXT NULL,\n"
    "            producer_project_id TEXT NOT NULL,\n"
    "            operation_id UUID NOT NULL,\n"
    "            operation_kind TEXT NOT NULL CHECK (operation_kind IN "
    "('curate','propose','archive','reject','supersede','service_consolidation')),\n"
    "            request_digest TEXT NOT NULL,\n"
    "            input_digest_version INTEGER NULL CHECK (input_digest_version IS NULL OR "
    "input_digest_version = 2),\n"
    "            selection_digest TEXT NULL CHECK (selection_digest IS NULL OR selection_digest ~ "
    "'^[0-9a-f]{64}$'),\n"
    "            actor_audit_kind TEXT NULL CHECK (actor_audit_kind IS NULL OR actor_audit_kind IN "
    "('user','service')),\n"
    "            actor_audit_id TEXT NULL,\n"
    "            attempt_count INTEGER NOT NULL DEFAULT 1 CHECK (attempt_count >= 1),\n"
    "            first_attempt_at TIMESTAMPTZ NULL,\n"
    "            last_attempt_at TIMESTAMPTZ NULL,\n"
    "            status TEXT NULL CHECK (status IS NULL OR status IN "
    "('running','committed','no_change','retryable_failure','rejected','interrupted')),\n"
    "            failure_code TEXT NULL CHECK (failure_code IS NULL OR failure_code IN "
    "('no_eligible_sources','no_change','capture_unavailable','provider_failed','commit_conflict','usage_invalid','budget_exceeded','invalid_output','source_stale')),\n"
    "            engram_id UUID NULL,\n"
    "            outcome_revision INTEGER NULL CHECK (outcome_revision IS NULL OR outcome_revision >= "
    "1),\n"
    "            output_digest TEXT NULL CHECK (output_digest IS NULL OR output_digest ~ "
    "'^[0-9a-f]{64}$'),\n"
    "            PRIMARY KEY (tenant_id, owner_kind, owner_id, operation_id),\n"
    "            CHECK (\n"
    "                (owner_kind = 'user' AND owner_id = owner_user_id)\n"
    "                OR (owner_kind = 'project' AND owner_id = producer_project_id AND owner_user_id "
    "IS NULL)\n"
    "                OR (owner_kind = 'tenant' AND owner_id = tenant_id AND owner_user_id IS NULL)\n"
    "            ),\n"
    "            CHECK (\n"
    "                operation_kind != 'service_consolidation'\n"
    "                OR (\n"
    "                    input_digest_version = 2\n"
    "                    AND selection_digest IS NOT NULL\n"
    "                    AND actor_audit_kind IS NOT NULL\n"
    "                    AND actor_audit_id IS NOT NULL\n"
    "                    AND first_attempt_at IS NOT NULL\n"
    "                    AND last_attempt_at IS NOT NULL\n"
    "                    AND status IS NOT NULL\n"
    "                )\n"
    "            ),\n"
    "            CHECK (\n"
    "                operation_kind != 'service_consolidation'\n"
    "                OR (\n"
    "                    (status = 'committed' AND engram_id IS NOT NULL AND outcome_revision IS NOT "
    "NULL AND output_digest IS NOT NULL AND failure_code IS NULL)\n"
    "                    OR (status IN ('no_change','retryable_failure','rejected') AND engram_id IS "
    "NULL AND outcome_revision IS NULL AND output_digest IS NULL AND failure_code IS NOT NULL)\n"
    "                    OR (status IN ('running','interrupted') AND engram_id IS NULL AND "
    "outcome_revision IS NULL AND output_digest IS NULL AND failure_code IS NULL)\n"
    "                )\n"
    "            ),\n"
    "            CHECK (\n"
    "                operation_kind = 'service_consolidation'\n"
    "                OR (\n"
    "                    engram_id IS NOT NULL AND outcome_revision IS NOT NULL\n"
    "                    AND input_digest_version IS NULL AND selection_digest IS NULL\n"
    "                    AND actor_audit_kind IS NULL AND actor_audit_id IS NULL\n"
    "                    AND first_attempt_at IS NULL AND last_attempt_at IS NULL\n"
    "                    AND status IS NULL AND failure_code IS NULL AND output_digest IS NULL\n"
    "                )\n"
    "            )\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS tenant_engram_authority (\n"
    "            tenant_id TEXT NOT NULL PRIMARY KEY,\n"
    "            publisher_project_id TEXT NOT NULL,\n"
    "            revision BIGINT NOT NULL CHECK (revision >= 1),\n"
    "            state TEXT NOT NULL CHECK (state IN ('active','revoked')),\n"
    "            updated_by_user_id TEXT NOT NULL,\n"
    "            updated_by_project_id TEXT NOT NULL,\n"
    "            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_source_grants (\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            audience_kind TEXT NOT NULL CHECK (audience_kind IN ('project','tenant')),\n"
    "            audience_id TEXT NOT NULL,\n"
    "            source_kind TEXT NOT NULL CHECK (source_kind IN "
    "('cell_source','cell_edge_revision')),\n"
    "            source_id UUID NOT NULL,\n"
    "            source_revision_id UUID NOT NULL,\n"
    "            grant_id UUID NOT NULL,\n"
    "            current_revision BIGINT NOT NULL CHECK (current_revision >= 1),\n"
    "            state TEXT NOT NULL CHECK (state IN ('active','revoked')),\n"
    "            source_hash TEXT NOT NULL,\n"
    "            source_pins_json JSONB NOT NULL,\n"
    "            tenant_authority_revision BIGINT,\n"
    "            updated_by_user_id TEXT NOT NULL,\n"
    "            updated_by_project_id TEXT NOT NULL,\n"
    "            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, audience_kind, audience_id, source_kind, source_id, "
    "source_revision_id)\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_source_grant_revisions (\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            grant_id UUID NOT NULL,\n"
    "            revision BIGINT NOT NULL CHECK (revision >= 1),\n"
    "            state TEXT NOT NULL CHECK (state IN ('active','revoked')),\n"
    "            source_hash TEXT NOT NULL,\n"
    "            source_pins_json JSONB NOT NULL,\n"
    "            tenant_authority_revision BIGINT,\n"
    "            updated_by_user_id TEXT NOT NULL,\n"
    "            updated_by_project_id TEXT NOT NULL,\n"
    "            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),\n"
    "            PRIMARY KEY (tenant_id, grant_id, revision)\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_view_indexes (\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL CHECK (revision >= 1),\n"
    "            source_hash TEXT NOT NULL,\n"
    "            parent_content_hash TEXT NOT NULL,\n"
    "            content_hash TEXT NOT NULL,\n"
    "            prompt_cache_metadata_json JSONB NOT NULL,\n"
    "            lines_json JSONB NOT NULL,\n"
    "            references_json JSONB NOT NULL,\n"
    "            token_estimate INTEGER NOT NULL CHECK (token_estimate >= 0 AND token_estimate <= "
    "100000),\n"
    "            token_reduction_percent INTEGER NOT NULL CHECK (token_reduction_percent >= 0 AND "
    "token_reduction_percent <= 100),\n"
    "            codec_decision TEXT NOT NULL,\n"
    "            status TEXT NOT NULL CHECK (status IN "
    "('generated','fidelity_failed','fallback_used','regenerated')),\n"
    "            pin_state TEXT NOT NULL CHECK (pin_state IN "
    "('pin_set','pin_degraded','pin_stale','pin_refreshed')),\n"
    "            PRIMARY KEY (tenant_id, engram_id, revision),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, "
    "engram_id, revision) ON DELETE CASCADE\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_view_generation_outcomes (\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL CHECK (revision >= 1),\n"
    "            source_hash TEXT NOT NULL,\n"
    "            parent_content_hash TEXT NOT NULL,\n"
    "            status TEXT NOT NULL CHECK (status IN "
    "('generated','fidelity_failed','fallback_used','regenerated')),\n"
    "            pin_state TEXT NOT NULL CHECK (pin_state IN "
    "('pin_set','pin_degraded','pin_stale','pin_refreshed')),\n"
    "            PRIMARY KEY (tenant_id, engram_id, revision, source_hash, parent_content_hash),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, "
    "engram_id, revision) ON DELETE CASCADE\n"
    "        )\n"
    "        ",
    "\n"
    "        CREATE TABLE IF NOT EXISTS engram_view_sections (\n"
    "            tenant_id TEXT NOT NULL,\n"
    "            engram_id UUID NOT NULL,\n"
    "            revision INTEGER NOT NULL CHECK (revision >= 1),\n"
    "            ordinal INTEGER NOT NULL CHECK (ordinal >= 0 AND ordinal < 16),\n"
    "            codec TEXT NOT NULL,\n"
    "            payload TEXT NOT NULL,\n"
    "            content_hash TEXT NOT NULL,\n"
    "            token_count INTEGER NOT NULL CHECK (token_count >= 0 AND token_count <= 100000),\n"
    "            source_rows INTEGER NOT NULL CHECK (source_rows >= 0 AND source_rows <= 128),\n"
    "            PRIMARY KEY (tenant_id, engram_id, revision, ordinal),\n"
    "            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES "
    "engram_view_indexes(tenant_id, engram_id, revision) ON DELETE CASCADE\n"
    "        )\n"
    "        ",
    "CREATE INDEX IF NOT EXISTS idx_engrams_tenant_current ON engrams (tenant_id, lifecycle, "
    "eligibility)",
    "CREATE INDEX IF NOT EXISTS idx_engram_source_grants_selection ON engram_source_grants "
    "(tenant_id, audience_kind, audience_id, state)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_engrams_active_content_identity ON engrams (tenant_id, "
    "owner_kind, owner_id, (CASE WHEN owner_kind = 'user' THEN project_id ELSE '' END), "
    "active_content_hash) WHERE lifecycle = 'active'",
    "CREATE INDEX IF NOT EXISTS idx_engram_links_cell ON engram_links (tenant_id, cell_id)",
    "CREATE INDEX IF NOT EXISTS idx_engram_dependencies_cell_reverse ON engram_dependencies "
    "(tenant_id, project_id, dependency_kind, dependency_id, source_revision_id, source_content_hash, "
    "source_manifest_hash, engram_id, revision)",
    "CREATE INDEX IF NOT EXISTS idx_engram_dependencies_edge_reverse ON engram_dependencies "
    "(tenant_id, project_id, dependency_kind, dependency_id, edge_revision_id, content_hash, "
    "source_cell_id, target_cell_id, engram_id, revision)",
    "CREATE INDEX IF NOT EXISTS idx_engram_dependencies_source ON engram_dependencies (tenant_id, "
    "source_id, source_revision_id)",
    "CREATE INDEX IF NOT EXISTS idx_engram_view_indexes_parent ON engram_view_indexes (tenant_id, "
    "engram_id, revision, source_hash, parent_content_hash)",
    "CREATE INDEX IF NOT EXISTS idx_engram_view_generation_outcomes_parent ON "
    "engram_view_generation_outcomes (tenant_id, engram_id, revision, source_hash, "
    "parent_content_hash)",
    "\n"
    "        DO $$\n"
    "        BEGIN\n"
    "            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN\n"
    "                CREATE ROLE brain_app NOLOGIN;\n"
    "            END IF;\n"
    "            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_admin') THEN\n"
    "                CREATE ROLE brain_admin NOLOGIN BYPASSRLS;\n"
    "            END IF;\n"
    "        END\n"
    "        $$;\n"
    "        ",
    "\n"
    "        DO $$\n"
    "        BEGIN\n"
    "            IF current_user <> 'brain_app' THEN\n"
    "                EXECUTE format('GRANT brain_app TO %I', current_user);\n"
    "            END IF;\n"
    "            EXECUTE format('GRANT USAGE ON SCHEMA %I TO brain_app', current_schema());\n"
    "            EXECUTE format('GRANT USAGE ON SCHEMA public TO brain_app');\n"
    "        END\n"
    "        $$;\n"
    "        ",
    "ALTER TABLE IF EXISTS cells ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cells FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cells_tenant_isolation ON cells;",
    "DROP POLICY IF EXISTS cells_tenant_isolation_select ON cells;",
    "DROP POLICY IF EXISTS cells_source_purge_select ON cells;",
    "DROP POLICY IF EXISTS cells_tenant_isolation_insert ON cells;",
    "DROP POLICY IF EXISTS cells_tenant_isolation_update ON cells;",
    "DROP POLICY IF EXISTS cells_tenant_isolation_delete ON cells;",
    "CREATE POLICY cells_tenant_isolation_select ON cells\n"
    "FOR SELECT\n"
    "USING (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*'\n"
    "    OR user_id = current_setting('app.current_user', true)\n"
    "    OR visibility IN ('tenant', 'public')) AND ((\n"
    "        (\n"
    "            source_id IS NULL\n"
    "            AND source_revision_id IS NULL\n"
    "            AND source_record_key IS NULL\n"
    "            AND NOT EXISTS (\n"
    "                SELECT 1 FROM graph_enrichment_batch_cells AS graph_cell\n"
    "                WHERE graph_cell.tenant_id = cells.tenant_id\n"
    "                  AND graph_cell.cell_id = cells.id\n"
    "            )\n"
    "        )\n"
    "        OR EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS current_source\n"
    "            JOIN cell_source_revision_cells AS current_manifest\n"
    "                ON current_manifest.tenant_id = current_source.tenant_id\n"
    "                AND current_manifest.source_id = current_source.source_id\n"
    "                AND current_manifest.revision_id = current_source.current_revision_id\n"
    "                AND current_manifest.cell_id = cells.id\n"
    "                AND current_manifest.record_key = cells.source_record_key\n"
    "                AND current_manifest.content_hash = cells.content_hash\n"
    "            WHERE current_source.tenant_id = cells.tenant_id\n"
    "                AND current_source.source_id = cells.source_id\n"
    "                AND current_source.state = 'active'\n"
    "                AND current_source.current_revision_id = cells.source_revision_id\n"
    "        )\n"
    "    )));",
    "CREATE POLICY cells_source_purge_select ON cells\n"
    "FOR SELECT\n"
    "USING ((current_setting('app.source_purge_authorized', true) = 'allow') AND ((tenant_id = "
    "current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*'\n"
    "    OR user_id = current_setting('app.current_user', true)\n"
    "    OR visibility IN ('tenant', 'public')));",
    "CREATE POLICY cells_tenant_isolation_insert ON cells\n"
    "FOR INSERT\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*'\n"
    "    OR user_id = current_setting('app.current_user', true)));",
    "CREATE POLICY cells_tenant_isolation_update ON cells\n"
    "FOR UPDATE\n"
    "USING (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*'\n"
    "    OR user_id = current_setting('app.current_user', true)\n"
    "    OR visibility IN ('tenant', 'public')) AND ((\n"
    "        (\n"
    "            source_id IS NULL\n"
    "            AND source_revision_id IS NULL\n"
    "            AND source_record_key IS NULL\n"
    "            AND NOT EXISTS (\n"
    "                SELECT 1 FROM graph_enrichment_batch_cells AS graph_cell\n"
    "                WHERE graph_cell.tenant_id = cells.tenant_id\n"
    "                  AND graph_cell.cell_id = cells.id\n"
    "            )\n"
    "        )\n"
    "        OR EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS current_source\n"
    "            JOIN cell_source_revision_cells AS current_manifest\n"
    "                ON current_manifest.tenant_id = current_source.tenant_id\n"
    "                AND current_manifest.source_id = current_source.source_id\n"
    "                AND current_manifest.revision_id = current_source.current_revision_id\n"
    "                AND current_manifest.cell_id = cells.id\n"
    "                AND current_manifest.record_key = cells.source_record_key\n"
    "                AND current_manifest.content_hash = cells.content_hash\n"
    "            WHERE current_source.tenant_id = cells.tenant_id\n"
    "                AND current_source.source_id = cells.source_id\n"
    "                AND current_source.state = 'active'\n"
    "                AND current_source.current_revision_id = cells.source_revision_id\n"
    "        )\n"
    "    )))\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*'\n"
    "    OR user_id = current_setting('app.current_user', true)) AND ((\n"
    "        (\n"
    "            source_id IS NULL\n"
    "            AND source_revision_id IS NULL\n"
    "            AND source_record_key IS NULL\n"
    "            AND NOT EXISTS (\n"
    "                SELECT 1 FROM graph_enrichment_batch_cells AS graph_cell\n"
    "                WHERE graph_cell.tenant_id = cells.tenant_id\n"
    "                  AND graph_cell.cell_id = cells.id\n"
    "            )\n"
    "        )\n"
    "        OR EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS current_source\n"
    "            JOIN cell_source_revision_cells AS current_manifest\n"
    "                ON current_manifest.tenant_id = current_source.tenant_id\n"
    "                AND current_manifest.source_id = current_source.source_id\n"
    "                AND current_manifest.revision_id = current_source.current_revision_id\n"
    "                AND current_manifest.cell_id = cells.id\n"
    "                AND current_manifest.record_key = cells.source_record_key\n"
    "                AND current_manifest.content_hash = cells.content_hash\n"
    "            WHERE current_source.tenant_id = cells.tenant_id\n"
    "                AND current_source.source_id = cells.source_id\n"
    "                AND current_source.state = 'active'\n"
    "                AND current_source.current_revision_id = cells.source_revision_id\n"
    "        )\n"
    "    )));",
    "CREATE POLICY cells_tenant_isolation_delete ON cells\n"
    "FOR DELETE\n"
    "USING (((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL) OR "
    "current_setting('app.source_purge_authorized', true) = 'allow') AND ((tenant_id = "
    "current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*'\n"
    "    OR user_id = current_setting('app.current_user', true)));",
    "\n"
    "        DO $$\n"
    "        BEGIN\n"
    "            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN\n"
    "                REVOKE UPDATE ON cells FROM brain_app;\n"
    "                GRANT SELECT, INSERT, DELETE ON cells TO brain_app;\n"
    "                GRANT UPDATE (\n"
    "        cell_kind,\n"
    "        source_type,\n"
    "        source_ref,\n"
    "        title,\n"
    "        content,\n"
    "        struct_data,\n"
    "        keywords_text,\n"
    "        content_hash,\n"
    "        scope_path,\n"
    "        embedding,\n"
    "        updated_at,\n"
    "        confidence,\n"
    "        visibility,\n"
    "        source_id,\n"
    "        source_revision_id,\n"
    "        source_record_key\n"
    "    ) ON cells TO brain_app;\n"
    "            END IF;\n"
    "        END\n"
    "        $$;\n"
    "        ",
    "GRANT ALL ON cells TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_sources ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_sources FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_sources_tenant_isolation_delete ON cell_sources;",
    "DROP POLICY IF EXISTS cell_sources_tenant_isolation_insert ON cell_sources;",
    "DROP POLICY IF EXISTS cell_sources_tenant_isolation_select ON cell_sources;",
    "DROP POLICY IF EXISTS cell_sources_tenant_isolation_update ON cell_sources;",
    "CREATE POLICY cell_sources_tenant_isolation_delete ON cell_sources\n"
    "FOR DELETE\n"
    "USING (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*' OR user_id IS NULL OR user_id = "
    "current_setting('app.current_user', true)));\n"
    "CREATE POLICY cell_sources_tenant_isolation_insert ON cell_sources\n"
    "FOR INSERT\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*' OR user_id IS NULL OR user_id = "
    "current_setting('app.current_user', true)));\n"
    "CREATE POLICY cell_sources_tenant_isolation_select ON cell_sources\n"
    "FOR SELECT\n"
    "USING (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*' OR visibility = 'tenant' OR user_id = "
    "current_setting('app.current_user', true)));\n"
    "CREATE POLICY cell_sources_tenant_isolation_update ON cell_sources\n"
    "FOR UPDATE\n"
    "USING (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*' OR user_id IS NULL OR user_id = "
    "current_setting('app.current_user', true)))\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant', true)\n"
    "     OR current_setting('app.current_tenant', true) = '*')) AND "
    "(current_setting('app.current_user', true) = '*' OR user_id IS NULL OR user_id = "
    "current_setting('app.current_user', true)));",
    "REVOKE ALL ON cell_sources FROM brain_app;",
    "GRANT INSERT, SELECT ON cell_sources TO brain_app;",
    "REVOKE ALL ON cell_sources FROM brain_admin;",
    "GRANT SELECT ON cell_sources TO brain_admin;",
    "GRANT UPDATE (\n"
    "        state,\n"
    "        current_revision_id,\n"
    "        revision_number,\n"
    "        visibility,\n"
    "        deleted_at,\n"
    "        purged_at,\n"
    "        updated_at\n"
    "    ) ON cell_sources TO brain_app;",
    "ALTER TABLE IF EXISTS cell_source_revisions ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_source_revisions FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_source_revisions_purge_delete_guard ON cell_source_revisions;",
    "DROP POLICY IF EXISTS cell_source_revisions_tenant_isolation_delete ON cell_source_revisions;",
    "DROP POLICY IF EXISTS cell_source_revisions_tenant_isolation_insert ON cell_source_revisions;",
    "DROP POLICY IF EXISTS cell_source_revisions_tenant_isolation_select ON cell_source_revisions;",
    "CREATE POLICY cell_source_revisions_purge_delete_guard ON cell_source_revisions\n"
    "AS RESTRICTIVE\n"
    "FOR DELETE\n"
    "USING (current_setting('app.source_purge_authorized', true) = 'allow');\n"
    "CREATE POLICY cell_source_revisions_tenant_isolation_delete ON cell_source_revisions\n"
    "FOR DELETE\n"
    "USING (\n"
    "        EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS source\n"
    "            WHERE source.tenant_id = cell_source_revisions.tenant_id\n"
    "              AND source.source_id = cell_source_revisions.source_id\n"
    "              AND (\n"
    "                  current_setting('app.current_user', true) = '*'\n"
    "                  OR source.user_id IS NULL OR source.user_id = "
    "current_setting('app.current_user', true)\n"
    "              )\n"
    "        )\n"
    "    );\n"
    "CREATE POLICY cell_source_revisions_tenant_isolation_insert ON cell_source_revisions\n"
    "FOR INSERT\n"
    "WITH CHECK (\n"
    "        EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS source\n"
    "            WHERE source.tenant_id = cell_source_revisions.tenant_id\n"
    "              AND source.source_id = cell_source_revisions.source_id\n"
    "              AND (\n"
    "                  current_setting('app.current_user', true) = '*'\n"
    "                  OR source.user_id IS NULL OR source.user_id = "
    "current_setting('app.current_user', true)\n"
    "              )\n"
    "        )\n"
    "    );\n"
    "CREATE POLICY cell_source_revisions_tenant_isolation_select ON cell_source_revisions\n"
    "FOR SELECT\n"
    "USING (\n"
    "        EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS source\n"
    "            WHERE source.tenant_id = cell_source_revisions.tenant_id\n"
    "              AND source.source_id = cell_source_revisions.source_id\n"
    "              AND (\n"
    "                  current_setting('app.current_user', true) = '*'\n"
    "                  OR source.visibility = 'tenant' OR source.user_id = "
    "current_setting('app.current_user', true)\n"
    "              )\n"
    "        )\n"
    "    );",
    "REVOKE ALL ON cell_source_revisions FROM brain_app;",
    "GRANT DELETE, INSERT, SELECT ON cell_source_revisions TO brain_app;",
    "REVOKE ALL ON cell_source_revisions FROM brain_admin;",
    "GRANT SELECT ON cell_source_revisions TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_source_revision_cells ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_source_revision_cells FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_source_revision_cells_purge_delete_guard ON "
    "cell_source_revision_cells;",
    "DROP POLICY IF EXISTS cell_source_revision_cells_tenant_isolation_delete ON "
    "cell_source_revision_cells;",
    "DROP POLICY IF EXISTS cell_source_revision_cells_tenant_isolation_insert ON "
    "cell_source_revision_cells;",
    "DROP POLICY IF EXISTS cell_source_revision_cells_tenant_isolation_select ON "
    "cell_source_revision_cells;",
    "CREATE POLICY cell_source_revision_cells_purge_delete_guard ON cell_source_revision_cells\n"
    "AS RESTRICTIVE\n"
    "FOR DELETE\n"
    "USING (current_setting('app.source_purge_authorized', true) = 'allow');\n"
    "CREATE POLICY cell_source_revision_cells_tenant_isolation_delete ON cell_source_revision_cells\n"
    "FOR DELETE\n"
    "USING (\n"
    "        EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS source\n"
    "            WHERE source.tenant_id = cell_source_revision_cells.tenant_id\n"
    "              AND source.source_id = cell_source_revision_cells.source_id\n"
    "              AND (\n"
    "                  current_setting('app.current_user', true) = '*'\n"
    "                  OR source.user_id IS NULL OR source.user_id = "
    "current_setting('app.current_user', true)\n"
    "              )\n"
    "        )\n"
    "    );\n"
    "CREATE POLICY cell_source_revision_cells_tenant_isolation_insert ON cell_source_revision_cells\n"
    "FOR INSERT\n"
    "WITH CHECK (\n"
    "        EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS source\n"
    "            WHERE source.tenant_id = cell_source_revision_cells.tenant_id\n"
    "              AND source.source_id = cell_source_revision_cells.source_id\n"
    "              AND (\n"
    "                  current_setting('app.current_user', true) = '*'\n"
    "                  OR source.user_id IS NULL OR source.user_id = "
    "current_setting('app.current_user', true)\n"
    "              )\n"
    "        )\n"
    "    );\n"
    "CREATE POLICY cell_source_revision_cells_tenant_isolation_select ON cell_source_revision_cells\n"
    "FOR SELECT\n"
    "USING (\n"
    "        EXISTS (\n"
    "            SELECT 1\n"
    "            FROM cell_sources AS source\n"
    "            WHERE source.tenant_id = cell_source_revision_cells.tenant_id\n"
    "              AND source.source_id = cell_source_revision_cells.source_id\n"
    "              AND (\n"
    "                  current_setting('app.current_user', true) = '*'\n"
    "                  OR source.visibility = 'tenant' OR source.user_id = "
    "current_setting('app.current_user', true)\n"
    "              )\n"
    "        )\n"
    "    );",
    "REVOKE ALL ON cell_source_revision_cells FROM brain_app;",
    "GRANT DELETE, INSERT, SELECT ON cell_source_revision_cells TO brain_app;",
    "REVOKE ALL ON cell_source_revision_cells FROM brain_admin;",
    "GRANT SELECT ON cell_source_revision_cells TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_edges ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_edges FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_edges_tenant_isolation ON cell_edges;",
    "CREATE POLICY cell_edges_tenant_isolation ON cell_edges USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON cell_edges TO brain_app;",
    "GRANT ALL ON cell_edges TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_edge_revisions ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_edge_revisions FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_edge_revisions_tenant_isolation ON cell_edge_revisions;",
    "CREATE POLICY cell_edge_revisions_tenant_isolation ON cell_edge_revisions USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON cell_edge_revisions TO brain_app;",
    "GRANT ALL ON cell_edge_revisions TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_edge_commands ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_edge_commands FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_edge_commands_tenant_isolation ON cell_edge_commands;",
    "CREATE POLICY cell_edge_commands_tenant_isolation ON cell_edge_commands USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON cell_edge_commands TO brain_app;",
    "GRANT ALL ON cell_edge_commands TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_edge_ingestions ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_edge_ingestions FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_edge_ingestions_tenant_isolation ON cell_edge_ingestions;",
    "CREATE POLICY cell_edge_ingestions_tenant_isolation ON cell_edge_ingestions USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON cell_edge_ingestions TO brain_app;",
    "GRANT ALL ON cell_edge_ingestions TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_aliases ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_aliases FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_aliases_tenant_isolation ON cell_aliases;",
    "CREATE POLICY cell_aliases_tenant_isolation ON cell_aliases USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON cell_aliases TO brain_app;",
    "GRANT ALL ON cell_aliases TO brain_admin;",
    "ALTER TABLE IF EXISTS conversation_records ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS conversation_records FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS conversation_records_tenant_isolation ON conversation_records;",
    "CREATE POLICY conversation_records_tenant_isolation ON conversation_records USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON conversation_records TO brain_app;",
    "GRANT ALL ON conversation_records TO brain_admin;",
    "ALTER TABLE IF EXISTS execution_traces ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS execution_traces FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS execution_traces_tenant_isolation ON execution_traces;",
    "CREATE POLICY execution_traces_tenant_isolation ON execution_traces USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON execution_traces TO brain_app;",
    "GRANT ALL ON execution_traces TO brain_admin;",
    "ALTER TABLE IF EXISTS outcome_observations ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS outcome_observations FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS outcome_observations_tenant_isolation ON outcome_observations;",
    "CREATE POLICY outcome_observations_tenant_isolation ON outcome_observations USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON outcome_observations TO brain_app;",
    "GRANT ALL ON outcome_observations TO brain_admin;",
    "ALTER TABLE IF EXISTS outcome_synapse_effects ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS outcome_synapse_effects FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS outcome_synapse_effects_tenant_isolation ON outcome_synapse_effects;",
    "CREATE POLICY outcome_synapse_effects_tenant_isolation ON outcome_synapse_effects USING "
    "(tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*') WITH CHECK (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON outcome_synapse_effects TO brain_app;",
    "GRANT ALL ON outcome_synapse_effects TO brain_admin;",
    "ALTER TABLE IF EXISTS execution_trace_artifacts ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS execution_trace_artifacts FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS execution_trace_artifacts_tenant_isolation ON execution_trace_artifacts;",
    "CREATE POLICY execution_trace_artifacts_tenant_isolation ON execution_trace_artifacts USING "
    "(tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*') WITH CHECK (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON execution_trace_artifacts TO brain_app;",
    "GRANT ALL ON execution_trace_artifacts TO brain_admin;",
    "ALTER TABLE IF EXISTS blackboard ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS blackboard FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS blackboard_tenant_isolation ON blackboard;",
    "CREATE POLICY blackboard_tenant_isolation ON blackboard USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON blackboard TO brain_app;",
    "GRANT ALL ON blackboard TO brain_admin;",
    "ALTER TABLE IF EXISTS synapses ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS synapses FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS synapses_tenant_isolation ON synapses;",
    "CREATE POLICY synapses_tenant_isolation ON synapses USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON synapses TO brain_app;",
    "GRANT ALL ON synapses TO brain_admin;",
    "ALTER TABLE IF EXISTS cell_embedding_jobs ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS cell_embedding_jobs FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS cell_embedding_jobs_tenant_isolation ON cell_embedding_jobs;",
    "CREATE POLICY cell_embedding_jobs_tenant_isolation ON cell_embedding_jobs USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON cell_embedding_jobs TO brain_app;",
    "GRANT ALL ON cell_embedding_jobs TO brain_admin;",
    "ALTER TABLE IF EXISTS graph_enrichment_jobs ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS graph_enrichment_jobs FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS graph_enrichment_jobs_purge_delete_guard ON graph_enrichment_jobs;",
    "DROP POLICY IF EXISTS graph_enrichment_jobs_tenant_isolation ON graph_enrichment_jobs;",
    "CREATE POLICY graph_enrichment_jobs_purge_delete_guard ON graph_enrichment_jobs\n"
    "AS RESTRICTIVE\n"
    "FOR DELETE\n"
    "USING ((current_setting('app.source_purge_authorized'::text, true) = 'allow'::text));",
    "CREATE POLICY graph_enrichment_jobs_tenant_isolation ON graph_enrichment_jobs\n"
    "FOR ALL\n"
    "USING (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)))\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)));",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON graph_enrichment_jobs TO brain_app;",
    "GRANT ALL ON graph_enrichment_jobs TO brain_admin;",
    "ALTER TABLE IF EXISTS graph_enrichment_batches ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS graph_enrichment_batches FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS graph_enrichment_batches_purge_delete_guard ON graph_enrichment_batches;",
    "DROP POLICY IF EXISTS graph_enrichment_batches_tenant_isolation ON graph_enrichment_batches;",
    "CREATE POLICY graph_enrichment_batches_purge_delete_guard ON graph_enrichment_batches\n"
    "AS RESTRICTIVE\n"
    "FOR DELETE\n"
    "USING ((current_setting('app.source_purge_authorized'::text, true) = 'allow'::text));",
    "CREATE POLICY graph_enrichment_batches_tenant_isolation ON graph_enrichment_batches\n"
    "FOR ALL\n"
    "USING (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)))\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)));",
    "REVOKE ALL ON graph_enrichment_batches FROM brain_app;",
    "GRANT SELECT, INSERT, DELETE ON graph_enrichment_batches TO brain_app;",
    "REVOKE ALL ON graph_enrichment_batches FROM brain_admin;",
    "GRANT ALL ON graph_enrichment_batches TO brain_admin;",
    "ALTER TABLE IF EXISTS graph_enrichment_batch_cells ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS graph_enrichment_batch_cells FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS graph_enrichment_batch_cells_purge_delete_guard ON "
    "graph_enrichment_batch_cells;",
    "DROP POLICY IF EXISTS graph_enrichment_batch_cells_tenant_isolation ON "
    "graph_enrichment_batch_cells;",
    "CREATE POLICY graph_enrichment_batch_cells_purge_delete_guard ON graph_enrichment_batch_cells\n"
    "AS RESTRICTIVE\n"
    "FOR DELETE\n"
    "USING ((current_setting('app.source_purge_authorized'::text, true) = 'allow'::text));",
    "CREATE POLICY graph_enrichment_batch_cells_tenant_isolation ON graph_enrichment_batch_cells\n"
    "FOR ALL\n"
    "USING (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)))\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)));",
    "REVOKE ALL ON graph_enrichment_batch_cells FROM brain_app;",
    "GRANT SELECT, INSERT, DELETE ON graph_enrichment_batch_cells TO brain_app;",
    "REVOKE ALL ON graph_enrichment_batch_cells FROM brain_admin;",
    "GRANT ALL ON graph_enrichment_batch_cells TO brain_admin;",
    "ALTER TABLE IF EXISTS graph_enrichment_batch_edges ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS graph_enrichment_batch_edges FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS graph_enrichment_batch_edges_purge_delete_guard ON "
    "graph_enrichment_batch_edges;",
    "DROP POLICY IF EXISTS graph_enrichment_batch_edges_tenant_isolation ON "
    "graph_enrichment_batch_edges;",
    "CREATE POLICY graph_enrichment_batch_edges_purge_delete_guard ON graph_enrichment_batch_edges\n"
    "AS RESTRICTIVE\n"
    "FOR DELETE\n"
    "USING ((current_setting('app.source_purge_authorized'::text, true) = 'allow'::text));",
    "CREATE POLICY graph_enrichment_batch_edges_tenant_isolation ON graph_enrichment_batch_edges\n"
    "FOR ALL\n"
    "USING (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)))\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)));",
    "REVOKE ALL ON graph_enrichment_batch_edges FROM brain_app;",
    "GRANT SELECT, INSERT, DELETE ON graph_enrichment_batch_edges TO brain_app;",
    "REVOKE ALL ON graph_enrichment_batch_edges FROM brain_admin;",
    "GRANT ALL ON graph_enrichment_batch_edges TO brain_admin;",
    "ALTER TABLE IF EXISTS graph_enrichment_heads ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS graph_enrichment_heads FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS graph_enrichment_heads_purge_delete_guard ON graph_enrichment_heads;",
    "DROP POLICY IF EXISTS graph_enrichment_heads_tenant_isolation ON graph_enrichment_heads;",
    "CREATE POLICY graph_enrichment_heads_purge_delete_guard ON graph_enrichment_heads\n"
    "AS RESTRICTIVE\n"
    "FOR DELETE\n"
    "USING ((current_setting('app.source_purge_authorized'::text, true) = 'allow'::text));",
    "CREATE POLICY graph_enrichment_heads_tenant_isolation ON graph_enrichment_heads\n"
    "FOR ALL\n"
    "USING (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)))\n"
    "WITH CHECK (((tenant_id = current_setting('app.current_tenant'::text, true)) OR "
    "(current_setting('app.current_tenant'::text, true) = '*'::text)));",
    "REVOKE ALL ON graph_enrichment_heads FROM brain_app;",
    "GRANT SELECT, INSERT, DELETE ON graph_enrichment_heads TO brain_app;",
    "REVOKE ALL ON graph_enrichment_heads FROM brain_admin;",
    "GRANT ALL ON graph_enrichment_heads TO brain_admin;",
    "GRANT UPDATE (batch_id, source_revision_id, updated_at) ON graph_enrichment_heads TO brain_app;",
    "ALTER TABLE IF EXISTS debug_cases ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS debug_cases FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS debug_cases_tenant_isolation ON debug_cases;",
    "CREATE POLICY debug_cases_tenant_isolation ON debug_cases USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON debug_cases TO brain_app;",
    "GRANT ALL ON debug_cases TO brain_admin;",
    "ALTER TABLE IF EXISTS debug_case_occurrences ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS debug_case_occurrences FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS debug_case_occurrences_tenant_isolation ON debug_case_occurrences;",
    "CREATE POLICY debug_case_occurrences_tenant_isolation ON debug_case_occurrences USING (tenant_id "
    "= current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON debug_case_occurrences TO brain_app;",
    "GRANT ALL ON debug_case_occurrences TO brain_admin;",
    "ALTER TABLE IF EXISTS debug_case_recoveries ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS debug_case_recoveries FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS debug_case_recoveries_tenant_isolation ON debug_case_recoveries;",
    "CREATE POLICY debug_case_recoveries_tenant_isolation ON debug_case_recoveries USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON debug_case_recoveries TO brain_app;",
    "GRANT ALL ON debug_case_recoveries TO brain_admin;",
    "ALTER TABLE IF EXISTS debug_case_transitions ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS debug_case_transitions FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS debug_case_transitions_tenant_isolation ON debug_case_transitions;",
    "CREATE POLICY debug_case_transitions_tenant_isolation ON debug_case_transitions USING (tenant_id "
    "= current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON debug_case_transitions TO brain_app;",
    "GRANT ALL ON debug_case_transitions TO brain_admin;",
    "ALTER TABLE IF EXISTS debug_case_mitigations ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS debug_case_mitigations FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS debug_case_mitigations_tenant_isolation ON debug_case_mitigations;",
    "CREATE POLICY debug_case_mitigations_tenant_isolation ON debug_case_mitigations USING (tenant_id "
    "= current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON debug_case_mitigations TO brain_app;",
    "GRANT ALL ON debug_case_mitigations TO brain_admin;",
    "ALTER TABLE IF EXISTS engrams ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engrams FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engrams_tenant_isolation ON engrams;",
    "CREATE POLICY engrams_tenant_isolation ON engrams USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engrams TO brain_app;",
    "GRANT ALL ON engrams TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_revisions ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_revisions FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_revisions_tenant_isolation ON engram_revisions;",
    "CREATE POLICY engram_revisions_tenant_isolation ON engram_revisions USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_revisions TO brain_app;",
    "GRANT ALL ON engram_revisions TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_links ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_links FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_links_tenant_isolation ON engram_links;",
    "CREATE POLICY engram_links_tenant_isolation ON engram_links USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_links TO brain_app;",
    "GRANT ALL ON engram_links TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_evidence ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_evidence FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_evidence_tenant_isolation ON engram_evidence;",
    "CREATE POLICY engram_evidence_tenant_isolation ON engram_evidence USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_evidence TO brain_app;",
    "GRANT ALL ON engram_evidence TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_dependencies ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_dependencies FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_dependencies_tenant_isolation ON engram_dependencies;",
    "CREATE POLICY engram_dependencies_tenant_isolation ON engram_dependencies USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_dependencies TO brain_app;",
    "GRANT ALL ON engram_dependencies TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_edge_subject_receipts ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_edge_subject_receipts FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_edge_subject_receipts_tenant_isolation ON "
    "engram_edge_subject_receipts;",
    "CREATE POLICY engram_edge_subject_receipts_tenant_isolation ON engram_edge_subject_receipts "
    "USING (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*') WITH CHECK (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_edge_subject_receipts TO brain_app;",
    "GRANT ALL ON engram_edge_subject_receipts TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_replays ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_replays FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_replays_tenant_isolation ON engram_replays;",
    "CREATE POLICY engram_replays_tenant_isolation ON engram_replays USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_replays TO brain_app;",
    "GRANT ALL ON engram_replays TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_operations ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_operations FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_operations_tenant_isolation ON engram_operations;",
    "CREATE POLICY engram_operations_tenant_isolation ON engram_operations USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_operations TO brain_app;",
    "GRANT ALL ON engram_operations TO brain_admin;",
    "ALTER TABLE IF EXISTS tenant_engram_authority ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS tenant_engram_authority FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS tenant_engram_authority_tenant_isolation ON tenant_engram_authority;",
    "CREATE POLICY tenant_engram_authority_tenant_isolation ON tenant_engram_authority USING "
    "(tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*') WITH CHECK (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON tenant_engram_authority TO brain_app;",
    "GRANT ALL ON tenant_engram_authority TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_source_grants ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_source_grants FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_source_grants_tenant_isolation ON engram_source_grants;",
    "CREATE POLICY engram_source_grants_tenant_isolation ON engram_source_grants USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_source_grants TO brain_app;",
    "GRANT ALL ON engram_source_grants TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_source_grant_revisions ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_source_grant_revisions FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_source_grant_revisions_tenant_isolation ON "
    "engram_source_grant_revisions;",
    "CREATE POLICY engram_source_grant_revisions_tenant_isolation ON engram_source_grant_revisions "
    "USING (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*') WITH CHECK (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_source_grant_revisions TO brain_app;",
    "GRANT ALL ON engram_source_grant_revisions TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_transitions ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_transitions FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_transitions_tenant_isolation ON engram_transitions;",
    "CREATE POLICY engram_transitions_tenant_isolation ON engram_transitions USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_transitions TO brain_app;",
    "GRANT ALL ON engram_transitions TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_view_indexes ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_view_indexes FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_view_indexes_tenant_isolation ON engram_view_indexes;",
    "CREATE POLICY engram_view_indexes_tenant_isolation ON engram_view_indexes USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_view_indexes TO brain_app;",
    "GRANT ALL ON engram_view_indexes TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_view_generation_outcomes ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_view_generation_outcomes FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_view_generation_outcomes_tenant_isolation ON "
    "engram_view_generation_outcomes;",
    "CREATE POLICY engram_view_generation_outcomes_tenant_isolation ON "
    "engram_view_generation_outcomes USING (tenant_id = current_setting('app.current_tenant', true) "
    "OR current_setting('app.current_tenant', true) = '*') WITH CHECK (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_view_generation_outcomes TO brain_app;",
    "GRANT ALL ON engram_view_generation_outcomes TO brain_admin;",
    "ALTER TABLE IF EXISTS engram_view_sections ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE IF EXISTS engram_view_sections FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS engram_view_sections_tenant_isolation ON engram_view_sections;",
    "CREATE POLICY engram_view_sections_tenant_isolation ON engram_view_sections USING (tenant_id = "
    "current_setting('app.current_tenant', true) OR current_setting('app.current_tenant', true) = "
    "'*') WITH CHECK (tenant_id = current_setting('app.current_tenant', true) OR "
    "current_setting('app.current_tenant', true) = '*');",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON engram_view_sections TO brain_app;",
    "GRANT ALL ON engram_view_sections TO brain_admin;",
)


def upgrade() -> None:
    vector_dimension = int(get_env("PGVECTOR_DIM") or _FROZEN_VECTOR_DIMENSION)
    if vector_dimension != _FROZEN_VECTOR_DIMENSION:
        raise RuntimeError(
            f"PostgreSQL v1 canonical migration requires PGVECTOR_DIM={_FROZEN_VECTOR_DIMENSION}"
        )
    for statement in _FROZEN_CATALOG_SQL:
        op.execute(statement)
