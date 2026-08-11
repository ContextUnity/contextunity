"""Static release-boundary regressions for the Wave 3 hard cutover."""

import asyncio
import json
import os
import sqlite3
import subprocess
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import grpc
import pytest
import yaml
from contextunity.brain.service.handlers.traces import TraceHandlersMixin
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite.schema import (
    build_core_ddl,
    ensure_cell_source_lifecycle_cells,
    reject_legacy_documentation_for_clean_start,
)
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import PlatformBound, ProjectBound
from contextunity.router.core.exceptions import RouterLLMError
from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.node_executors.agent import make_agent_node
from contextunity.router.cortex.compiler.node_factory import add_compiled_node
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.dispatcher_agent.tool_resolution import dispatcher_tools_for_state
from contextunity.router.cortex.types import GraphState, NodeFunc
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import (
    finalize_runtime_evidence,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import RuntimeEvidenceSetup
from contextunity.router.service.payloads import ExecuteAgentPayload
from langchain_core.runnables import RunnableConfig

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _text(relative: str) -> str:
    return (REPOSITORY_ROOT / relative).read_text(encoding="utf-8")


def test_public_nlp_docs_do_not_reference_removed_legacy_ingestion_owner() -> None:
    docs = _text("website/src/content/docs/brain/nlp.md")
    assert "IngestionService._enrich_metadata" not in docs
    assert "canonical document lifecycle" in docs


class _CompilerProbeGraph:
    def __init__(self) -> None:
        self.nodes: dict[str, NodeFunc] = {}

    def add_node(self, node: str, action: NodeFunc) -> object:
        self.nodes[node] = action
        return action


class _TraceAuthContext:
    def __init__(self) -> None:
        self.code: object | None = None

    async def abort(self, code: object, details: str) -> None:
        self.code = code
        raise grpc.RpcError(details)

    def set_code(self, code: object) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        _ = details

    def set_trailing_metadata(self, metadata: object) -> None:
        _ = metadata

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        return ()


class _TraceAuthService(TraceHandlersMixin):
    def __init__(self, storage: SqliteBrainStore) -> None:
        self.storage = storage


def test_ansible_cutover_is_explicit_ordered_and_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    deploy = _text("infrastructure/scripts/deploy.sh")
    playbook = _text("infrastructure/ansible/playbooks/canonical_document_cutover.yml")
    role = _text("infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml")
    trace_injection = _text("services/router/src/contextunity/router/cortex/compiler/trace_injection.py")
    builder = _text("services/router/src/contextunity/router/cortex/compiler/builder.py")
    finalizer = _text("services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_finalizer.py")
    dispatcher_trace = _text("services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/trace.py")
    reflect = _text("services/router/src/contextunity/router/cortex/compiler/platform_tools/reflect.py")
    node_factory = _text("services/router/src/contextunity/router/cortex/compiler/node_factory.py")
    platform_executor = _text("services/router/src/contextunity/router/cortex/compiler/node_executors/platform.py")
    platform_registry = _text("services/router/src/contextunity/router/cortex/compiler/platform_registry.py")

    assert '"${1:-}" == "canonical-document-cutover"' in deploy
    assert "canonical_document_cutover.yml" in deploy
    assert "rejects partial host limits" in deploy

    ordered_markers = (
        "stop every deployed writer",
        "preflight and stage the release",
        "apply irreversible migration 0031",
        "start and verify Brain first",
        "start, verify, and resume Forge writers",
    )
    offsets = tuple(playbook.index(marker) for marker in ordered_markers)
    assert offsets == tuple(sorted(offsets))
    preflight_command = "contextunity.forge.documentation.preflight"
    assert preflight_command in playbook
    assert playbook.index(preflight_command) < playbook.index("Apply migration 0031")
    assert "DeleteDocumentationCells|delete_documentation_cells" in playbook
    assert "IngestionService|forge_docs_worker|run_local_forge_docs_worker" in playbook
    assert "xargs" not in playbook
    assert "find " not in playbook
    assert "HealthStub" in playbook
    assert "HealthCheckResponse.SERVING" in playbook
    assert "0031_cell_source_lifecycle" in playbook
    assert "Keep Brain stopped after failed startup or verification" in playbook
    assert "Return Brain to the stopped cutover state" in playbook
    assert "ignore_errors" not in role
    probe_graph = _CompilerProbeGraph()
    probe_spec: CompilerNodeSpec = {
        "name": "terminal_trace_probe",
        "type": "tool",
        "tool_binding": "platform:brain_log_execution_trace",
    }
    probe_manifest: ProjectManifest = {}
    probe_defaults = NodeConfig()
    with pytest.raises(PlatformServiceError):
        add_compiled_node(
            probe_graph,
            probe_spec,
            manifest=probe_manifest,
            router_defaults=probe_defaults,
            entry_nodes=set(),
            json_required_nodes=set(),
        )
    assert probe_graph.nodes == {}

    from contextunity.router import core as router_core

    monkeypatch.setattr(
        router_core,
        "get_core_config",
        lambda: SimpleNamespace(router=SimpleNamespace(brain_index_tools=False)),
    )
    from contextunity.router.modules.tools import brain_trace_tools

    assert not hasattr(brain_trace_tools, "log_execution_trace")
    from contextunity.router.service.mixins.execution import runtime_evidence_finalizer

    monkeypatch.setattr(
        runtime_evidence_finalizer,
        "get_core_config",
        lambda: SimpleNamespace(verdict=SimpleNamespace(final_enabled=False)),
    )

    tracer = BrainAutoTracer()
    setup = RuntimeEvidenceSetup(
        metadata={},
        callbacks=[tracer],
        auto_tracer=tracer,
        run_recorder=None,
        context_token=None,
    )

    raw_sentinel = "RAW-CONTENT-MUST-NOT-LEAK"

    async def finalize_gate_off() -> None:
        _ = await finalize_runtime_evidence(
            setup=setup,
            failure=None,
            result={},
            token=ContextToken(token_id="trace-red", allowed_tenants=("tenant-1",)),
            tenant_id="tenant-1",
            params=ExecuteAgentPayload(agent_id="graph-1", input={}),
            metadata={"session_id": "session-1"},
            effective_user_id="user-1",
            graph_name="graph-1",
            wall_ms=1,
            last_user_msg=raw_sentinel,
            guard_result=None,
            execution_input={"messages": []},
        )

    asyncio.run(finalize_gate_off())

    from contextunity.router.modules.tools import discover_all_tools, discover_tools_for_project

    global_names = {tool.name for tool in discover_all_tools()}
    project_names = {tool.name for tool in discover_tools_for_project("project-a")}
    dispatcher_state: GraphState = {
        "metadata": {"project_id": "project-a"},
        "allowed_tools": ["*"],
    }
    wildcard_names = {tool.name for tool in dispatcher_tools_for_state(dispatcher_state)}
    dispatcher_state["allowed_tools"] = ["log_execution_trace"]
    explicit_names = {tool.name for tool in dispatcher_tools_for_state(dispatcher_state)}

    agent_spec: CompilerNodeSpec = {
        "name": "terminal-trace-discovery-probe",
        "type": "agent",
        "tools": ["log_execution_trace"],
        "config": {},
    }
    agent_executor = make_agent_node(agent_spec, {})
    agent_state: GraphState = {
        "metadata": {"project_id": "project-a"},
        "__token__": ContextToken(
            token_id="agent-trace-probe",
            allowed_tenants=("tenant-1",),
        ),
        "messages": [],
    }

    async def run_agent_probe() -> None:
        _ = await agent_executor(agent_state, RunnableConfig())

    compiled_agent_rejected = False
    try:
        asyncio.run(run_agent_probe())
    except (ConfigurationError, RouterLLMError) as error:
        compiled_agent_rejected = isinstance(error, ConfigurationError) and (
            "references unavailable tools" in str(error)
        )

    from contextunity.brain.service.handlers import traces as handler_module

    auth_service = _TraceAuthService(SqliteBrainStore(db_path=str(tmp_path / "trace-auth.sqlite3"), vector_dim=8))
    storage_calls = 0

    async def finalize_execution_trace(*, terminal_trace: dict[str, object]) -> dict[str, object]:
        nonlocal storage_calls
        storage_calls += 1
        return {"trace_id": terminal_trace["trace_id"], "idempotent_replay": False}

    monkeypatch.setattr(auth_service.storage, "finalize_execution_trace", finalize_execution_trace)
    current_binding: ProjectBound | PlatformBound = ProjectBound("project-a")
    monkeypatch.setattr(
        handler_module,
        "extract_token_from_context",
        lambda _ctx: ContextToken(
            token_id="trace-project-binding",
            project_binding=current_binding,
            permissions=(Permissions.TRACE_WRITE,),
            allowed_tenants=("tenant-a",),
        ),
    )
    terminal_trace: dict[str, object] = {
        "schema_version": "contextunity.execution-trace/v3",
        "trace_id": "11111111-1111-4111-8111-111111111111",
        "graph_run_id": "22222222-2222-4222-8222-222222222222",
        "tenant_id": "tenant-a",
        "agent_id": "router-agent",
        "project_id": "project-a",
        "graph_name": "graph-a",
        "terminal_status": "succeeded",
        "terminal_reason": "verified_success",
        "duration_ms": 1,
        "steps": [],
        "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
        "digest": "a" * 64,
    }

    def invoke_terminal_trace() -> bool:
        auth_context = _TraceAuthContext()
        try:
            _ = asyncio.run(
                auth_service.LogTrace(
                    ContextUnit(payload={"terminal_trace": terminal_trace}).to_protobuf(contextunit_pb2),
                    auth_context,
                )
            )
        except grpc.RpcError:
            return auth_context.code == grpc.StatusCode.PERMISSION_DENIED
        return False

    matching_denied = invoke_terminal_trace()
    matching_storage_calls = storage_calls
    terminal_trace["project_id"] = "project-b"
    cross_project_denied = invoke_terminal_trace()
    cross_project_storage_calls = storage_calls
    current_binding = PlatformBound()
    terminal_trace["project_id"] = "project-a"
    platform_denied = invoke_terminal_trace()
    platform_storage_calls = storage_calls

    if (
        "log_execution_trace" in global_names
        or "log_execution_trace" in project_names
        or "log_execution_trace" in wildcard_names
        or "log_execution_trace" in explicit_names
        or not compiled_agent_rejected
        or matching_denied
        or matching_storage_calls != 1
        or not cross_project_denied
        or cross_project_storage_calls != 1
        or not platform_denied
        or platform_storage_calls != 1
    ):
        pytest.fail(
            "brain_upsert: review security closure must hide the legacy writer and "
            "reject cross-project terminal traces before storage"
        )

    assert '"tool_binding": "brain_upsert"' not in trace_injection
    assert '"tool_binding": "brain_log_execution_trace"' not in trace_injection, (
        "brain_upsert: compiler trace injection must not emit a terminal writer binding"
    )
    assert "inject_trace_node(nodes, edges, config)" not in builder
    assert "await finalize_terminal_trace(" in finalizer
    assert 'get_tool("log_execution_trace")' not in dispatcher_trace
    assert 'get_tool("log_execution_trace")' not in reflect
    assert "brain_log_execution_trace" not in node_factory + platform_executor + platform_registry


def test_migration_blocks_preexisting_legacy_source_inventory() -> None:
    migration = _text("services/brain/migrations/versions/0031_cell_source_lifecycle.py")
    postgres_schema = _text("services/brain/src/contextunity/brain/storage/postgres/schema.py")

    assert "_document_source_absence_preflight" in migration
    assert "build_document_clean_start_preflight_sql" in migration
    assert "allow_existing_canonical_lifecycle=False" in migration
    assert "legacy source inventory blocks canonical clean start" in postgres_schema
    assert migration.index("op.execute(_document_source_absence_preflight())") < migration.index(
        "op.execute(_cell_source_schema())"
    )


def test_clean_start_rejects_legacy_documentation_before_any_lifecycle_schema_write() -> None:
    """Both storage bootstraps use the same no-adoption clean-start boundary."""
    migration = _text("services/brain/migrations/versions/0031_cell_source_lifecycle.py")
    postgres_schema = _text("services/brain/src/contextunity/brain/storage/postgres/schema.py")
    postgres_store = _text("services/brain/src/contextunity/brain/storage/postgres/store/base.py")
    sqlite_schema = _text("services/brain/src/contextunity/brain/storage/sqlite/schema.py")
    sqlite_store = _text("services/brain/src/contextunity/brain/storage/sqlite/store.py")

    for source in (postgres_schema, sqlite_schema):
        assert "legacy documentation cells block canonical clean start" in source
        assert "legacy source inventory blocks canonical clean start" in source

    assert migration.index("op.execute(_document_source_absence_preflight())") < migration.index(
        "op.execute(_cell_source_schema())"
    )
    assert "build_document_clean_start_preflight_sql" in postgres_schema
    assert postgres_store.index("build_document_clean_start_preflight_sql(") < postgres_store.index(
        "build_preflight_rename_sql()"
    )
    assert "reject_legacy_documentation_for_clean_start" in sqlite_schema
    assert sqlite_store.index("reject_legacy_documentation_for_clean_start(db)") < sqlite_store.index(
        "apply_preflight_renames(db)"
    )


def test_canonical_cutover_has_no_backup_or_legacy_adoption_path() -> None:
    infrastructure_rules = _text("infrastructure/AGENTS.md")
    deployment = _text("infrastructure/deployment.md")
    playbook = _text("infrastructure/ansible/playbooks/canonical_document_cutover.yml")
    runbook = _text("docs/runbooks/cell-source-migration-and-purge.md")
    canonical_section = " ".join(deployment.split("## Canonical document lifecycle cutover", maxsplit=1)[1].split())

    assert "canonical document clean-start" in infrastructure_rules
    assert "does not create, verify, retain, restore, or require a backup" in canonical_section
    assert "does not adopt, migrate, copy, or preserve legacy documentation data" in canonical_section
    assert "Reject legacy documentation data before canonical schema initialization" in playbook
    assert "does not create, retain, restore, or require a backup" in runbook
    assert "Restore the verified backup" not in runbook


def test_generated_router_api_matches_typed_terminal_trace_signature() -> None:
    api_reference = _text("docs/reference/api/services-router.md")
    owner = api_reference.split(
        "Path: `services/router/src/contextunity/router/service/mixins/execution/trace_persistence.py`",
        maxsplit=1,
    )[1]
    signature = owner.split("### Function `finalize_terminal_trace`", maxsplit=1)[1].split(
        "### Function", maxsplit=1
    )[0]

    assert "terminal_snapshot: TerminalTraceSnapshot" in signature
    assert "-> TraceFinalizationReceipt" in signature
    for removed_parameter in (
        "auto_tracer:",
        "result:",
        "token:",
        "last_user_msg:",
        "execution_input:",
        "error:",
    ):
        assert removed_parameter not in signature


def test_sqlite_clean_start_allows_standalone_manual_document_cell() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE cells (tenant_id TEXT, cell_kind TEXT, source_type TEXT)")
    connection.execute("INSERT INTO cells VALUES ('project-a', 'document', 'manual')")

    reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_full_pre_marker_schema_cannot_hide_legacy_documentation() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE cells (tenant_id TEXT, cell_kind TEXT, source_type TEXT, "
        "source_id TEXT, source_revision_id TEXT, source_record_key TEXT)"
    )
    connection.execute(
        "CREATE TABLE cell_sources (identity_hash TEXT, current_revision_id TEXT, revision_number INTEGER)"
    )
    connection.execute("CREATE TABLE cell_source_revisions (operation_id TEXT, manifest_hash TEXT, result_state TEXT)")
    connection.execute("CREATE TABLE cell_source_revision_cells (revision_id TEXT, record_key TEXT, cell_id TEXT)")
    connection.execute("INSERT INTO cells VALUES ('_doc', 'documentation', 'documentation', NULL, NULL, NULL)")

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy documentation cells block canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_marker_cannot_hide_incomplete_source_contract() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE cells (tenant_id TEXT, cell_kind TEXT, source_type TEXT, "
        "source_id TEXT, source_revision_id TEXT, source_record_key TEXT)"
    )
    connection.execute(
        "CREATE TABLE cell_sources (identity_hash TEXT, current_revision_id TEXT, revision_number INTEGER)"
    )
    connection.execute("CREATE TABLE cell_source_revisions (operation_id TEXT, manifest_hash TEXT, result_state TEXT)")
    connection.execute("CREATE TABLE cell_source_revision_cells (revision_id TEXT, record_key TEXT, cell_id TEXT)")
    connection.execute("CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.execute("INSERT INTO schema_meta VALUES ('canonical_document_clean_start', 'v1')")
    connection.execute("INSERT INTO cell_sources VALUES ('legacy', NULL, 0)")

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_marker_cannot_hide_wrong_canonical_index_shape(tmp_path: Path) -> None:
    db_path = tmp_path / "malformed-canonical-index.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    asyncio.run(store.close())
    with sqlite3.connect(db_path) as connection:
        connection.execute("DROP INDEX idx_cell_sources_lookup")
        connection.execute("CREATE INDEX idx_cell_sources_lookup ON cell_sources (tenant_id, source_key)")

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        _ = SqliteBrainStore(db_path=str(db_path), vector_dim=8)


def test_sqlite_unmarked_empty_partial_lifecycle_rejects() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE cell_sources (source_id TEXT PRIMARY KEY)")

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def _marked_sqlite_lifecycle(
    transform: Callable[[str], str],
) -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    for statement in build_core_ddl():
        connection.execute(transform(statement))
    connection.execute("INSERT INTO schema_meta VALUES ('canonical_document_clean_start', 'v1')")
    return connection


def test_sqlite_marker_rejects_split_composite_foreign_key() -> None:
    canonical = """FOREIGN KEY (tenant_id, source_id, current_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED"""
    split = """FOREIGN KEY (tenant_id) REFERENCES cell_source_revisions(tenant_id),
            FOREIGN KEY (source_id) REFERENCES cell_source_revisions(source_id),
            FOREIGN KEY (current_revision_id) REFERENCES cell_source_revisions(revision_id)"""

    connection = _marked_sqlite_lifecycle(lambda statement: statement.replace(canonical, split))
    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_marker_rejects_partial_same_name_lifecycle_index() -> None:
    connection = _marked_sqlite_lifecycle(
        lambda statement: (
            f"{statement} WHERE 0" if "CREATE INDEX IF NOT EXISTS idx_cell_sources_lookup" in statement else statement
        )
    )
    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_marker_rejects_missing_immutable_manifest_trigger() -> None:
    connection = _marked_sqlite_lifecycle(lambda statement: statement)
    connection.execute("DROP TRIGGER cell_source_revision_cells_no_update")

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_marker_rejects_rebound_lifecycle_check_constraint() -> None:
    connection = _marked_sqlite_lifecycle(
        lambda statement: statement.replace(
            "revision_number              INTEGER NOT NULL CHECK (revision_number >= 1)",
            "revision_number              INTEGER NOT NULL CHECK (revision_number >= 0)",
        )
    )

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_marker_preserves_case_sensitive_lifecycle_literals() -> None:
    connection = _marked_sqlite_lifecycle(
        lambda statement: statement.replace(
            "source_family IN ('ingestion','documentation')",
            "source_family IN ('ingestion','DOCUMENT')",
        )
    )

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_marker_rejects_rebound_cells_lifecycle_column_default() -> None:
    connection = _marked_sqlite_lifecycle(
        lambda statement: statement.replace(
            "source_id          TEXT,",
            "source_id          TEXT DEFAULT 'rogue-source',",
        )
    )

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_clean_start_rejects_reserved_lifecycle_view_name() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE VIEW cell_sources AS SELECT 'shadow' AS source_id")

    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_pre_marker_cells_upgrade_does_not_trust_sql_substrings() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute(
        """
        CREATE TABLE cells (
            id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            user_id TEXT,
            cell_kind TEXT DEFAULT 'concept',
            source_type TEXT,
            source_id TEXT,
            source_revision_id TEXT,
            source_record_key TEXT,
            source_ref TEXT,
            title TEXT,
            content TEXT NOT NULL,
            struct_data TEXT,
            keywords_text TEXT,
            scope_path TEXT,
            content_hash TEXT,
            confidence REAL NOT NULL DEFAULT 0.5,
            visibility TEXT NOT NULL DEFAULT 'tenant',
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now')),
            CHECK ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
                OR (source_id IS NOT NULL AND source_revision_id IS NOT NULL AND source_record_key IS NOT NULL)),
            CHECK ('cell_source_revisions' <> '')
        )
        """
    )
    for statement in build_core_ddl():
        if "CREATE TABLE IF NOT EXISTS cells" not in statement:
            connection.execute(statement)

    ensure_cell_source_lifecycle_cells(connection)

    foreign_keys = connection.execute("PRAGMA foreign_key_list(cells)").fetchall()
    indexes = {str(row[1]) for row in connection.execute("PRAGMA index_list(cells)").fetchall()}
    assert foreign_keys
    assert "idx_cells_source_revision" in indexes


def test_sqlite_marker_rejects_persisted_foreign_key_violation() -> None:
    connection = _marked_sqlite_lifecycle(lambda statement: statement)
    connection.execute(
        """
        INSERT INTO cell_source_revisions (
            revision_id, source_id, tenant_id, revision_number, operation_id,
            command_hash, operation_kind, normalization_profile_id,
            normalization_profile_version, producer_source_type, manifest_hash,
            applied_outcome, result_state, record_count
        ) VALUES (
            'revision-a', 'missing-source', 'tenant-a', 1, 'operation-a',
            'sha256:command', 'ingest', 'knowledge', '1.0.0', 'test',
            'sha256:manifest', 'created', 'active', 0
        )
        """
    )
    with pytest.raises(
        sqlite3.IntegrityError,
        match="legacy source inventory blocks canonical clean start",
    ):
        reject_legacy_documentation_for_clean_start(connection)


def test_sqlite_clean_start_rejects_legacy_documentation_before_lifecycle_schema(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy-documentation.sqlite3"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE cells (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                cell_kind TEXT NOT NULL,
                source_type TEXT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO cells (id, tenant_id, cell_kind, source_type)
            VALUES ('legacy-document', '_doc', 'documentation', 'documentation')
            """
        )

    with pytest.raises(sqlite3.IntegrityError, match="legacy documentation cells block canonical clean start"):
        _ = SqliteBrainStore(db_path=str(db_path), vector_dim=8)

    with sqlite3.connect(db_path) as connection:
        source_columns = connection.execute(
            """
            SELECT name FROM pragma_table_info('cells')
            WHERE name IN ('source_id', 'source_revision_id', 'source_record_key')
            """
        ).fetchall()
        assert source_columns == []
        assert (
            connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'cell_sources'").fetchone()
            is None
        )


def test_sqlite_clean_start_rejects_legacy_source_inventory_before_lifecycle_schema(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy-source-inventory.sqlite3"
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE cell_sources (source_family TEXT NOT NULL)")
        connection.execute("INSERT INTO cell_sources VALUES ('document')")

    with pytest.raises(sqlite3.IntegrityError, match="legacy source inventory blocks canonical clean start"):
        _ = SqliteBrainStore(db_path=str(db_path), vector_dim=8)

    with sqlite3.connect(db_path) as connection:
        assert (
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'cell_source_revisions'"
            ).fetchone()
            is None
        )


def test_compose_blocks_writers_on_preflight_and_migration() -> None:
    compose = _text("docker-compose.yml")

    assert "forge-document-preflight:" in compose
    assert "condition: service_completed_successfully" in compose
    assert 'command: ["alembic", "-c", "alembic.ini", "upgrade", "0031_cell_source_lifecycle"]' in compose
    assert "forge-jobs:" in compose
    assert '["python", "-m", "contextunity.forge", "jobs", "worker"]' in compose
    assert compose.index("forge-document-preflight:") < compose.index("brain-migrate:")
    assert compose.index("brain-migrate:") < compose.index("brain:")
    assert compose.index("brain:") < compose.index("forge-jobs:")


@pytest.mark.parametrize(
    ("arguments", "ansible_limit"),
    [
        (("-l", "cu-brain"), None),
        (("-lcu-brain",), None),
        (("--limit", "cu-brain"), None),
        (("--limit=cu-brain",), None),
        ((), "cu-brain"),
    ],
)
def test_canonical_cutover_rejects_every_partial_host_limit_before_ansible(
    tmp_path: Path,
    arguments: tuple[str, ...],
    ansible_limit: str | None,
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    invocation_log = tmp_path / "ansible-invocations.log"
    fake_ansible = fake_bin / "ansible-playbook"
    fake_ansible.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$ANSIBLE_INVOCATION_LOG"\n',
        encoding="utf-8",
    )
    fake_ansible.chmod(0o755)
    environment = {
        **os.environ,
        "PATH": f"{fake_bin}:{os.environ['PATH']}",
        "ANSIBLE_INVOCATION_LOG": str(invocation_log),
    }
    if ansible_limit is not None:
        environment["ANSIBLE_LIMIT"] = ansible_limit
    else:
        environment.pop("ANSIBLE_LIMIT", None)

    result = subprocess.run(
        [
            str(REPOSITORY_ROOT / "infrastructure/scripts/deploy.sh"),
            "canonical-document-cutover",
            *arguments,
        ],
        cwd=REPOSITORY_ROOT,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 2
    assert "rejects partial host limits" in result.stderr
    assert not invocation_log.exists()


def test_cutover_playbook_rejects_an_incomplete_runtime_host_set() -> None:
    playbook = _text("infrastructure/ansible/playbooks/canonical_document_cutover.yml")

    assert "ansible_play_hosts_all" in playbook
    assert "['cu-brain', 'cu-forge']" in playbook
    assert playbook.index("ansible_play_hosts_all") < playbook.index("Stop installed canonical document writer units")


@pytest.mark.parametrize(
    "service",
    [None, "brain-migrate", "worker", "brain", "forge", "forge-mcp", "forge-jobs"],
)
def test_compose_entrypoint_quiesces_every_document_writer_before_start(
    tmp_path: Path,
    service: str | None,
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    invocation_log = tmp_path / "docker-invocations.log"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$DOCKER_INVOCATION_LOG"\n',
        encoding="utf-8",
    )
    fake_docker.chmod(0o755)
    command = [str(REPOSITORY_ROOT / "scripts/cu-docker.sh"), "start"]
    if service is not None:
        command.append(service)

    result = subprocess.run(
        command,
        cwd=REPOSITORY_ROOT,
        env={
            **os.environ,
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
            "DOCKER_INVOCATION_LOG": str(invocation_log),
        },
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    invocations = invocation_log.read_text(encoding="utf-8").splitlines()
    stop_index = next(index for index, value in enumerate(invocations) if " stop " in value)
    up_index = next(index for index, value in enumerate(invocations) if " up -d" in value)
    assert stop_index < up_index
    stop_invocation = invocations[stop_index]
    for writer in ("forge-jobs", "forge-mcp", "forge", "brain"):
        assert writer in stop_invocation


@pytest.mark.parametrize("failure_mode", ["stop-fails", "writer-remains-running"])
def test_compose_entrypoint_refuses_start_when_writer_quiescence_is_unproven(
    tmp_path: Path,
    failure_mode: str,
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    invocation_log = tmp_path / "docker-invocations.log"
    fake_docker = fake_bin / "docker"
    fake_docker.write_text(
        """#!/bin/sh
printf "%s\\n" "$*" >> "$DOCKER_INVOCATION_LOG"
if [ "$DOCKER_FAILURE_MODE" = "stop-fails" ] && printf "%s" "$*" | grep -q " stop "; then
    exit 19
fi
if [ "$DOCKER_FAILURE_MODE" = "writer-remains-running" ] && printf "%s" "$*" | grep -q " ps --status running "; then
    printf "%s\\n" "forge-jobs"
fi
""",
        encoding="utf-8",
    )
    fake_docker.chmod(0o755)

    result = subprocess.run(
        [str(REPOSITORY_ROOT / "scripts/cu-docker.sh"), "start"],
        cwd=REPOSITORY_ROOT,
        env={
            **os.environ,
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
            "DOCKER_FAILURE_MODE": failure_mode,
            "DOCKER_INVOCATION_LOG": str(invocation_log),
        },
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode != 0
    invocations = invocation_log.read_text(encoding="utf-8").splitlines()
    assert not any(" up -d" in invocation for invocation in invocations)


def test_ansible_deploys_the_canonical_forge_jobs_worker() -> None:
    variables = _text("infrastructure/ansible/inventory/group_vars/all/vars.yml")
    compose = _text("docker-compose.yml")
    unit = _text("infrastructure/ansible/roles/cu_service/templates/extra_contextunity-forge-jobs.service.j2")

    assert "name: contextunity-forge-jobs" in variables
    assert "Requires=contextunity-brain.service" in unit
    assert "contextunity.forge jobs worker" in unit
    assert "LoadCredentialEncrypted=" in unit
    assert "cu_extra_unit_credentials.get(item.name, [])" in unit
    assert "forge_docs_service_bearer" in variables
    assert "forge_docs_service_bearer, value:" in variables
    assert "primary: false" in variables
    assert "credential.primary | default(true)" in _text(
        "infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml"
    )
    assert "FORGE_DOCS_SERVICE_BEARER" in compose


def test_ansible_does_not_deploy_the_local_forge_mcp_server() -> None:
    ansible_root = REPOSITORY_ROOT / "infrastructure/ansible"
    ansible_sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in ansible_root.rglob("*")
        if path.is_file() and path.suffix in {".j2", ".sh", ".yaml", ".yml"}
    )

    variables = _text("infrastructure/ansible/inventory/group_vars/all/vars.yml")
    deploy_one = _text("infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml")
    retirement = _text("infrastructure/ansible/roles/cu_service/tasks/retire_forge_mcp.yml")

    assert "name: contextunity-forge-mcp" not in variables
    assert "extra_contextunity-forge-mcp.service.j2" not in ansible_sources
    assert "retire_forge_mcp.yml" in deploy_one
    assert "ActiveState --value" in retirement
    assert "LoadState --value" in retirement
    assert "UnitFileState --value" in retirement
    assert "failed_when: false" not in retirement


def test_forge_environment_example_contains_only_local_monorepo_roots() -> None:
    example = _text("services/forge/.env.example")

    assert "FORGE_DOC_ROOTS=contextunity/docs" in example
    assert "planner/roadmap" not in example


def test_legacy_document_writer_modules_are_removed() -> None:
    assert not (REPOSITORY_ROOT / "services/brain/src/contextunity/brain/ingest.py").exists()
    assert not (REPOSITORY_ROOT / "packages/cli/src/contextunity/cli/local/forge_docs_worker.py").exists()


def test_tracked_kilo_mcp_config_contains_no_literal_credentials() -> None:
    sensitive = ("SECRET", "TOKEN", "PASSWORD", "API_KEY", "BEARER")
    violations: list[str] = []
    for path in (REPOSITORY_ROOT / ".kilo").rglob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        stack = [payload]
        while stack:
            value = stack.pop()
            if isinstance(value, dict):
                environment = value.get("environment")
                if isinstance(environment, dict):
                    for key, raw in environment.items():
                        credential_key = any(part in key.upper() for part in sensitive)
                        credential_value = (
                            isinstance(raw, str)
                            and len(raw) >= 32
                            and all(char.isalnum() or char in "_-" for char in raw)
                        )
                        if credential_key or credential_value:
                            violations.append(f"{path.relative_to(REPOSITORY_ROOT)}:{key}")
                stack.extend(value.values())
            elif isinstance(value, list):
                stack.extend(value)

    assert not violations


def test_ansible_inventory_parses_canonical_service_structure() -> None:
    inventory = yaml.safe_load(
        _text("infrastructure/ansible/inventory/group_vars/all/vars.yml")
    )

    assert "shield" in inventory["cu_service_config"]
    assert "MCP" not in inventory["cu_service_config"]["forge"]["description"]
    assert "forge_mcp" not in inventory["service_ports"]
    assert "mcp_port" not in _text("infrastructure/ansible/roles/cu_service/templates/forge.yml.j2")


def test_ansible_rotates_encrypted_credentials_atomically() -> None:
    provisioning = _text("infrastructure/ansible/roles/cu_service/tasks/provision_credentials.yml")

    assert "creates:" not in provisioning
    assert 'stdin: "{{ item.value }}"' in provisioning
    assert "stdin_add_newline: false" in provisioning
    assert "decrypt" in provisioning
    assert "cmp -s" in provisioning
    assert "mktemp" in provisioning
    assert "mv -f" in provisioning
    assert "Reject credentials with conflicting values" in provisioning
    assert "existing.get('value', credential.value)" in provisioning


def test_ansible_cutover_legacy_writer_preflight_accepts_canonical_source_and_rejects_legacy_marker(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    (release / "brain" / "src").mkdir(parents=True)
    (release / "core" / "src").mkdir(parents=True)
    canonical_source = release / "core" / "src" / "cell_source.py"
    canonical_source.write_text(
        "class DocumentationPresentation:\n    pass\n",
        encoding="utf-8",
    )
    cutover = yaml.safe_load(
        _text("infrastructure/ansible/playbooks/canonical_document_cutover.yml")
    )
    legacy_writer_task = next(
        task
        for play in cutover
        for task in play.get("tasks", [])
        if task["name"] == "Reject a release containing a legacy document writer"
    )
    playbook = tmp_path / "legacy-writer-preflight.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars": {
                        "cu_install_prefix": f"{release}/",
                        "cu_app_services": ["brain"],
                    },
                    "tasks": [legacy_writer_task],
                }
            ],
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    canonical = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert canonical.returncode == 0, canonical.stdout + canonical.stderr

    (release / "brain" / "src" / "legacy_writer.py").write_text(
        "class DeleteDocumentationCells:\n    pass\n",
        encoding="utf-8",
    )
    legacy = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert legacy.returncode != 0


@pytest.mark.parametrize("configured", [False, True], ids=["default", "override"])
def test_ansible_cutover_migration_uses_configured_credential_store(
    tmp_path: Path,
    configured: bool,
) -> None:
    cutover = yaml.safe_load(
        _text("infrastructure/ansible/playbooks/canonical_document_cutover.yml")
    )
    migration_task = next(
        task
        for play in cutover
        for task in play.get("tasks", [])
        if task["name"]
        == "Reject legacy documentation data before canonical schema initialization (Apply migration 0031)"
    )
    credential_store = tmp_path / "custom-credential-store"
    invocation_log = tmp_path / "systemd-run.log"
    fake_systemd_run = tmp_path / "systemd-run"
    playbook = tmp_path / "cutover-migration.yml"

    fake_systemd_run.write_text(
        "#!/bin/sh\nset -eu\nprintf '%s\\n' \"$*\" > \"$SYSTEMD_RUN_LOG\"\n",
        encoding="utf-8",
    )
    fake_systemd_run.chmod(0o755)
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "environment": {
                        "PATH": f"{tmp_path}:{{{{ lookup('env', 'PATH') }}}}",
                        "SYSTEMD_RUN_LOG": str(invocation_log),
                    },
                    "vars": (
                        {"cu_credential_store_dir": str(credential_store)} if configured else {}
                    ),
                    "tasks": [migration_task],
                }
            ],
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    invocation = invocation_log.read_text(encoding="utf-8")
    expected_store = credential_store if configured else Path("/etc/credstore.encrypted")
    assert f"LoadCredentialEncrypted=postgres_dsn:{expected_store}/postgres_dsn" in invocation


def test_ansible_combined_credentials_fact_redacts_secret_from_verbose_output(
    tmp_path: Path,
) -> None:
    deploy_one = yaml.safe_load(
        _text("infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml")
    )
    credentials_task = next(
        task
        for task in deploy_one
        if task["name"] == "{{ svc }} - Build combined credentials list"
    )
    secret = "credential-value-must-not-appear-in-callback-output"
    playbook = tmp_path / "combined-credentials.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars": {
                        "svc": "brain",
                        "svc_cfg": {"credentials": []},
                        "cu_shared_credentials": [
                            {"name": "cu_project_secret", "value": secret}
                        ],
                    },
                    "tasks": [credentials_task],
                }
            ],
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        ["ansible-playbook", "-vv", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert credentials_task["no_log"] is True
    assert secret not in result.stdout + result.stderr


def test_ansible_credential_rotation_restarts_all_declared_running_consumers(
    tmp_path: Path,
) -> None:
    role = REPOSITORY_ROOT / "infrastructure/ansible/roles/cu_service"
    credential_store = tmp_path / "credentials"
    fake_systemd_creds = tmp_path / "systemd-creds"
    fake_systemctl = tmp_path / "systemctl"
    restart_log = tmp_path / "systemctl.log"
    credentials_log = tmp_path / "systemd-creds.log"
    playbook = tmp_path / "credential-rotation.yml"

    fake_systemd_creds.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "if [ \"$1\" = decrypt ]; then cat \"$2\"; exit 0; fi\n"
        "if [ \"$1\" = encrypt ]; then printf \"%s\\n\" \"$2\" >> \"$SYSTEMD_CREDS_LOG\"; cp \"$3\" \"$4\"; exit 0; fi\n"
        "exit 2\n",
        encoding="utf-8",
    )
    fake_systemd_creds.chmod(0o755)
    fake_systemctl.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYSTEMCTL_LOG"\n',
        encoding="utf-8",
    )
    fake_systemctl.chmod(0o755)

    def run_rotation(
        bearer: str, *, restart_enabled: bool = True
    ) -> subprocess.CompletedProcess[str]:
        playbook.write_text(
            f"""---
- hosts: localhost
  connection: local
  gather_facts: false
  environment:
    PATH: "{tmp_path}:{{{{ lookup('env', 'PATH') }}}}"
    SYSTEMCTL_LOG: "{restart_log}"
    SYSTEMD_CREDS_LOG: "{credentials_log}"
  tasks:
    - ansible.builtin.include_role:
        name: "{role}"
        tasks_from: provision_credentials
  vars:
    cu_app_services: [brain, forge]
    cu_shared_credentials:
      - {{name: cu_project_secret, value: shared-secret}}
    cu_service_config:
      brain:
        credentials: []
      forge:
        credentials:
          - {{name: forge_docs_service_bearer, value: "{bearer}", primary: false}}
        extra_units:
          - {{name: contextunity-forge-jobs}}
    cu_credential_store_dir: "{credential_store}"
    cu_credential_store_owner: "{os.getuid()}"
    cu_credential_store_group: "{os.getgid()}"
    cu_credential_plaintext_tmp_dir: "{tmp_path}"
    cu_systemd_creds_executable: "{fake_systemd_creds}"
    cu_service_restart_enabled: "{str(restart_enabled).lower()}"
""",
            encoding="utf-8",
        )
        return subprocess.run(
            ["ansible-playbook", "-i", "localhost,", str(playbook)],
            cwd=REPOSITORY_ROOT,
            capture_output=True,
            check=False,
            text=True,
        )

    initial = run_rotation("bearer-a")
    assert initial.returncode == 0, initial.stdout + initial.stderr
    assert credentials_log.read_text(encoding="utf-8").splitlines() == [
        "--name=cu_project_secret",
        "--name=forge_docs_service_bearer",
    ]
    initial_restarts = set(restart_log.read_text(encoding="utf-8").splitlines())
    assert initial_restarts == {
        "try-restart contextunity-brain",
        "try-restart contextunity-forge",
        "try-restart contextunity-forge-jobs",
    }
    restart_log.write_text("", encoding="utf-8")
    credentials_log.write_text("", encoding="utf-8")
    rotated = run_rotation("bearer-b")
    assert rotated.returncode == 0, rotated.stdout + rotated.stderr

    restarts = set(restart_log.read_text(encoding="utf-8").splitlines())
    assert restarts == {"try-restart contextunity-forge-jobs"}
    assert credentials_log.read_text(encoding="utf-8").splitlines() == [
        "--name=forge_docs_service_bearer"
    ]

    restart_log.write_text("", encoding="utf-8")
    credentials_log.write_text("", encoding="utf-8")
    disabled = run_rotation("bearer-c", restart_enabled=False)

    assert disabled.returncode == 0, disabled.stdout + disabled.stderr
    assert restart_log.read_text(encoding="utf-8") == ""
    assert credentials_log.read_text(encoding="utf-8").splitlines() == [
        "--name=forge_docs_service_bearer"
    ]


def test_ansible_rejects_conflicting_credential_values_before_provisioning(
    tmp_path: Path,
) -> None:
    role = REPOSITORY_ROOT / "infrastructure/ansible/roles/cu_service"
    credential_store = tmp_path / "credentials"
    fake_systemd_creds = tmp_path / "systemd-creds"
    fake_systemctl = tmp_path / "systemctl"
    restart_log = tmp_path / "systemctl.log"
    playbook = tmp_path / "credential-conflict.yml"

    fake_systemd_creds.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "if [ \"$1\" = decrypt ]; then cat \"$2\"; exit 0; fi\n"
        "if [ \"$1\" = encrypt ]; then cp \"$3\" \"$4\"; exit 0; fi\n"
        "exit 2\n",
        encoding="utf-8",
    )
    fake_systemd_creds.chmod(0o755)
    fake_systemctl.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYSTEMCTL_LOG"\n',
        encoding="utf-8",
    )
    fake_systemctl.chmod(0o755)
    playbook.write_text(
        f"""---
- hosts: localhost
  connection: local
  gather_facts: false
  environment:
    PATH: "{tmp_path}:{{{{ lookup('env', 'PATH') }}}}"
    SYSTEMCTL_LOG: "{restart_log}"
  tasks:
    - ansible.builtin.include_role:
        name: "{role}"
        tasks_from: provision_credentials
  vars:
    cu_app_services: [brain, forge]
    cu_shared_credentials:
      - {{name: cu_project_secret, value: shared-secret}}
    cu_service_config:
      brain:
        credentials: []
      forge:
        credentials:
          - {{name: cu_project_secret, value: conflicting-secret}}
    cu_credential_store_dir: "{credential_store}"
    cu_credential_store_owner: "{os.getuid()}"
    cu_credential_store_group: "{os.getgid()}"
    cu_credential_plaintext_tmp_dir: "{tmp_path}"
    cu_systemd_creds_executable: "{fake_systemd_creds}"
""",
        encoding="utf-8",
    )

    failed = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert failed.returncode != 0
    assert not credential_store.exists()
    assert not restart_log.exists()
    assert "shared-secret" not in failed.stdout + failed.stderr
    assert "conflicting-secret" not in failed.stdout + failed.stderr


@pytest.mark.parametrize(
    ("case", "active_state", "load_state", "unit_file_state", "unit_file_present"),
    [
        ("installed", "inactive", "loaded", "static", True),
        ("enabled", "inactive", "loaded", "enabled", True),
        ("running", "active", "loaded", "enabled", True),
        ("disabled", "inactive", "loaded", "disabled", True),
        ("absent", "unknown", "not-found", "not-found", False),
        ("loaded-but-unlinked", "active", "loaded", "not-found", False),
        ("masked", "inactive", "masked", "masked", True),
    ],
)
def test_ansible_retired_forge_mcp_unit_state_matrix_converges(
    tmp_path: Path,
    case: str,
    active_state: str,
    load_state: str,
    unit_file_state: str,
    unit_file_present: bool,
) -> None:
    role = REPOSITORY_ROOT / "infrastructure/ansible/roles/cu_service"
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    unit_file = tmp_path / "contextunity-forge-mcp.service"
    command_log = tmp_path / "systemctl.log"
    fake_systemctl = tmp_path / "systemctl"
    playbook = tmp_path / f"retire-{case}.yml"
    (state_dir / "active").write_text(active_state, encoding="utf-8")
    (state_dir / "load").write_text(load_state, encoding="utf-8")
    (state_dir / "unit-file").write_text(unit_file_state, encoding="utf-8")
    if unit_file_state == "masked":
        unit_file.symlink_to("/dev/null")
    elif unit_file_present:
        unit_file.write_text("retired", encoding="utf-8")

    fake_systemctl.write_text(
        "#!/bin/sh\n"
        "set -eu\n"
        "printf '%s\\n' \"$*\" >> \"$SYSTEMCTL_LOG\"\n"
        "case \"$1\" in\n"
        "  show)\n"
        "    case \"$3\" in\n"
        "      --property=ActiveState) cat \"$SYSTEMD_STATE/active\" ;;\n"
        "      --property=LoadState) cat \"$SYSTEMD_STATE/load\" ;;\n"
        "      --property=UnitFileState) cat \"$SYSTEMD_STATE/unit-file\" ;;\n"
        "    esac ;;\n"
        "  stop) printf inactive > \"$SYSTEMD_STATE/active\" ;;\n"
        "  disable) printf disabled > \"$SYSTEMD_STATE/unit-file\" ;;\n"
        "  mask)\n"
        "    ln -sf /dev/null \"$SYSTEMD_UNIT_FILE\"\n"
        "    printf masked > \"$SYSTEMD_STATE/load\"\n"
        "    printf masked > \"$SYSTEMD_STATE/unit-file\" ;;\n"
        "  daemon-reload)\n"
        "    if [ ! -e \"$SYSTEMD_UNIT_FILE\" ] && [ ! -L \"$SYSTEMD_UNIT_FILE\" ]; then\n"
        "      printf not-found > \"$SYSTEMD_STATE/load\"\n"
        "      printf not-found > \"$SYSTEMD_STATE/unit-file\"\n"
        "    fi ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    fake_systemctl.chmod(0o755)
    playbook.write_text(
        f"""---
- hosts: localhost
  connection: local
  gather_facts: false
  environment:
    PATH: "{tmp_path}:{{{{ lookup('env', 'PATH') }}}}"
    SYSTEMCTL_LOG: "{command_log}"
    SYSTEMD_STATE: "{state_dir}"
    SYSTEMD_UNIT_FILE: "{unit_file}"
  tasks:
    - ansible.builtin.include_role:
        name: "{role}"
        tasks_from: retire_forge_mcp
  vars:
    cu_retired_forge_mcp_unit_path: "{unit_file}"
""",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (state_dir / "active").read_text(encoding="utf-8") in {"inactive", "unknown"}
    assert (state_dir / "load").read_text(encoding="utf-8") == "masked"
    assert (state_dir / "unit-file").read_text(encoding="utf-8") == "masked"
    assert unit_file.is_symlink()
    assert unit_file.readlink() == Path("/dev/null")
    commands = command_log.read_text(encoding="utf-8").splitlines()
    assert "daemon-reload" in commands
    if active_state in {"active", "failed"}:
        assert "stop contextunity-forge-mcp.service" in commands
    assert "mask contextunity-forge-mcp.service" in commands or unit_file_state == "masked"

    second = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert second.returncode == 0, second.stdout + second.stderr
    assert "changed=0" in second.stdout
