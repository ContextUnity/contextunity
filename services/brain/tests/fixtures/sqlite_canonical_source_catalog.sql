-- Exact canonical source-only catalog fixture, captured from 4dd9577b.
-- Normalized catalog SHA256: babc8a20d46bd2e5be3dc87511c8a018417449c2a3a5ae7bce7394b8a562c7d6.
CREATE TABLE IF NOT EXISTS schema_meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

CREATE TABLE IF NOT EXISTS blackboard (
            id          TEXT PRIMARY KEY,
            tenant_id   TEXT NOT NULL,
            scope_path  TEXT NOT NULL,
            content     TEXT NOT NULL,
            metadata    TEXT,
            ttl_until   TEXT,
            created_by  TEXT,
            created_at  TEXT NOT NULL
        );

CREATE INDEX IF NOT EXISTS idx_bb_tenant ON blackboard (tenant_id);

CREATE INDEX IF NOT EXISTS idx_bb_scope ON blackboard (scope_path);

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
        );

CREATE INDEX IF NOT EXISTS idx_cells_tenant ON cells (tenant_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_cells_tenant_id ON cells (tenant_id, id);

CREATE INDEX IF NOT EXISTS idx_cells_tenant_scope ON cells (tenant_id, scope_path);

CREATE INDEX IF NOT EXISTS idx_cells_source_revision ON cells (tenant_id, source_id, source_revision_id);

CREATE TABLE IF NOT EXISTS cell_sources (
            source_id            TEXT PRIMARY KEY,
            tenant_id            TEXT NOT NULL,
            user_id              TEXT,
            identity_hash        TEXT NOT NULL,
            source_family        TEXT NOT NULL CHECK (source_family IN ('ingestion','documentation')),
            ingestion_kind       TEXT CHECK (ingestion_kind IS NULL OR ingestion_kind IN ('knowledge','book','qa','video','web')),
            source_key           TEXT NOT NULL,
            scope_path           TEXT,
            visibility           TEXT NOT NULL CHECK (visibility IN ('tenant','user')),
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
        );

CREATE INDEX IF NOT EXISTS idx_cell_sources_lookup ON cell_sources (tenant_id, source_family, ingestion_kind, source_key);

CREATE TABLE IF NOT EXISTS cell_source_revisions (
            revision_id                  TEXT PRIMARY KEY,
            source_id                    TEXT NOT NULL,
            tenant_id                    TEXT NOT NULL,
            revision_number              INTEGER NOT NULL CHECK (revision_number >= 1),
            operation_id                 TEXT NOT NULL,
            command_hash                 TEXT NOT NULL,
            operation_kind               TEXT NOT NULL CHECK (operation_kind IN ('ingest','delete','purge','reactivate')),
            normalization_profile_id      TEXT NOT NULL,
            normalization_profile_version TEXT NOT NULL,
            producer_source_type          TEXT NOT NULL,
            resolved_adapter_name         TEXT,
            resolved_adapter_version      TEXT,
            resolved_adapter_digest       TEXT,
            manifest_hash                 TEXT NOT NULL,
            applied_outcome               TEXT NOT NULL CHECK (applied_outcome IN ('created','replaced','reactivated','deleted','purged')),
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
        );

CREATE INDEX IF NOT EXISTS idx_cell_source_revisions_source ON cell_source_revisions (tenant_id, source_id, revision_number);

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
        );

CREATE INDEX IF NOT EXISTS idx_cell_source_revision_cells_source ON cell_source_revision_cells (tenant_id, source_id, revision_id);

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
        END;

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
        END;

CREATE TRIGGER IF NOT EXISTS cell_source_revisions_no_update
        BEFORE UPDATE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END;

CREATE TRIGGER IF NOT EXISTS cell_source_revisions_no_delete
        BEFORE DELETE ON cell_source_revisions
        BEGIN
            SELECT RAISE(ABORT, 'accepted source revisions are immutable');
        END;

CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_no_update
        BEFORE UPDATE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END;

CREATE TRIGGER IF NOT EXISTS cell_source_revision_cells_no_delete
        BEFORE DELETE ON cell_source_revision_cells
        BEGIN
            SELECT RAISE(ABORT, 'accepted source manifests are immutable');
        END;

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
        );

