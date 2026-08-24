"""Private synapses owner."""

from __future__ import annotations


def synapses_schema(vector_dim: int) -> list[str]:
    """Synapses table — Flat Memory Phase B.

    Stores agent action outcomes with Q-values for experience-driven
    agent improvement. Each experience carries a composite Q-score
    computed from action success, hypothesis quality, and context relevance.

    Partitioned by created_at (monthly) for efficient retention management.
    Use pg_partman for automatic partition creation, or manual:
        sudo apt install postgresql-16-partman
        CREATE EXTENSION pg_partman;
    Alternatively, create partitions via Worker schedule or init script.
    """
    return [
        """
        CREATE TABLE IF NOT EXISTS synapses (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id       TEXT NOT NULL,
            agent_id        TEXT NOT NULL,
            graph_name      TEXT NULL,
            graph_run_id    TEXT NULL,
            node_id         TEXT NULL,
            node_name       TEXT NULL,

            -- What was done
            action_type     TEXT NOT NULL,
            action_data     JSONB NOT NULL CHECK (jsonb_typeof(action_data) = 'object'),
            action_data_ref TEXT NULL,
            context_summary TEXT NULL,
            thought_trace_ref TEXT NULL,
            content_hash    TEXT NULL,
            client_id       TEXT NULL,

            -- Node classification (for credit assignment)
            node_role       TEXT NOT NULL DEFAULT 'worker'
                            CHECK (node_role IN ('planner','worker','terminal','router')),
            fault_class     TEXT NULL
                            CHECK (fault_class IN ('agent_fault','infra_fault','upstream_fault',
                                                   'policy_fault','reference_fault')),

            -- Lifecycle (OpenExp 8-state pattern)
            status          TEXT NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active','confirmed','outdated',
                                              'archived','contradicted','superseded','merged','deleted')),

            -- Outcome assessment (3-layer from OpenExp)
            q_action        DOUBLE PRECISION NOT NULL DEFAULT 0.5,
            q_hypothesis    DOUBLE PRECISION NOT NULL DEFAULT 0.5,
            q_relevance     DOUBLE PRECISION NOT NULL DEFAULT 0.5,
            q_composite     DOUBLE PRECISION GENERATED ALWAYS AS (
                                (q_action * 0.5) + (q_hypothesis * 0.3) + (q_relevance * 0.2)
                            ) STORED,

            -- Spatial + temporal
            scope_path      LTREE NULL,
            embedding       VECTOR(%d) NULL,
            metadata        JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metadata) = 'object'),
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
        % int(vector_dim),
        """
        CREATE INDEX IF NOT EXISTS synapses_q_composite_idx
            ON synapses (q_composite DESC);
        """,
        # Ranked-lookup index: query_synapses always scopes by tenant and
        # orders by q_composite DESC. Leading with tenant_id lets Postgres
        # seek straight to the tenant's slice and walk it pre-sorted, instead
        # of scanning the global q_composite index and filtering out every
        # other tenant's rows (read amplification that grows with total rows).
        """
        CREATE INDEX IF NOT EXISTS synapses_tenant_q_composite_idx
            ON synapses (tenant_id, q_composite DESC);
        """,
        """
        CREATE INDEX IF NOT EXISTS synapses_scope_gist
            ON synapses USING GIST (scope_path);
        """,
        "CREATE INDEX IF NOT EXISTS synapses_agent_idx ON synapses (agent_id);",
        "CREATE INDEX IF NOT EXISTS synapses_run_idx ON synapses (graph_run_id);",
        """
        CREATE INDEX IF NOT EXISTS synapses_status_idx
            ON synapses (status) WHERE status IN ('active', 'confirmed');
        """,
        "CREATE INDEX IF NOT EXISTS synapses_tenant_idx ON synapses (tenant_id);",
        "CREATE UNIQUE INDEX IF NOT EXISTS synapses_tenant_id_uq ON synapses (tenant_id, id);",
        """
        CREATE TABLE IF NOT EXISTS outcome_synapse_effects (
            effect_id UUID PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            observation_id UUID NOT NULL,
            synapse_id UUID NOT NULL,
            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),
            idempotency_key TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT outcome_synapse_effects_observation_scope_fk
                FOREIGN KEY (tenant_id, observation_id)
                REFERENCES outcome_observations(tenant_id, observation_id)
                ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT outcome_synapse_effects_synapse_scope_fk
                FOREIGN KEY (tenant_id, synapse_id)
                REFERENCES synapses(tenant_id, id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, source_authority, idempotency_key, synapse_id)
        );
        """,
        "CREATE INDEX IF NOT EXISTS outcome_synapse_effects_observation_idx ON outcome_synapse_effects (\
tenant_id, observation_id);",
    ]


__all__ = ("synapses_schema",)
