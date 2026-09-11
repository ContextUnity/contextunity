"""Fresh-install canonical SQLite catalog entries for curated Engrams."""

from __future__ import annotations


def engram_catalog_statements() -> tuple[str, ...]:
    """Return immutable-revision and replay ledger DDL."""
    return (
        """
        CREATE TABLE IF NOT EXISTS engrams (
            engram_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            current_revision INTEGER NOT NULL CHECK (current_revision >= 1),
            aggregate_revision INTEGER NOT NULL DEFAULT 1 CHECK (aggregate_revision >= 1),
            lifecycle TEXT NOT NULL CHECK (lifecycle IN ('draft','active','superseded','archived','rejected')),
            eligibility TEXT NOT NULL CHECK (eligibility IN ('review_required','provisional','blocked')),
            active_content_hash TEXT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, engram_id),
            UNIQUE (tenant_id, project_id, engram_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_transitions (
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 2),
            tenant_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            request_digest TEXT NOT NULL,
            transition TEXT NOT NULL CHECK (transition IN ('archive','reject','supersede')),
            expected_revision INTEGER NOT NULL CHECK (expected_revision >= 1),
            previous_lifecycle TEXT NOT NULL CHECK (previous_lifecycle IN ('draft','active')),
            previous_eligibility TEXT NOT NULL CHECK (previous_eligibility IN ('review_required','provisional')),
            lifecycle TEXT NOT NULL CHECK (lifecycle IN ('superseded','archived','rejected')),
            eligibility TEXT NOT NULL CHECK (eligibility IN ('review_required','provisional')),
            successor_engram_id TEXT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (engram_id, revision),
            FOREIGN KEY (tenant_id, engram_id) REFERENCES engrams(tenant_id, engram_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, successor_engram_id) REFERENCES engrams(tenant_id, engram_id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_revisions (
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 1),
            tenant_id TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('topology','runbook','entity','doctrine','summary','retrieval_index')),
            markdown TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            source_hash TEXT NOT NULL,
            lifecycle TEXT NOT NULL CHECK (lifecycle IN ('draft','active','superseded','archived','rejected')),
            eligibility TEXT NOT NULL CHECK (eligibility IN ('review_required','provisional','blocked')),
            submitted_confidence REAL NOT NULL CHECK (submitted_confidence >= 0 AND submitted_confidence <= 1),
            confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
            cap_policy_version TEXT NOT NULL,
            scope_path TEXT NULL,
            visibility TEXT NOT NULL CHECK (visibility IN ('private','tenant','public')),
            source_visibility TEXT NOT NULL CHECK (source_visibility IN ('user','tenant')),
            redaction_status TEXT NOT NULL CHECK (redaction_status IN ('not_redacted')),
            source_type TEXT NOT NULL CHECK (source_type IN ('manual')),
            reviewer_state TEXT NOT NULL CHECK (reviewer_state IN ('not_required','pending')),
            cache_key TEXT NOT NULL,
            cache_scope_mode TEXT NOT NULL CHECK (cache_scope_mode IN ('tenant','exact')),
            cache_scope_path TEXT NULL,
            cache_stability TEXT NOT NULL CHECK (cache_stability IN ('source_bound')),
            provenance TEXT NOT NULL CHECK (json_valid(provenance) AND json_type(provenance) = 'array'),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (engram_id, revision),
            UNIQUE (tenant_id, engram_id, revision),
            FOREIGN KEY (tenant_id, engram_id) REFERENCES engrams(tenant_id, engram_id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_links (
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL,
            tenant_id TEXT NOT NULL,
            cell_id TEXT NOT NULL,
            PRIMARY KEY (engram_id, revision, cell_id),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, engram_id, revision) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_evidence (
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL,
            tenant_id TEXT NOT NULL,
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
            reference_json TEXT NOT NULL CHECK (json_valid(reference_json)),
            PRIMARY KEY (engram_id, revision, ordinal),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, engram_id, revision) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_dependencies (
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 1),
            tenant_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            dependency_kind TEXT NOT NULL CHECK (dependency_kind IN ('brain_cell','cell_edge_revision')),
            dependency_id TEXT NOT NULL,
            source_id TEXT NULL,
            source_revision_id TEXT NULL,
            source_content_hash TEXT NULL,
            source_manifest_hash TEXT NULL,
            edge_revision_id TEXT NULL,
            content_hash TEXT NULL,
            source_cell_id TEXT NULL,
            target_cell_id TEXT NULL,
            PRIMARY KEY (engram_id, revision, dependency_kind, dependency_id),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, engram_id, revision) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, project_id, engram_id) REFERENCES engrams(tenant_id, project_id, engram_id) ON DELETE RESTRICT,
            CHECK (
                (dependency_kind = 'brain_cell' AND source_id IS NOT NULL AND source_revision_id IS NOT NULL AND source_content_hash IS NOT NULL AND source_manifest_hash IS NOT NULL AND edge_revision_id IS NULL AND content_hash IS NULL AND source_cell_id IS NULL AND target_cell_id IS NULL)
                OR (dependency_kind = 'cell_edge_revision' AND source_id IS NULL AND source_revision_id IS NULL AND source_content_hash IS NULL AND source_manifest_hash IS NULL AND edge_revision_id IS NOT NULL AND content_hash IS NOT NULL AND source_cell_id IS NOT NULL AND target_cell_id IS NOT NULL)
            )
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_edge_subject_receipts (
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 1),
            tenant_id TEXT NOT NULL,
            edge_id TEXT NOT NULL,
            receipt_json TEXT NOT NULL CHECK (json_valid(receipt_json) AND json_type(receipt_json) = 'object'),
            PRIMARY KEY (engram_id, revision, edge_id),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, engram_id, revision) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_replays (
            tenant_id TEXT NOT NULL,
            owner_user_id TEXT NOT NULL DEFAULT '',
            project_id TEXT NOT NULL DEFAULT '',
            operation_id TEXT NOT NULL,
            request_digest TEXT NOT NULL,
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL,
            PRIMARY KEY (tenant_id, owner_user_id, project_id, operation_id),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, engram_id, revision) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_operations (
            tenant_id TEXT NOT NULL,
            owner_user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            operation_kind TEXT NOT NULL CHECK (operation_kind IN ('curate','propose','archive','reject','supersede')),
            request_digest TEXT NOT NULL,
            engram_id TEXT NOT NULL,
            outcome_revision INTEGER NOT NULL CHECK (outcome_revision >= 1),
            PRIMARY KEY (tenant_id, operation_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_view_indexes (
            tenant_id TEXT NOT NULL,
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 1),
            source_hash TEXT NOT NULL,
            parent_content_hash TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            prompt_cache_metadata_json TEXT NOT NULL CHECK (json_valid(prompt_cache_metadata_json) AND json_type(prompt_cache_metadata_json) = 'object'),
            lines_json TEXT NOT NULL CHECK (json_valid(lines_json)),
            references_json TEXT NOT NULL CHECK (json_valid(references_json)),
            token_estimate INTEGER NOT NULL CHECK (token_estimate >= 0 AND token_estimate <= 100000),
            token_reduction_percent INTEGER NOT NULL CHECK (token_reduction_percent >= 0 AND token_reduction_percent <= 100),
            codec_decision TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('generated','fidelity_failed','fallback_used','regenerated')),
            pin_state TEXT NOT NULL CHECK (pin_state IN ('pin_set','pin_degraded','pin_stale','pin_refreshed')),
            PRIMARY KEY (tenant_id, engram_id, revision),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, engram_id, revision) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_view_generation_outcomes (
            tenant_id TEXT NOT NULL,
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 1),
            source_hash TEXT NOT NULL,
            parent_content_hash TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('generated','fidelity_failed','fallback_used','regenerated')),
            pin_state TEXT NOT NULL CHECK (pin_state IN ('pin_set','pin_degraded','pin_stale','pin_refreshed')),
            PRIMARY KEY (tenant_id, engram_id, revision, source_hash, parent_content_hash),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_revisions(tenant_id, engram_id, revision) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS engram_view_sections (
            tenant_id TEXT NOT NULL,
            engram_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK (revision >= 1),
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0 AND ordinal < 16),
            codec TEXT NOT NULL,
            payload TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            token_count INTEGER NOT NULL CHECK (token_count >= 0 AND token_count <= 100000),
            source_rows INTEGER NOT NULL CHECK (source_rows >= 0 AND source_rows <= 128),
            PRIMARY KEY (tenant_id, engram_id, revision, ordinal),
            FOREIGN KEY (tenant_id, engram_id, revision) REFERENCES engram_view_indexes(tenant_id, engram_id, revision) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_engrams_tenant_current ON engrams (tenant_id, lifecycle, eligibility)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_engrams_active_content_identity ON engrams (tenant_id, owner_user_id, project_id, active_content_hash) WHERE lifecycle = 'active'",
        "CREATE INDEX IF NOT EXISTS idx_engram_links_cell ON engram_links (tenant_id, cell_id)",
        "CREATE INDEX IF NOT EXISTS idx_engram_dependencies_cell_reverse ON engram_dependencies (tenant_id, project_id, dependency_kind, dependency_id, source_revision_id, source_content_hash, source_manifest_hash, engram_id, revision)",
        "CREATE INDEX IF NOT EXISTS idx_engram_dependencies_edge_reverse ON engram_dependencies (tenant_id, project_id, dependency_kind, dependency_id, edge_revision_id, content_hash, source_cell_id, target_cell_id, engram_id, revision)",
        "CREATE INDEX IF NOT EXISTS idx_engram_dependencies_source ON engram_dependencies (tenant_id, source_id, source_revision_id)",
        "CREATE INDEX IF NOT EXISTS idx_engram_view_indexes_parent ON engram_view_indexes (tenant_id, engram_id, revision, source_hash, parent_content_hash)",
        "CREATE INDEX IF NOT EXISTS idx_engram_view_generation_outcomes_parent ON engram_view_generation_outcomes (tenant_id, engram_id, revision, source_hash, parent_content_hash)",
    )


__all__ = ("engram_catalog_statements",)