CREATE INDEX IF NOT EXISTS idx_embedding_jobs_claim ON cell_embedding_jobs (tenant_id, status, lease_until);

CREATE TABLE IF NOT EXISTS cell_edge_revisions (
            tenant_id TEXT NOT NULL, edge_id TEXT NOT NULL, revision_id TEXT NOT NULL,
            revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
            source_cell_id TEXT NOT NULL, target_cell_id TEXT NOT NULL, relation TEXT NOT NULL,
            weight REAL NOT NULL CHECK (weight >= 0.0 AND weight <= 1.0), evidence_refs TEXT NOT NULL,
            review TEXT NOT NULL, origin TEXT NOT NULL CHECK (origin IN ('api','ingestion')),
            content_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, edge_id, revision_id), UNIQUE (tenant_id, edge_id, revision_number),
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );

CREATE TABLE IF NOT EXISTS graph_enrichment_jobs (
            job_id             TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            source_id          TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            operation_id       TEXT NOT NULL,
            semantic_digest    TEXT NOT NULL CHECK (
                length(semantic_digest) = 64
                AND semantic_digest NOT GLOB '*[^0-9a-f]*'
            ),
            extractor_id       TEXT NOT NULL CHECK (length(extractor_id) BETWEEN 1 AND 128),
            snapshot_digest    TEXT NOT NULL CHECK (
                length(snapshot_digest) = 64
                AND snapshot_digest NOT GLOB '*[^0-9a-f]*'
            ),
            retry_limit        INTEGER NOT NULL CHECK (retry_limit BETWEEN 0 AND 3),
            state              TEXT NOT NULL CHECK (
                state IN ('queued','claimed','publishing','published','skipped','failed')
            ),
            attempt            INTEGER NOT NULL DEFAULT 0 CHECK (attempt BETWEEN 0 AND 4),
            lease_epoch        INTEGER NOT NULL DEFAULT 0 CHECK (lease_epoch >= 0),
            claimant_id        TEXT CHECK (claimant_id IS NULL OR length(claimant_id) BETWEEN 1 AND 256),
            lease_expires_at   TEXT,
            error_code         TEXT CHECK (error_code IS NULL OR error_code IN (
                'BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_LEASE_LOST',
                'BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT',
                'BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED',
                'BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED',
                'BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED'
            )),
            created_at         TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at         TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (tenant_id, source_id, source_revision_id, job_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            CHECK (
                (state IN ('claimed','publishing')
                 AND claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_epoch > 0)
                OR
                (state NOT IN ('claimed','publishing')
                 AND claimant_id IS NULL AND lease_expires_at IS NULL)
            ),
            CHECK (state <> 'failed' OR error_code IS NOT NULL),
            UNIQUE (tenant_id, source_id, source_revision_id, extractor_id, snapshot_digest)
        );

CREATE INDEX IF NOT EXISTS idx_graph_enrichment_jobs_claim ON graph_enrichment_jobs (tenant_id, state, lease_expires_at, created_at);

CREATE TABLE IF NOT EXISTS graph_enrichment_batches (
            batch_id           TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            source_id          TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            job_id             TEXT NOT NULL,
            batch_digest       TEXT NOT NULL CHECK (length(batch_digest) = 64 AND batch_digest NOT GLOB '*[^0-9a-f]*'),
            canonical_bytes    BLOB NOT NULL,
            extractor_id       TEXT NOT NULL,
            created_at         TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_digest),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, source_id, source_revision_id, job_id)
                REFERENCES graph_enrichment_jobs(tenant_id, source_id, source_revision_id, job_id) ON DELETE RESTRICT
        );

CREATE INDEX IF NOT EXISTS idx_graph_enrichment_batches_source ON graph_enrichment_batches (tenant_id, source_id, source_revision_id);

CREATE TABLE IF NOT EXISTS graph_enrichment_batch_cells (
            tenant_id             TEXT NOT NULL,
            source_id             TEXT NOT NULL,
            source_revision_id    TEXT NOT NULL,
            batch_id              TEXT NOT NULL,
            source_local_node_key TEXT NOT NULL,
            cell_id               TEXT NOT NULL,
            content_hash          TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key),
            UNIQUE (tenant_id, batch_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );

