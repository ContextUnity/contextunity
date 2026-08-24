"""Private udb owner."""

from __future__ import annotations


def udb_schema() -> list[str]:
    """Return UDB tables; they are a separate negative-experience authority."""
    return [
        """
        CREATE TABLE IF NOT EXISTS debug_cases (
            case_id             UUID PRIMARY KEY,
            tenant_id           TEXT NOT NULL,
            fingerprint_version TEXT NOT NULL CHECK (fingerprint_version = 'contextunity.udb-fingerprint/v1'),
            fingerprint         TEXT NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
            fault_class         TEXT NOT NULL CHECK (fault_class IN ('agent_fault','infra_fault',\
'upstream_fault','policy_fault','reference_fault')),
            operation_kind      TEXT NOT NULL CHECK (operation_kind IN ('brain_search','brain_read',\
'auto_extract','secure_node','synapse_record','memory_synthesis','embedding_enrichment','model_invocation',\
'tool_invocation','cell_edge_mutation')),
            policy_version      TEXT NOT NULL CHECK (policy_version = 'contextunity.error-evidence/v1'),
            comparison_key      JSONB NOT NULL,
            state               TEXT NOT NULL CHECK (state IN ('open','resolved')),
            fault_count         INTEGER NOT NULL CHECK (fault_count >= 1),
            success_count       INTEGER NOT NULL CHECK (success_count >= 0),
            q_error             DOUBLE PRECISION NOT NULL CHECK (q_error >= 0.0 AND q_error <= 1.0),
            case_revision       INTEGER NOT NULL CHECK (case_revision >= 1),
            first_occurred_at   TIMESTAMPTZ NOT NULL,
            last_occurred_at    TIMESTAMPTZ NOT NULL,
            resolved_at         TIMESTAMPTZ NULL,
            UNIQUE (tenant_id, case_id),
            UNIQUE (tenant_id, fingerprint_version, fingerprint)
        );
        """,
        "CREATE INDEX IF NOT EXISTS debug_cases_tenant_state_idx ON debug_cases (tenant_id, state, \
last_occurred_at DESC);",
        """
        CREATE TABLE IF NOT EXISTS debug_case_occurrences (
            occurrence_id       UUID PRIMARY KEY,
            case_id             UUID NOT NULL,
            tenant_id           TEXT NOT NULL,
            producer_id         TEXT NOT NULL,
            idempotency_key     TEXT NOT NULL,
            fingerprint_version TEXT NOT NULL,
            fingerprint         TEXT NOT NULL,
            fault_class         TEXT NOT NULL,
            operation_kind      TEXT NOT NULL,
            fault_code          TEXT NOT NULL,
            policy_version      TEXT NOT NULL,
            comparison_key      JSONB NOT NULL,
            trace_id            UUID NULL,
            graph_run_id        UUID NULL,
            node_id             TEXT NULL,
            step_id             UUID NULL,
            occurred_at         TIMESTAMPTZ NOT NULL,
            canonical_digest    TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, case_id, occurrence_id),
            UNIQUE (tenant_id, producer_id, idempotency_key)
        );
        """,
        "CREATE INDEX IF NOT EXISTS debug_occurrences_tenant_case_idx ON debug_case_occurrences (tenant_id, \
case_id, occurred_at DESC);",
        """
        CREATE TABLE IF NOT EXISTS debug_case_recoveries (
            recovery_id            UUID PRIMARY KEY,
            case_id                UUID NOT NULL,
            tenant_id              TEXT NOT NULL,
            policy_version         TEXT NOT NULL,
            comparison_key         JSONB NOT NULL,
            expected_case_revision INTEGER NOT NULL,
            exposure_id            TEXT NOT NULL,
            kind                   TEXT NOT NULL CHECK (kind IN ('verified_recovery_probe','comparable_success')),
            verified_at            TIMESTAMPTZ NOT NULL,
            canonical_digest       TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (case_id, exposure_id)
        );
        """,
        "CREATE INDEX IF NOT EXISTS debug_recoveries_tenant_case_idx ON debug_case_recoveries (tenant_id, case_id);",
        """
        CREATE TABLE IF NOT EXISTS debug_case_transitions (
            transition_id          TEXT PRIMARY KEY,
            case_id                UUID NOT NULL,
            tenant_id              TEXT NOT NULL,
            transition_kind        TEXT NOT NULL CHECK (transition_kind IN ('resolved','reopened')),
            expected_case_revision INTEGER NOT NULL,
            trigger_occurrence_id  UUID NULL,
            transitioned_at        TIMESTAMPTZ NOT NULL,
            canonical_digest       TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, case_id, trigger_occurrence_id)
                REFERENCES debug_case_occurrences(tenant_id, case_id, occurrence_id) ON DELETE RESTRICT,
            UNIQUE (case_id, transition_id)
        );
        """,
        "CREATE INDEX IF NOT EXISTS debug_transitions_tenant_case_idx ON debug_case_transitions (tenant_id, case_id);",
        """
        CREATE TABLE IF NOT EXISTS debug_case_mitigations (
            attempt_id             UUID PRIMARY KEY,
            case_id                UUID NOT NULL,
            tenant_id              TEXT NOT NULL,
            expected_case_revision INTEGER NOT NULL,
            kind                   TEXT NOT NULL CHECK (kind IN ('retry','mitigation','manual_probe')),
            idempotency_key        TEXT NOT NULL,
            attempted_at           TIMESTAMPTZ NOT NULL,
            canonical_digest        TEXT NOT NULL CHECK (canonical_digest ~ '^[0-9a-f]{64}$'),
            FOREIGN KEY (tenant_id, case_id) REFERENCES debug_cases(tenant_id, case_id) ON DELETE RESTRICT,
            UNIQUE (case_id, idempotency_key)
        );
        """,
    ]


__all__ = ("udb_schema",)
