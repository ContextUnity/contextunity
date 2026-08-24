"""Canonical v1 PostgreSQL schema DDL tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.postgres import _schema_policy_catalog as catalog
from contextunity.brain.storage.postgres.schema import (
    build_rls_sql,
    build_schema_sql,
)

_CELLS_POLICY_FIXTURE = Path(__file__).parents[1] / "fixtures/cells_rls_contract.json"
_SOURCE_POLICY_FIXTURE = Path(__file__).parents[1] / "fixtures/source_lifecycle_rls_contract.json"


def _assert_cells_policy_contract(sql: str) -> None:
    contract = json.loads(_CELLS_POLICY_FIXTURE.read_text(encoding="utf-8"))
    for name in contract["policy_names"]:
        assert f"CREATE POLICY {name} ON cells" in sql
    for expression in contract["required_expressions"]:
        assert expression in sql
    assert "GRANT UPDATE (" in sql
    update_sql = sql.split("GRANT UPDATE (", maxsplit=1)[1].split(
        ") ON cells TO brain_app;", maxsplit=1
    )[0]
    assert tuple(column.strip() for column in update_sql.split(",")) == tuple(
        contract["update_columns"]
    )


def _assert_source_lifecycle_policy_contract(sql: str) -> None:
    contract = json.loads(_SOURCE_POLICY_FIXTURE.read_text(encoding="utf-8"))
    for table, policies in contract["policies"].items():
        for policy in policies:
            assert f"CREATE POLICY {policy} ON {table}" in sql
    for expression in contract["required_expressions"]:
        assert expression in sql
    for table, roles in contract["table_grants"].items():
        for role, privileges in roles.items():
            assert f"GRANT {', '.join(privileges)} ON {table} TO {role};" in sql
    for table, roles in contract["update_columns"].items():
        for role, columns in roles.items():
            if columns:
                update_sql = sql.rsplit(f") ON {table} TO {role};", maxsplit=1)[0].rsplit(
                    "GRANT UPDATE (", maxsplit=1
                )[1]
                assert tuple(column.strip() for column in update_sql.split(",")) == tuple(columns)
            else:
                assert "GRANT UPDATE" not in "\n".join(
                    statement
                    for statement in build_rls_sql()
                    if f"ON {table} TO {role};" in statement
                )


def test_schema_requires_a_positive_vector_dimension() -> None:
    with pytest.raises(BrainValidationError, match="vector_dim must be positive"):
        build_schema_sql(vector_dim=0)


def test_graph_batch_validator_emits_a_terminated_do_block() -> None:
    from contextunity.brain.storage.postgres.schema import (
        build_graph_enrichment_batch_schema_validation_sql,
    )

    sql = build_graph_enrichment_batch_schema_validation_sql()
    assert "END;\n        $$;" in sql


def test_cells_ddl_contains_the_complete_v1_contract() -> None:
    cells = next(
        statement for statement in build_schema_sql(vector_dim=768) if "CREATE TABLE" in statement
    )
    for definition in (
        "content_hash    TEXT NOT NULL",
        "struct_data     JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(struct_data) = 'object')",
        "confidence      DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "visibility      TEXT NOT NULL DEFAULT 'tenant'",
        "updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()",
    ):
        assert definition in cells


def test_synapses_ddl_contains_the_complete_v1_contract_without_compatibility_alter() -> None:
    synapses = next(
        statement
        for statement in build_schema_sql(vector_dim=768)
        if "CREATE TABLE IF NOT EXISTS synapses" in statement
    )
    for definition in (
        "id              UUID PRIMARY KEY DEFAULT gen_random_uuid()",
        "tenant_id       TEXT NOT NULL",
        "agent_id        TEXT NOT NULL",
        "graph_name      TEXT NULL",
        "graph_run_id    TEXT NULL",
        "node_id         TEXT NULL",
        "node_name       TEXT NULL",
        "action_type     TEXT NOT NULL",
        "action_data     JSONB NOT NULL CHECK (jsonb_typeof(action_data) = 'object')",
        "action_data_ref TEXT NULL",
        "context_summary TEXT NULL",
        "thought_trace_ref TEXT NULL",
        "content_hash    TEXT NULL",
        "client_id       TEXT NULL",
        "node_role       TEXT NOT NULL DEFAULT 'worker'",
        "fault_class     TEXT NULL",
        "status          TEXT NOT NULL DEFAULT 'active'",
        "q_action        DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "q_hypothesis    DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "q_relevance     DOUBLE PRECISION NOT NULL DEFAULT 0.5",
        "q_composite     DOUBLE PRECISION GENERATED ALWAYS AS",
        "scope_path      LTREE NULL",
        "embedding       VECTOR(768) NULL",
        "metadata        JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metadata) = 'object')",
        "created_at      TIMESTAMPTZ NOT NULL DEFAULT now()",
        "updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()",
    ):
        assert definition in synapses
    assert "ALTER TABLE" not in synapses


def test_execution_trace_graph_run_unique_index_matches_finalization_conflict_target() -> None:
    schema = "\n".join(build_schema_sql(vector_dim=768))
    assert (
        "CREATE UNIQUE INDEX IF NOT EXISTS execution_traces_tenant_graph_run_uq "
        "ON execution_traces (tenant_id, graph_run_id) WHERE graph_run_id IS NOT NULL;"
    ) in schema


def test_cells_installer_matches_the_explicit_security_contract() -> None:
    _assert_cells_policy_contract("\n".join(build_rls_sql()))


def test_removed_cells_policy_or_grant_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(catalog, "CELLS_POLICIES", catalog.CELLS_POLICIES[1:])
    with pytest.raises(AssertionError):
        _assert_cells_policy_contract("\n".join(build_rls_sql()))


def test_removed_cells_update_grant_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(catalog, "cells_update_grant_sql", lambda: "")
    with pytest.raises(AssertionError):
        _assert_cells_policy_contract("\n".join(build_rls_sql()))


def test_removed_individual_cells_update_column_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        catalog,
        "CELLS_UPDATE_COLUMNS",
        tuple(column for column in catalog.CELLS_UPDATE_COLUMNS if column != "confidence"),
    )
    with pytest.raises(AssertionError):
        _assert_cells_policy_contract("\n".join(build_rls_sql()))


def test_source_lifecycle_installer_and_validator_match_the_explicit_contract() -> None:
    _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))


def test_removed_source_lifecycle_select_policy_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table = "cell_source_revisions"
    monkeypatch.setitem(
        catalog.SOURCE_LIFECYCLE_POLICIES,
        table,
        tuple(
            policy
            for policy in catalog.SOURCE_LIFECYCLE_POLICIES[table]
            if policy.name != f"{table}_tenant_isolation_select"
        ),
    )
    with pytest.raises(AssertionError):
        _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))


def test_removed_source_lifecycle_table_grant_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table = "cell_source_revisions"
    monkeypatch.setitem(
        catalog.SOURCE_LIFECYCLE_TABLE_GRANTS,
        table,
        {
            "brain_app": ("DELETE", "SELECT"),
            "brain_admin": ("SELECT",),
        },
    )
    with pytest.raises(AssertionError):
        _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))


def test_broadened_source_lifecycle_table_grant_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table = "cell_source_revision_cells"
    monkeypatch.setitem(
        catalog.SOURCE_LIFECYCLE_TABLE_GRANTS,
        table,
        {
            "brain_app": ("DELETE", "INSERT", "SELECT", "UPDATE"),
            "brain_admin": ("SELECT",),
        },
    )
    with pytest.raises(AssertionError):
        _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))


def test_removed_cell_sources_policy_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table = "cell_sources"
    monkeypatch.setitem(
        catalog.SOURCE_LIFECYCLE_POLICIES,
        table,
        tuple(
            policy
            for policy in catalog.SOURCE_LIFECYCLE_POLICIES[table]
            if policy.name != "cell_sources_tenant_isolation_select"
        ),
    )
    with pytest.raises(AssertionError):
        _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))


def test_removed_cell_sources_grant_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(catalog.SOURCE_LIFECYCLE_TABLE_GRANTS, "cell_sources", {})
    with pytest.raises(AssertionError):
        _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))


def test_removed_cell_sources_update_column_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(
        catalog.SOURCE_LIFECYCLE_UPDATE_COLUMNS,
        "cell_sources",
        {
            "brain_app": tuple(
                column
                for column in catalog.SOURCE_LIFECYCLE_UPDATE_COLUMNS["cell_sources"]["brain_app"]
                if column != "state"
            ),
            "brain_admin": (),
        },
    )
    with pytest.raises(AssertionError):
        _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))


def test_broadened_cell_sources_application_grant_fails_the_explicit_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(
        catalog.SOURCE_LIFECYCLE_TABLE_GRANTS,
        "cell_sources",
        {
            "brain_app": ("DELETE", "INSERT", "SELECT"),
            "brain_admin": ("SELECT",),
        },
    )
    with pytest.raises(AssertionError):
        _assert_source_lifecycle_policy_contract("\n".join(build_rls_sql()))