CREATE TABLE IF NOT EXISTS graph_enrichment_batch_edges (
            tenant_id             TEXT NOT NULL,
            source_id             TEXT NOT NULL,
            source_revision_id    TEXT NOT NULL,
            batch_id              TEXT NOT NULL,
            source_local_node_key TEXT NOT NULL,
            target_local_node_key TEXT NOT NULL,
            relation              TEXT NOT NULL,
            edge_id               TEXT NOT NULL,
            revision_id           TEXT NOT NULL,
            content_hash          TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key, target_local_node_key, relation),
            UNIQUE (tenant_id, batch_id, edge_id, revision_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, edge_id, revision_id) REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id) ON DELETE RESTRICT
        );

CREATE TABLE IF NOT EXISTS graph_enrichment_heads (
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            batch_id TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, source_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON DELETE RESTRICT
        );

CREATE TRIGGER IF NOT EXISTS graph_enrichment_batches_no_update
        BEFORE UPDATE ON graph_enrichment_batches
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batches are immutable'); END;

CREATE TRIGGER IF NOT EXISTS graph_enrichment_batch_cells_no_update
        BEFORE UPDATE ON graph_enrichment_batch_cells
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batch mappings are immutable'); END;

CREATE TRIGGER IF NOT EXISTS graph_enrichment_batch_edges_no_update
        BEFORE UPDATE ON graph_enrichment_batch_edges
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batch mappings are immutable'); END;

CREATE TABLE IF NOT EXISTS cell_edges (
            tenant_id           TEXT NOT NULL,
            edge_id             TEXT NOT NULL,
            source_cell_id      TEXT NOT NULL,
            target_cell_id      TEXT NOT NULL,
            relation            TEXT NOT NULL,
            current_revision_id TEXT NOT NULL,
            created_at          TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, edge_id),
            UNIQUE (tenant_id, source_cell_id, target_cell_id, relation),
            FOREIGN KEY (tenant_id, edge_id, current_revision_id)
                REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );

CREATE INDEX IF NOT EXISTS idx_cell_edges_source ON cell_edges (tenant_id, source_cell_id);

CREATE INDEX IF NOT EXISTS idx_cell_edges_target ON cell_edges (tenant_id, target_cell_id);

CREATE INDEX IF NOT EXISTS idx_cell_edges_source_relation_edge ON cell_edges (tenant_id, source_cell_id, relation, edge_id);

CREATE INDEX IF NOT EXISTS idx_graph_enrichment_batch_cells_cell ON graph_enrichment_batch_cells (tenant_id, cell_id);

CREATE TABLE IF NOT EXISTS cell_edge_commands (
            tenant_id               TEXT NOT NULL,
            command_id              TEXT NOT NULL,
            semantic_digest         TEXT NOT NULL,
            format_version          TEXT NOT NULL,
            canonical_payload_bytes BLOB NOT NULL,
            decision                TEXT NOT NULL CHECK (decision IN ('applied','rejected')),
            result_payload          TEXT NOT NULL,
            created_at              TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, command_id)
        );

CREATE TABLE IF NOT EXISTS cell_aliases (
            tenant_id   TEXT NOT NULL,
            alias       TEXT NOT NULL,
            node_id     TEXT NOT NULL,
            source      TEXT NOT NULL,
            created_at  TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, alias),
            FOREIGN KEY (tenant_id, node_id) REFERENCES cells(tenant_id, id) ON DELETE CASCADE
        );

CREATE INDEX IF NOT EXISTS idx_cell_aliases_node_id ON cell_aliases (tenant_id, node_id);

CREATE TABLE IF NOT EXISTS cell_edge_ingestions (
            tenant_id       TEXT NOT NULL,
            ingestion_id    TEXT NOT NULL,
            manifest_digest TEXT NOT NULL,
        batch_kind      TEXT NOT NULL CHECK (batch_kind IN ('cell_edge_batch','portable')),
            decision        TEXT NOT NULL CHECK (decision IN ('applied','no_change')),
            result_payload  TEXT NOT NULL,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, ingestion_id)
        );

