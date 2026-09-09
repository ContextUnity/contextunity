"""Private core catalog DDL owner."""

from __future__ import annotations


def core_catalog_statements() -> tuple[str, ...]:
    return (
        """
        CREATE TABLE IF NOT EXISTS schema_meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS blackboard (
            id          TEXT PRIMARY KEY,
            tenant_id   TEXT NOT NULL,
            scope_path  TEXT NOT NULL,
            content     TEXT NOT NULL,
            metadata    TEXT,
            ttl_until   TEXT,
            created_by  TEXT,
            created_at  TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_bb_tenant ON blackboard (tenant_id)",
        "CREATE INDEX IF NOT EXISTS idx_bb_scope ON blackboard (scope_path)",
        """
        CREATE TABLE IF NOT EXISTS cells (
            id                 TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            user_id            TEXT,
            cell_kind          TEXT DEFAULT 'concept',
            source_type        TEXT,
            source_id          TEXT,
            source_revision_id TEXT,
            source_record_key  TEXT,
            source_ref         TEXT,
            title              TEXT,
            content            TEXT NOT NULL,
            struct_data        TEXT NOT NULL DEFAULT '{}'
                               CHECK (json_valid(struct_data) AND json_type(struct_data) = 'object'),
            keywords_text      TEXT,
            scope_path         TEXT,
            content_hash       TEXT NOT NULL,
            confidence         REAL NOT NULL DEFAULT 0.5,
            visibility         TEXT NOT NULL DEFAULT 'tenant' CHECK (visibility IN ('private','tenant','public')),
            created_at         TEXT DEFAULT (datetime('now')),
            updated_at         TEXT DEFAULT (datetime('now')),
            CHECK (
                (source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
                OR (source_id IS NOT NULL AND source_revision_id IS NOT NULL AND source_record_key IS NOT NULL)
            ),
            UNIQUE (tenant_id, source_id, source_revision_id, source_record_key, id, content_hash),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cells_tenant ON cells (tenant_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_cells_tenant_id ON cells (tenant_id, id)",
        "CREATE INDEX IF NOT EXISTS idx_cells_tenant_scope ON cells (tenant_id, scope_path)",
        "CREATE INDEX IF NOT EXISTS idx_cells_source_revision ON cells (tenant_id, source_id, source_revision_id)",
        """
        CREATE TABLE IF NOT EXISTS cell_sources (
            source_id            TEXT PRIMARY KEY,
            tenant_id            TEXT NOT NULL,
            user_id              TEXT,
            identity_hash        TEXT NOT NULL,
            source_family        TEXT NOT NULL CHECK (source_family IN ('ingestion','documentation')),
            ingestion_kind       TEXT CHECK (ingestion_kind IS NULL OR ingestion_kind IN\
 ('knowledge','book','qa','video','web')),
            source_key           TEXT NOT NULL,
            scope_path           TEXT,
            visibility           TEXT NOT NULL CHECK (visibility IN ('tenant','user')),
            redaction_status     TEXT NOT NULL CHECK (redaction_status IN ('not_redacted','redacted')),
            owner_source_type    TEXT NOT NULL,
            state                TEXT NOT NULL CHECK (state IN ('active','deleted','purged')),
            current_revision_id  TEXT,
            revision_number      INTEGER NOT NULL CHECK (revision_number >= 0),
            created_at           TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at           TEXT NOT NULL DEFAULT (datetime('now')),
            deleted_at           TEXT,
            purged_at            TEXT,
            UNIQUE (tenant_id, identity_hash),
            UNIQUE (tenant_id, source_id),
            CHECK (
                (source_family = 'documentation' AND ingestion_kind IS NULL)
                OR (source_family = 'ingestion' AND ingestion_kind IS NOT NULL)
            ),
            FOREIGN KEY (tenant_id, source_id, current_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_sources_lookup ON cell_sources (tenant_id, source_family,\
 ingestion_kind, source_key)",
        """
        CREATE TABLE IF NOT EXISTS cell_source_revisions (
            revision_id                  TEXT PRIMARY KEY,
            source_id                    TEXT NOT NULL,
            tenant_id                    TEXT NOT NULL,
            revision_number              INTEGER NOT NULL CHECK (revision_number >= 1),
            operation_id                 TEXT NOT NULL,
            command_hash                 TEXT NOT NULL,
            operation_kind               TEXT NOT NULL CHECK (operation_kind IN\
 ('ingest','delete','purge','reactivate')),
            normalization_profile_id      TEXT NOT NULL,
            normalization_profile_version TEXT NOT NULL,
            producer_source_type          TEXT NOT NULL,
            redaction_status              TEXT NOT NULL CHECK (redaction_status IN ('not_redacted','redacted')),
            resolved_adapter_name         TEXT,
            resolved_adapter_version      TEXT,
            resolved_adapter_digest       TEXT,
            manifest_hash                 TEXT NOT NULL,
            applied_outcome               TEXT NOT NULL CHECK (applied_outcome IN\
 ('created','replaced','reactivated','deleted','purged')),
            result_state                  TEXT NOT NULL CHECK (result_state IN ('active','deleted','purged')),
            parent_revision_id            TEXT,
            record_count                  INTEGER NOT NULL CHECK (record_count >= 0 AND record_count <= 10000),
            embedding_jobs_queued         INTEGER NOT NULL DEFAULT 0 CHECK (embedding_jobs_queued >= 0),
            accepted_at                   TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (source_id, revision_number),
            UNIQUE (tenant_id, source_id, revision_id),
            FOREIGN KEY (tenant_id, source_id)
                REFERENCES cell_sources(tenant_id, source_id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_source_revisions_source ON cell_source_revisions (tenant_id,\
 source_id, revision_number)",
        """
        CREATE TABLE IF NOT EXISTS cell_source_revision_cells (
            tenant_id    TEXT NOT NULL,
            source_id    TEXT NOT NULL,
            revision_id  TEXT NOT NULL,
            ordinal      INTEGER NOT NULL CHECK (ordinal >= 0),
            record_key   TEXT NOT NULL,
            cell_id      TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            reference_label TEXT,
            reference_locator TEXT,
            reference_anchor TEXT,
            adapter_detail BLOB,
            PRIMARY KEY (revision_id, ordinal),
            UNIQUE (revision_id, record_key),
            UNIQUE (revision_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, content_hash)
                REFERENCES cells(
                    tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
                ) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_source_revision_cells_source ON cell_source_revision_cells\
 (tenant_id, source_id, revision_id)",
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_provenance_insert_guard
        BEFORE INSERT ON cell_source_revision_cells
        WHEN NOT EXISTS (
            SELECT 1 FROM cells
            WHERE tenant_id = NEW.tenant_id
              AND source_id = NEW.source_id
              AND source_revision_id = NEW.revision_id
              AND source_record_key = NEW.record_key
              AND id = NEW.cell_id
              AND content_hash = NEW.content_hash
        )
        BEGIN
            SELECT RAISE(ABORT, 'manifest Cell provenance does not match its source revision');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cells_source_managed_immutable_guard
        BEFORE UPDATE ON cells
        WHEN OLD.source_id IS NOT NULL
          OR OLD.source_revision_id IS NOT NULL
          OR OLD.source_record_key IS NOT NULL
        BEGIN
            SELECT CASE WHEN
                NEW.id IS NOT OLD.id
                OR NEW.tenant_id IS NOT OLD.tenant_id
                OR NEW.user_id IS NOT OLD.user_id
                OR NEW.cell_kind IS NOT OLD.cell_kind
                OR NEW.source_type IS NOT OLD.source_type
                OR NEW.source_ref IS NOT OLD.source_ref
                OR NEW.title IS NOT OLD.title
                OR NEW.content IS NOT OLD.content
                OR NEW.struct_data IS NOT OLD.struct_data
                OR NEW.keywords_text IS NOT OLD.keywords_text
                OR NEW.content_hash IS NOT OLD.content_hash
                OR NEW.scope_path IS NOT OLD.scope_path
                OR NEW.confidence IS NOT OLD.confidence
                OR NEW.visibility IS NOT OLD.visibility
                OR NEW.source_id IS NOT OLD.source_id
                OR NEW.source_revision_id IS NOT OLD.source_revision_id
                OR NEW.source_record_key IS NOT OLD.source_record_key
            THEN RAISE(ABORT, 'source-managed Cell mutation requires lifecycle replacement')
            END;
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revisions_no_update
        BEFORE UPDATE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revisions_no_delete
        BEFORE DELETE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_no_update
        BEFORE UPDATE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_no_delete
        BEFORE DELETE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_embedding_jobs (
            job_id          TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            cell_id         TEXT NOT NULL,
            content_hash    TEXT NOT NULL,
            profile         TEXT NOT NULL,
            status          TEXT NOT NULL CHECK (status IN ('pending','processing','ready','failed','skipped')),
            attempt         INTEGER NOT NULL DEFAULT 0,
            lease_id        TEXT,
            lease_until     TEXT,
            error_code      TEXT,
            idempotency_key TEXT NOT NULL UNIQUE,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (cell_id) REFERENCES cells(id) ON DELETE CASCADE
        )
        """,
    )
