"""Private cells catalog DDL owner."""

from __future__ import annotations


def cells_catalog_statements(vector_dim: int) -> tuple[str, ...]:
    return (
        """
        CREATE TABLE IF NOT EXISTS cells (
            id              TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            user_id         TEXT NULL,
            cell_kind       TEXT NOT NULL CHECK (cell_kind IN (
                'chunk','concept','fact','preference','config','document',
                'documentation','entity','summary'
            )),

            source_type     TEXT NULL CHECK (
                source_type IS NULL OR (length(source_type) BETWEEN 1 AND 128)
            ),
            source_ref      TEXT NULL,
            source_id          TEXT NULL,
            source_revision_id UUID NULL,
            source_record_key  TEXT NULL,
            title              TEXT NULL,
            content         TEXT NOT NULL,
            struct_data     JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(struct_data) = 'object'),
            keywords_text   TEXT NULL,

            content_hash    TEXT NOT NULL,
            scope_path      LTREE NULL,

            search_vector   TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', content)) STORED,
            keywords_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', COALESCE(keywords_text, ''))) STORED,
            embedding       VECTOR(%d) NULL,

            confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.5,
            visibility      TEXT NOT NULL DEFAULT 'tenant'
                            CHECK (visibility IN ('private', 'tenant', 'public')),
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
        % int(vector_dim),
        """
        CREATE INDEX IF NOT EXISTS cells_scope_path_gist
          ON cells USING GIST (scope_path);
        """,
        """
        CREATE INDEX IF NOT EXISTS cells_tenant_scope_path_idx
          ON cells (tenant_id, scope_path);
        """,
        """
        CREATE INDEX IF NOT EXISTS cells_embedding_hnsw
          ON cells USING hnsw (embedding vector_cosine_ops);
        """,
        """
        CREATE INDEX IF NOT EXISTS cells_search_vector_gin
          ON cells USING GIN (search_vector);
        """,
        """
        CREATE INDEX IF NOT EXISTS cells_keywords_vector_gin
          ON cells USING GIN (keywords_vector);
        """,
        "CREATE INDEX IF NOT EXISTS cells_source_type_idx ON cells (source_type);",
        "CREATE INDEX IF NOT EXISTS cells_source_id_idx ON cells (source_id);",
        "CREATE INDEX IF NOT EXISTS cells_cell_kind_idx ON cells (cell_kind);",
        "CREATE INDEX IF NOT EXISTS cells_tenant_idx ON cells (tenant_id);",
        "CREATE UNIQUE INDEX IF NOT EXISTS cells_tenant_id_uq ON cells (tenant_id, id);",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS cells_source_manifest_provenance_uq
          ON cells (
              tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
          );
        """,
        """
        CREATE INDEX IF NOT EXISTS cells_struct_data_gin
          ON cells USING GIN (struct_data);
        """,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS cells_chunk_content_hash_uq
          ON cells (cell_kind, content_hash)
          WHERE cell_kind = 'chunk' AND content_hash IS NOT NULL;
        """,
        "CREATE INDEX IF NOT EXISTS cells_source_revision_idx ON cells (tenant_id, source_id, source_revision_id);",
        """
        CREATE TABLE IF NOT EXISTS cell_sources (
            source_id            TEXT PRIMARY KEY,
            tenant_id            TEXT NOT NULL,
            user_id              TEXT NULL,
            identity_hash        TEXT NOT NULL,
            source_family        TEXT NOT NULL CHECK (source_family IN ('ingestion','documentation')),
            ingestion_kind       TEXT NULL CHECK (ingestion_kind IS NULL OR ingestion_kind IN ('knowledge',\
'book','qa','video','web')),
            source_key           TEXT NOT NULL,
            scope_path           LTREE NULL,
            visibility           TEXT NOT NULL CHECK (visibility IN ('tenant','user')),
            redaction_status     TEXT NOT NULL CHECK (redaction_status IN ('not_redacted','redacted')),
            owner_source_type    TEXT NOT NULL,
            state                TEXT NOT NULL CHECK (state IN ('active','deleted','purged')),
            current_revision_id  UUID NULL,
            revision_number      BIGINT NOT NULL CHECK (revision_number >= 0),
            created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
            deleted_at           TIMESTAMPTZ NULL,
            purged_at            TIMESTAMPTZ NULL,
            UNIQUE (tenant_id, identity_hash),
            UNIQUE (tenant_id, source_id),
            CHECK (
                (source_family = 'documentation' AND ingestion_kind IS NULL)
                OR (source_family = 'ingestion' AND ingestion_kind IS NOT NULL)
            )
        );
        """,
        "CREATE INDEX IF NOT EXISTS cell_sources_lookup_idx ON cell_sources (tenant_id, source_family, \
ingestion_kind, source_key);",
        """
        CREATE TABLE IF NOT EXISTS cell_source_revisions (
            revision_id                  UUID PRIMARY KEY,
            source_id                    TEXT NOT NULL,
            tenant_id                    TEXT NOT NULL,
            revision_number              BIGINT NOT NULL CHECK (revision_number >= 1),
            operation_id                 UUID NOT NULL,
            command_hash                 TEXT NOT NULL,
            operation_kind               TEXT NOT NULL CHECK (operation_kind IN ('ingest','delete','purge',\
'reactivate')),
            normalization_profile_id      TEXT NOT NULL,
            normalization_profile_version TEXT NOT NULL,
            producer_source_type          TEXT NOT NULL,
            redaction_status              TEXT NOT NULL CHECK (redaction_status IN ('not_redacted','redacted')),
            resolved_adapter_name         TEXT NULL,
            resolved_adapter_version      TEXT NULL,
            resolved_adapter_digest       TEXT NULL,
            manifest_hash                 TEXT NOT NULL,
            applied_outcome               TEXT NOT NULL CHECK (applied_outcome IN ('created','replaced',\
'reactivated','deleted','purged')),
            result_state                  TEXT NOT NULL CHECK (result_state IN ('active','deleted','purged')),
            previous_revision_id          UUID NULL,
            record_count                  INTEGER NOT NULL CHECK (record_count >= 0 AND record_count <= 10000),
            embedding_jobs_queued         INTEGER NOT NULL DEFAULT 0 CHECK (embedding_jobs_queued >= 0),
            accepted_at                   TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (source_id, revision_number),
            UNIQUE (tenant_id, source_id, revision_id),
            FOREIGN KEY (tenant_id, source_id)
                REFERENCES cell_sources(tenant_id, source_id) ON DELETE RESTRICT
        );
        """,
        "CREATE INDEX IF NOT EXISTS cell_source_revisions_source_idx ON cell_source_revisions (tenant_id, \
source_id, revision_number);",
        """
        CREATE TABLE IF NOT EXISTS cell_source_revision_cells (
            tenant_id    TEXT NOT NULL,
            source_id    TEXT NOT NULL,
            revision_id  UUID NOT NULL,
            ordinal      INTEGER NOT NULL CHECK (ordinal >= 0),
            record_key   TEXT NOT NULL,
            cell_id      TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            reference_label   TEXT NULL,
            reference_locator TEXT NULL,
            reference_anchor  TEXT NULL,
            adapter_detail    BYTEA NULL,
            PRIMARY KEY (revision_id, ordinal),
            UNIQUE (revision_id, record_key),
            UNIQUE (revision_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            CONSTRAINT cell_source_revision_cells_provenance_fk
            FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, content_hash)
                REFERENCES cells(
                    tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
                ) ON DELETE RESTRICT
        );
        """,
        "CREATE INDEX IF NOT EXISTS cell_source_revision_cells_source_idx ON cell_source_revision_cells (\
tenant_id, source_id, revision_id);",
        "COMMENT ON TABLE cell_sources IS 'contextunity:canonical-document-clean-start/v1';",
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'cell_sources_current_revision_fk'
                  AND conrelid = 'cell_sources'::regclass
            ) THEN
                ALTER TABLE cell_sources ADD CONSTRAINT cell_sources_current_revision_fk
                FOREIGN KEY (tenant_id, source_id, current_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'cells_source_revision_fk'
                  AND conrelid = 'cells'::regclass
            ) THEN
                ALTER TABLE cells ADD CONSTRAINT cells_source_revision_fk
                FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED;
            END IF;
        END $$;
        """,
        """
        CREATE OR REPLACE FUNCTION reject_source_managed_cell_payload_update()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF (
                OLD.source_id IS NOT NULL
                OR OLD.source_revision_id IS NOT NULL
                OR OLD.source_record_key IS NOT NULL
            ) AND (
                NEW.id IS DISTINCT FROM OLD.id
                OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
                OR NEW.user_id IS DISTINCT FROM OLD.user_id
                OR NEW.cell_kind IS DISTINCT FROM OLD.cell_kind
                OR NEW.source_type IS DISTINCT FROM OLD.source_type
                OR NEW.source_ref IS DISTINCT FROM OLD.source_ref
                OR NEW.title IS DISTINCT FROM OLD.title
                OR NEW.content IS DISTINCT FROM OLD.content
                OR NEW.struct_data IS DISTINCT FROM OLD.struct_data
                OR NEW.keywords_text IS DISTINCT FROM OLD.keywords_text
                OR NEW.content_hash IS DISTINCT FROM OLD.content_hash
                OR NEW.scope_path IS DISTINCT FROM OLD.scope_path
                OR NEW.confidence IS DISTINCT FROM OLD.confidence
                OR NEW.visibility IS DISTINCT FROM OLD.visibility
                OR NEW.source_id IS DISTINCT FROM OLD.source_id
                OR NEW.source_revision_id IS DISTINCT FROM OLD.source_revision_id
                OR NEW.source_record_key IS DISTINCT FROM OLD.source_record_key
            ) THEN
                RAISE EXCEPTION
                    'source-managed Cell mutation requires lifecycle replacement';
            END IF;
            RETURN NEW;
        END
        $$;
        DROP TRIGGER IF EXISTS cells_source_managed_immutable_guard ON cells;
        CREATE TRIGGER cells_source_managed_immutable_guard
        BEFORE UPDATE ON cells
        FOR EACH ROW EXECUTE FUNCTION reject_source_managed_cell_payload_update();

        """,
        """
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'cell_source_revision_cells_provenance_fk'
                  AND conrelid = 'cell_source_revision_cells'::regclass
            ) THEN
                ALTER TABLE cell_source_revision_cells
                    ADD CONSTRAINT cell_source_revision_cells_provenance_fk
                    FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, content_hash)
                    REFERENCES cells(
                        tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
                    ) ON DELETE RESTRICT;
            END IF;
            ALTER TABLE cells DROP CONSTRAINT IF EXISTS cells_source_revision_shape_check;
            ALTER TABLE cells ADD CONSTRAINT cells_source_revision_shape_check CHECK (
                (
                    source_id IS NULL
                    AND source_revision_id IS NULL
                    AND source_record_key IS NULL
                )
                OR (
                    source_id IS NOT NULL
                    AND source_revision_id IS NOT NULL
                    AND source_record_key IS NOT NULL
                )
            );
        END $$;
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_embedding_jobs (
            job_id          TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            cell_id         TEXT NOT NULL REFERENCES cells(id) ON DELETE CASCADE,
            content_hash    TEXT NOT NULL,
            profile         TEXT NOT NULL,
            status          TEXT NOT NULL CHECK (status IN ('pending','processing','ready','failed','skipped')),
            attempt         INTEGER NOT NULL DEFAULT 0,
            lease_id        TEXT,
            lease_until     TIMESTAMPTZ,
            error_code      TEXT,
            idempotency_key TEXT NOT NULL UNIQUE,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS embedding_jobs_claim_idx ON cell_embedding_jobs (tenant_id, status, lease_until);",
        """
        CREATE TABLE IF NOT EXISTS cell_edge_revisions (
            tenant_id TEXT NOT NULL, edge_id UUID NOT NULL, revision_id UUID NOT NULL,
            revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
            source_cell_id TEXT NOT NULL CHECK (source_cell_id ~ \
'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
            target_cell_id TEXT NOT NULL CHECK (target_cell_id ~ \
'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
            relation TEXT NOT NULL, weight DOUBLE PRECISION NOT NULL CHECK (weight >= 0.0 AND weight <= 1.0),
            evidence_refs JSONB NOT NULL, review JSONB NOT NULL,
            origin TEXT NOT NULL CHECK (origin IN ('api','ingestion')),
            content_hash TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, edge_id, revision_id), UNIQUE (tenant_id, edge_id, revision_number),
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );
        """,
    )