CREATE TABLE IF NOT EXISTS execution_traces (
            id              TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            agent_id        TEXT NOT NULL,
            session_id      TEXT,
            user_id         TEXT,
            graph_name      TEXT,
            tool_calls      TEXT NOT NULL DEFAULT '[]',
            token_usage     TEXT NOT NULL DEFAULT '{}',
            timing_ms       INTEGER,
            security_flags  TEXT NOT NULL DEFAULT '{}',
            metadata        TEXT NOT NULL DEFAULT '{}',
            provenance      TEXT,
            created_at      TEXT DEFAULT (datetime('now')),
            graph_run_id    TEXT,
            payload_digest  TEXT,
            terminal_status TEXT CHECK (terminal_status IN ('succeeded','failed','cancelled')),
            terminal_reason TEXT,
            trace_schema_version TEXT NOT NULL DEFAULT 'v1',
            prompt_evidence TEXT NOT NULL DEFAULT '[]',
            steps           TEXT NOT NULL DEFAULT '[]',
            control_evidence TEXT NOT NULL DEFAULT '{}',
            final_verdict TEXT NOT NULL DEFAULT '{}'
        );

CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant ON execution_traces (tenant_id);

CREATE INDEX IF NOT EXISTS idx_execution_traces_session ON execution_traces (session_id);

CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant_graph_created ON execution_traces (tenant_id, graph_name, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant_user_created ON execution_traces (tenant_id, user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant_session_created ON execution_traces (tenant_id, session_id, created_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_traces_run ON execution_traces (tenant_id, graph_run_id) WHERE graph_run_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_traces_tenant_id_uq ON execution_traces (tenant_id, id);

CREATE TABLE IF NOT EXISTS outcome_observations (
            observation_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            graph_run_id TEXT NOT NULL,
            verdict_digest TEXT NOT NULL,
            observation_kind TEXT NOT NULL CHECK (observation_kind IN ('verified_success','verified_failure','neutral')),
            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),
            source_ref TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            canonical_digest TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            resolution_receipt TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            CONSTRAINT outcome_observations_trace_scope_fk
                FOREIGN KEY (tenant_id, trace_id)
                REFERENCES execution_traces(tenant_id, id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, source_authority, idempotency_key)
        );

CREATE INDEX IF NOT EXISTS idx_outcome_observations_trace ON outcome_observations (tenant_id, trace_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_outcome_observations_tenant_id_uq ON outcome_observations (tenant_id, observation_id);

CREATE TABLE IF NOT EXISTS outcome_synapse_effects (
            effect_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            observation_id TEXT NOT NULL,
            synapse_id TEXT NOT NULL,
            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),
            idempotency_key TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            CONSTRAINT outcome_synapse_effects_observation_scope_fk
                FOREIGN KEY (tenant_id, observation_id)
                REFERENCES outcome_observations(tenant_id, observation_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT outcome_synapse_effects_synapse_scope_fk
                FOREIGN KEY (tenant_id, synapse_id)
                REFERENCES synapses(tenant_id, id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, source_authority, idempotency_key, synapse_id)
        );

CREATE INDEX IF NOT EXISTS idx_outcome_synapse_effects_observation ON outcome_synapse_effects (tenant_id, observation_id);

CREATE TABLE IF NOT EXISTS execution_trace_artifacts (
            artifact_id         TEXT PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            project_id          TEXT NOT NULL,
            trace_id            TEXT NOT NULL,
            graph_run_id        TEXT NOT NULL,
            invocation_id       TEXT NOT NULL,
            provider_attempt_id TEXT NOT NULL,
            artifact_kind       TEXT NOT NULL CHECK (artifact_kind = 'model_io'),
            content_schema      TEXT NOT NULL CHECK (content_schema = 'contextunity.model-io-content/v1'),
            capture_state       TEXT NOT NULL CHECK (capture_state IN ('captured','disabled','redacted','rejected','unavailable')),
            storage_state       TEXT NOT NULL CHECK (storage_state IN ('hot','archiving','cold','restoring','purging','purged')),
            lifecycle_profile_id TEXT NOT NULL,
            content_digest      TEXT NOT NULL,
            reservation_digest  TEXT NOT NULL,
            protected_envelope  TEXT,
            archive_receipt     TEXT,
            request_bytes       INTEGER NOT NULL CHECK (request_bytes >= 0),
            response_bytes      INTEGER NOT NULL CHECK (response_bytes >= 0),
            revision            INTEGER NOT NULL CHECK (revision >= 1),
            created_at          TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
            purged_at           TEXT,
            UNIQUE (tenant_id, project_id, graph_run_id, provider_attempt_id, artifact_kind)
        );

CREATE INDEX IF NOT EXISTS idx_trace_artifacts_trace ON execution_trace_artifacts (tenant_id, project_id, trace_id);

CREATE TABLE IF NOT EXISTS debug_cases (
            case_id             TEXT PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            fingerprint_version TEXT NOT NULL CHECK (fingerprint_version = 'contextunity.udb-fingerprint/v1'),
            fingerprint         TEXT NOT NULL CHECK (length(fingerprint) = 64 AND fingerprint NOT GLOB '*[^0-9a-f]*'),
            fault_class         TEXT NOT NULL CHECK (fault_class IN ('agent_fault','infra_fault','upstream_fault','policy_fault','reference_fault')),
            operation_kind      TEXT NOT NULL CHECK (operation_kind IN ('brain_search','brain_read','auto_extract','secure_node','synapse_record','memory_synthesis','embedding_enrichment','model_invocation','tool_invocation','cell_edge_mutation')),
            policy_version      TEXT NOT NULL CHECK (policy_version = 'contextunity.error-evidence/v1'),
            comparison_key      TEXT NOT NULL,
            state               TEXT NOT NULL CHECK (state IN ('open','resolved')),
            fault_count         INTEGER NOT NULL CHECK (fault_count >= 1),
            success_count       INTEGER NOT NULL CHECK (success_count >= 0),
            q_error             REAL NOT NULL CHECK (q_error >= 0.0 AND q_error <= 1.0),
            case_revision       INTEGER NOT NULL CHECK (case_revision >= 1),
            first_occurred_at   TEXT NOT NULL,
            last_occurred_at    TEXT NOT NULL,
            resolved_at         TEXT,
            UNIQUE (tenant_id, case_id),
            UNIQUE (tenant_id, fingerprint_version, fingerprint)
        );

CREATE INDEX IF NOT EXISTS idx_debug_cases_tenant_state ON debug_cases (tenant_id, state, last_occurred_at DESC);

CREATE TABLE IF NOT EXISTS debug_case_occurrences (
            occurrence_id       TEXT PRIMARY KEY,
            case_id             TEXT NOT NULL,
            tenant_id           TEXT NOT NULL,
            producer_id         TEXT NOT NULL,
            idempotency_key     TEXT NOT NULL,
            fingerprint_version TEXT NOT NULL,
            fingerprint         TEXT NOT NULL,
            fault_class         TEXT NOT NULL,
            operation_kind      TEXT NOT NULL,
            fault_code          TEXT NOT NULL,
            policy_version      TEXT NOT NULL,
            comparison_key      TEXT NOT NULL,
            trace_id            TEXT,
            graph_run_id        TEXT,
            node_id             TEXT,
            step_id             TEXT,
            occurred_at         TEXT NOT NULL,
            canonical_digest    TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, case_id, occurrence_id),
            UNIQUE (tenant_id, producer_id, idempotency_key)
        );

CREATE INDEX IF NOT EXISTS idx_debug_occurrences_case ON debug_case_occurrences (tenant_id, case_id, occurred_at DESC);

CREATE TABLE IF NOT EXISTS debug_case_recoveries (
            recovery_id            TEXT PRIMARY KEY,
            case_id                TEXT NOT NULL,
            tenant_id              TEXT NOT NULL,
            policy_version         TEXT NOT NULL,
            comparison_key         TEXT NOT NULL,
            expected_case_revision INTEGER NOT NULL,
            exposure_id            TEXT NOT NULL,
            kind                   TEXT NOT NULL CHECK (kind IN ('verified_recovery_probe','comparable_success')),
            verified_at            TEXT NOT NULL,
            canonical_digest       TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (case_id, exposure_id)
        );

CREATE INDEX IF NOT EXISTS idx_debug_recoveries_tenant_case ON debug_case_recoveries (tenant_id, case_id);

CREATE TABLE IF NOT EXISTS debug_case_transitions (
            transition_id         TEXT PRIMARY KEY,
            case_id               TEXT NOT NULL,
            tenant_id             TEXT NOT NULL,
            transition_kind       TEXT NOT NULL CHECK (transition_kind IN ('resolved','reopened')),
            expected_case_revision INTEGER NOT NULL,
            trigger_occurrence_id TEXT,
            transitioned_at       TEXT NOT NULL,
            canonical_digest      TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, case_id, trigger_occurrence_id)
                REFERENCES debug_case_occurrences(tenant_id, case_id, occurrence_id) ON DELETE RESTRICT,
            UNIQUE (case_id, transition_id)
        );

CREATE INDEX IF NOT EXISTS idx_debug_transitions_tenant_case ON debug_case_transitions (tenant_id, case_id);

CREATE TABLE IF NOT EXISTS debug_case_mitigations (
            attempt_id             TEXT PRIMARY KEY,
            case_id                TEXT NOT NULL,
            tenant_id              TEXT NOT NULL,
            expected_case_revision INTEGER NOT NULL,
            kind                   TEXT NOT NULL CHECK (kind IN ('retry','mitigation','manual_probe')),
            idempotency_key        TEXT NOT NULL,
            attempted_at           TEXT NOT NULL,
            canonical_digest        TEXT NOT NULL,
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (case_id, idempotency_key)
        );

CREATE TABLE IF NOT EXISTS conversation_records (
            record_id        TEXT PRIMARY KEY,
            tenant_id        TEXT NOT NULL,
            user_id          TEXT NOT NULL,
            session_id       TEXT,
            role             TEXT NOT NULL CHECK (role IN ('user','assistant','system','tool')),
            kind             TEXT NOT NULL CHECK (kind IN ('message','turn_summary','conversation_note')),
            content          TEXT NOT NULL,
            content_hash     TEXT NOT NULL CHECK (substr(content_hash, 1, 7) = 'sha256:' AND length(content_hash) = 71 AND substr(content_hash, 8) NOT GLOB '*[^0-9a-f]*'),
            source_hash      TEXT NOT NULL CHECK (substr(source_hash, 1, 7) = 'sha256:' AND length(source_hash) = 71 AND substr(source_hash, 8) NOT GLOB '*[^0-9a-f]*'),
            graph_run_id     TEXT,
            metadata_version INTEGER NOT NULL CHECK (metadata_version = 1),
            idempotency_key  TEXT NOT NULL,
            metadata         TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, idempotency_key)
        );

