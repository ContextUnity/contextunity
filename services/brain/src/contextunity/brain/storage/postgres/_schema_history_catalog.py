"""Private history catalog DDL owner."""

from __future__ import annotations


def history_catalog_statements(vector_dim: int) -> tuple[str, ...]:
    return (
        "CREATE INDEX IF NOT EXISTS cell_edges_source_idx ON cell_edges (tenant_id, source_cell_id);",
        "CREATE INDEX IF NOT EXISTS cell_edges_target_idx ON cell_edges (tenant_id, target_cell_id);",
        """
        CREATE TABLE IF NOT EXISTS cell_edge_commands (
            tenant_id               TEXT NOT NULL,
            command_id              UUID NOT NULL,
            semantic_digest         TEXT NOT NULL,
            format_version          TEXT NOT NULL,
            canonical_payload_bytes BYTEA NOT NULL,
            decision                TEXT NOT NULL CHECK (decision IN ('applied','rejected')),
            result_payload          JSONB NOT NULL,
            created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, command_id)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_aliases (
            tenant_id   TEXT NOT NULL,
            alias       TEXT NOT NULL,
            node_id     TEXT NOT NULL,
            source      TEXT NOT NULL,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, alias),
            FOREIGN KEY (tenant_id, node_id) REFERENCES cells(tenant_id, id) ON DELETE CASCADE
        );
        """,
        "CREATE INDEX IF NOT EXISTS cell_aliases_node_id_idx ON cell_aliases (node_id);",
        "CREATE INDEX IF NOT EXISTS cell_aliases_tenant_idx ON cell_aliases (tenant_id);",
        """
        CREATE TABLE IF NOT EXISTS cell_edge_ingestions (
            tenant_id       TEXT NOT NULL,
            ingestion_id    UUID NOT NULL,
            manifest_digest TEXT NOT NULL,
        batch_kind      TEXT NOT NULL CHECK (batch_kind IN ('cell_edge_batch','portable')),
            decision        TEXT NOT NULL CHECK (decision IN ('applied','no_change')),
            result_payload  JSONB NOT NULL,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, ingestion_id)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS conversation_records (
            record_id        UUID PRIMARY KEY,
            tenant_id        TEXT NOT NULL,
            user_id          TEXT NOT NULL,
            session_id       TEXT NULL,
            role             TEXT NOT NULL CHECK (role IN ('user','assistant','system','tool')),
            kind             TEXT NOT NULL CHECK (kind IN ('message','turn_summary','conversation_note')),
            content          TEXT NOT NULL,
            content_hash     TEXT NOT NULL CHECK (content_hash ~ '^sha256:[0-9a-f]{64}$'),
            source_hash      TEXT NOT NULL CHECK (source_hash ~ '^sha256:[0-9a-f]{64}$'),
            graph_run_id     UUID NULL,
            metadata_version INTEGER NOT NULL CHECK (metadata_version = 1),
            idempotency_key  TEXT NOT NULL,
            metadata         JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, idempotency_key)
        );
        """,
        "CREATE INDEX IF NOT EXISTS conversation_records_tenant_user_time_idx ON conversation_records (\
tenant_id, user_id, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS conversation_records_tenant_session_time_idx ON conversation_records (\
tenant_id, session_id, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS conversation_records_tenant_run_idx ON conversation_records (tenant_id, \
graph_run_id);",
        """
        CREATE TABLE IF NOT EXISTS execution_traces (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id       TEXT NOT NULL,
            agent_id        TEXT NOT NULL,
            session_id      TEXT NULL,
            user_id         TEXT NULL,
            graph_name      TEXT NULL,
            tool_calls      JSONB NOT NULL DEFAULT '[]'::jsonb,
            token_usage     JSONB NOT NULL DEFAULT '{}'::jsonb,
            timing_ms       INTEGER NULL,
            security_flags  JSONB NOT NULL DEFAULT '{}'::jsonb,
            metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
            provenance      TEXT[] NULL,
            graph_run_id    UUID NULL,
            payload_digest  TEXT NULL,
            terminal_status TEXT NULL CHECK (terminal_status IN ('succeeded','failed','cancelled')),
            terminal_reason TEXT NULL,
            trace_schema_version TEXT NOT NULL DEFAULT 'contextunity.execution-trace/v1'
                CONSTRAINT execution_traces_schema_v1_check
                CHECK (trace_schema_version = 'contextunity.execution-trace/v1'),
            prompt_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
            steps           JSONB NOT NULL DEFAULT '[]'::jsonb,
            control_evidence JSONB NOT NULL DEFAULT '{}'::jsonb
                CONSTRAINT execution_traces_control_evidence_object_check
                CHECK (jsonb_typeof(control_evidence) = 'object'),
            final_verdict JSONB NOT NULL DEFAULT '{}'::jsonb
                CONSTRAINT execution_traces_final_verdict_object_check
                CHECK (jsonb_typeof(final_verdict) = 'object'),
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
        "CREATE INDEX IF NOT EXISTS execution_traces_tenant_idx ON execution_traces (tenant_id);",
        "CREATE INDEX IF NOT EXISTS execution_traces_agent_idx ON execution_traces (agent_id);",
        "CREATE INDEX IF NOT EXISTS execution_traces_session_idx ON execution_traces (session_id);",
        "CREATE INDEX IF NOT EXISTS execution_traces_created_idx ON execution_traces (created_at DESC);",
        "CREATE INDEX IF NOT EXISTS execution_traces_tenant_created_idx ON execution_traces (tenant_id, \
 created_at DESC);",
        "CREATE INDEX IF NOT EXISTS execution_traces_tenant_graph_created_idx ON execution_traces (tenant_id, \
 graph_name, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS execution_traces_tenant_user_created_idx ON execution_traces (tenant_id, \
 user_id, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS execution_traces_tenant_session_created_idx ON execution_traces (tenant_id, \
 session_id, created_at DESC);",
        "CREATE UNIQUE INDEX IF NOT EXISTS execution_traces_tenant_id_uq ON execution_traces (tenant_id, id);",
        "CREATE UNIQUE INDEX IF NOT EXISTS execution_traces_tenant_graph_run_uq ON execution_traces (\
tenant_id, graph_run_id) WHERE graph_run_id IS NOT NULL;",
        """
        CREATE TABLE IF NOT EXISTS outcome_observations (
            observation_id UUID PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            trace_id UUID NOT NULL,
            graph_run_id UUID NOT NULL,
            verdict_digest TEXT NOT NULL CHECK (verdict_digest ~ '^[0-9a-f]{64}$'),
            observation_kind TEXT NOT NULL CHECK (observation_kind IN ('verified_success','verified_failure',\
'neutral')),
            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),
            source_ref TEXT NOT NULL,
            occurred_at TIMESTAMPTZ NOT NULL,
            idempotency_key TEXT NOT NULL,
            canonical_digest TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),
            policy_version TEXT NOT NULL,
            resolution_receipt JSONB NOT NULL CHECK (jsonb_typeof(resolution_receipt) = 'object'),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT outcome_observations_trace_scope_fk
                FOREIGN KEY (tenant_id, trace_id)
                REFERENCES execution_traces(tenant_id, id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, source_authority, idempotency_key)
        );
        """,
        "CREATE INDEX IF NOT EXISTS outcome_observations_trace_idx ON outcome_observations (tenant_id, trace_id);",
        "CREATE UNIQUE INDEX IF NOT EXISTS outcome_observations_tenant_id_uq ON outcome_observations (\
tenant_id, observation_id);",
        """
        CREATE TABLE IF NOT EXISTS execution_trace_artifacts (
            artifact_id UUID PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            trace_id UUID NOT NULL,
            graph_run_id UUID NOT NULL,
            invocation_id UUID NOT NULL,
            provider_attempt_id UUID NOT NULL,
            artifact_kind TEXT NOT NULL CHECK (artifact_kind = 'model_io'),
            content_schema TEXT NOT NULL CHECK (content_schema = 'contextunity.model-io-content/v1'),
            capture_state TEXT NOT NULL CHECK (capture_state IN ('captured','disabled','redacted','rejected',\
'unavailable')),
            storage_state TEXT NOT NULL CHECK (storage_state IN ('hot','archiving','cold','restoring',\
'purging','purged')),
            lifecycle_profile_id TEXT NOT NULL,
            content_digest TEXT NOT NULL,
            reservation_digest TEXT NOT NULL,
            protected_envelope JSONB NULL,
            archive_receipt JSONB NULL,
            request_bytes BIGINT NOT NULL CHECK (request_bytes >= 0),
            response_bytes BIGINT NOT NULL CHECK (response_bytes >= 0),
            revision BIGINT NOT NULL CHECK (revision >= 1),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            purged_at TIMESTAMPTZ NULL,
            UNIQUE (tenant_id, project_id, graph_run_id, provider_attempt_id, artifact_kind)
        );
        """,
        "CREATE INDEX IF NOT EXISTS execution_trace_artifacts_trace_idx ON execution_trace_artifacts (\
tenant_id, project_id, trace_id);",
    )
