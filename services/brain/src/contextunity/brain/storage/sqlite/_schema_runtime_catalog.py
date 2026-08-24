"""Private runtime catalog DDL owner."""

from __future__ import annotations


def runtime_catalog_statements() -> tuple[str, ...]:
    return (
        "CREATE INDEX IF NOT EXISTS idx_outcome_observations_trace ON outcome_observations (tenant_id, trace_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_outcome_observations_tenant_id_uq ON outcome_observations (\
tenant_id, observation_id)",
        """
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_outcome_synapse_effects_observation ON outcome_synapse_effects (\
tenant_id, observation_id)",
        """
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
            capture_state       TEXT NOT NULL CHECK (capture_state IN ('captured','disabled','redacted',\
'rejected','unavailable')),
            storage_state       TEXT NOT NULL CHECK (storage_state IN ('hot','archiving','cold','restoring',\
'purging','purged')),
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_trace_artifacts_trace ON execution_trace_artifacts (tenant_id, \
project_id, trace_id)",
        """
        CREATE TABLE IF NOT EXISTS debug_cases (
            case_id             TEXT PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            fingerprint_version TEXT NOT NULL CHECK (fingerprint_version = 'contextunity.udb-fingerprint/v1'),
            fingerprint         TEXT NOT NULL CHECK (length(fingerprint) = 64 AND fingerprint NOT GLOB '*[^0-9a-f]*'),
            fault_class         TEXT NOT NULL CHECK (fault_class IN ('agent_fault','infra_fault',\
'upstream_fault','policy_fault','reference_fault')),
            operation_kind      TEXT NOT NULL CHECK (operation_kind IN ('brain_search','brain_read',\
'auto_extract','secure_node','synapse_record','memory_synthesis','embedding_enrichment','model_invocation',\
'tool_invocation','cell_edge_mutation')),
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_cases_tenant_state ON debug_cases (tenant_id, state, \
last_occurred_at DESC)",
        """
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_occurrences_case ON debug_case_occurrences (tenant_id, case_id, \
occurred_at DESC)",
        """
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_recoveries_tenant_case ON debug_case_recoveries (tenant_id, case_id)",
        """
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_debug_transitions_tenant_case ON debug_case_transitions (tenant_id, case_id)",
        """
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
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS conversation_records (
            record_id        TEXT PRIMARY KEY,
            tenant_id        TEXT NOT NULL,
            user_id          TEXT NOT NULL,
            session_id       TEXT,
            role             TEXT NOT NULL CHECK (role IN ('user','assistant','system','tool')),
            kind             TEXT NOT NULL CHECK (kind IN ('message','turn_summary','conversation_note')),
            content          TEXT NOT NULL,
            content_hash     TEXT NOT NULL CHECK (substr(content_hash, 1, 7) = 'sha256:' AND length(\
content_hash) = 71 AND substr(content_hash, 8) NOT GLOB '*[^0-9a-f]*'),
            source_hash      TEXT NOT NULL CHECK (substr(source_hash, 1, 7) = 'sha256:' AND length(\
source_hash) = 71 AND substr(source_hash, 8) NOT GLOB '*[^0-9a-f]*'),
            graph_run_id     TEXT,
            metadata_version INTEGER NOT NULL CHECK (metadata_version = 1),
            idempotency_key  TEXT NOT NULL,
            metadata         TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, idempotency_key)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_conversation_tenant_user_time ON conversation_records (tenant_id, \
user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_conversation_tenant_session_time ON conversation_records (tenant_id, \
session_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_conversation_tenant_run ON conversation_records (tenant_id, graph_run_id)",
        """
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_synapses_tenant ON synapses (tenant_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_synapses_tenant_id_uq ON synapses (tenant_id, id)",
        "CREATE INDEX IF NOT EXISTS idx_synapses_agent ON synapses (tenant_id, agent_id)",
        "CREATE INDEX IF NOT EXISTS idx_synapses_run ON synapses (graph_run_id)",
        "CREATE INDEX IF NOT EXISTS idx_synapses_q_composite ON synapses (q_composite DESC)",
        "CREATE INDEX IF NOT EXISTS idx_synapses_tenant_q_composite ON synapses (tenant_id, q_composite DESC)",
    )