CREATE INDEX IF NOT EXISTS idx_conversation_tenant_user_time ON conversation_records (tenant_id, user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_conversation_tenant_session_time ON conversation_records (tenant_id, session_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_conversation_tenant_run ON conversation_records (tenant_id, graph_run_id);

CREATE TABLE IF NOT EXISTS synapses (
            id                  TEXT PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            agent_id            TEXT NOT NULL,
            graph_name          TEXT,
            graph_run_id        TEXT,
            node_id             TEXT,
            node_name           TEXT,
            action_type         TEXT NOT NULL,
            action_data         TEXT NOT NULL
                                CHECK (json_valid(action_data) AND json_type(action_data) = 'object'),
            action_data_ref     TEXT,
            context_summary     TEXT,
            thought_trace_ref   TEXT,
            content_hash        TEXT,
            client_id           TEXT,
            node_role           TEXT NOT NULL DEFAULT 'worker',
            fault_class         TEXT,
            status              TEXT NOT NULL DEFAULT 'active',
            q_action            REAL NOT NULL DEFAULT 0.5,
            q_hypothesis        REAL NOT NULL DEFAULT 0.5,
            q_relevance         REAL NOT NULL DEFAULT 0.5,
            q_composite         REAL NOT NULL DEFAULT 0.5,
            scope_path          TEXT,
            metadata            TEXT NOT NULL DEFAULT '{}'
                                CHECK (json_valid(metadata) AND json_type(metadata) = 'object'),
            created_at          TEXT DEFAULT (datetime('now')),
            updated_at          TEXT DEFAULT (datetime('now'))
        );

CREATE INDEX IF NOT EXISTS idx_synapses_tenant ON synapses (tenant_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_synapses_tenant_id_uq ON synapses (tenant_id, id);

CREATE INDEX IF NOT EXISTS idx_synapses_agent ON synapses (tenant_id, agent_id);

CREATE INDEX IF NOT EXISTS idx_synapses_run ON synapses (graph_run_id);

CREATE INDEX IF NOT EXISTS idx_synapses_q_composite ON synapses (q_composite DESC);

CREATE INDEX IF NOT EXISTS idx_synapses_tenant_q_composite ON synapses (tenant_id, q_composite DESC);
