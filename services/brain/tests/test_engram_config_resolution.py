"""Public Brain config-resolution proof for the default-off Engram gate.

This module proves the Brain composition and curator boundary. The registered
Router ``brain_get_engram`` transport boundary is covered separately by the
in-process integration proof in ``tests/integration_inproc/brain``.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.engrams import EngramCommand, EngramEvidenceUuidRef, EngramKind, EngramQuery
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.search_cells import SearchScope
from pydantic import ValidationError

import contextunity.brain.service.composition as composition_module
from contextunity.brain.core.config import (
    load_config,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.config.providers import PostgresConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.composition import create_brain_server_composition
from contextunity.brain.storage.sqlite import SqliteBrainStore

_RESOLUTION_ENV_NAMES = (
    # Config-dir aliases consumed before the Brain env mapping.
    "CONTEXTUNITY_CONFIG_DIR",
    "CU_CONFIG_DIR",
    "CU_BRAIN_CONFIG_FILE",
    # Exact core SHARED_ENV_MAPPINGS keys and Brain-derived service settings.
    "LOG_LEVEL",
    "LOG_JSON",
    "GRPC_REUSE_PORT",
    "REDIS_ENABLED",
    "REDIS_URL",
    "CU_SERVICE_DEGRADATION_ENABLED",
    "CU_SERVICE_DEGRADATION_ENVIRONMENT",
    "CU_SERVICE_DEGRADATION_SNAPSHOT_TTL_SECONDS",
    "CU_SERVICE_DEGRADATION_REFRESH_INTERVAL_SECONDS",
    "CU_SERVICE_DEGRADATION_CONNECT_TIMEOUT_SECONDS",
    "CU_SERVICE_DEGRADATION_IO_TIMEOUT_SECONDS",
    "CU_SERVICE_DEGRADATION_MAX_ACTIVE_SIGNALS",
    "CU_SERVICE_DEGRADATION_MAX_SNAPSHOT_BYTES",
    "SERVICE_NAME",
    "SERVICE_VERSION",
    "CU_PLATFORM",
    "GRPC_TLS_ENABLED",
    "GRPC_TLS_CA_CERT",
    "GRPC_TLS_CLIENT_CERT",
    "GRPC_TLS_CLIENT_KEY",
    "GRPC_TLS_SERVER_CERT",
    "GRPC_TLS_SERVER_KEY",
    "GRPC_TLS_REQUIRE_CLIENT_AUTH",
    "CU_ROUTER_GRPC_URL",
    "CU_BRAIN_GRPC_URL",
    "CU_SHIELD_GRPC_URL",
    "CU_WORKER_GRPC_URL",
    "TEMPORAL_HOST",
    "CU_MANIFEST_PATH",
    "DEV_MODE",
    "CU_ENABLE_PASSBYREF",
    "CU_PASSBYREF_TTL_SECONDS",
    "CU_PASSBYREF_THRESHOLD_BYTES",
    "CU_BLACKBOARD_PRUNE_INTERVAL_SECONDS",
    "CU_PLATFORM_SECRET",
    "CU_PROJECT_SECRET",
    "BRAIN_HOST",
    "BRAIN_PORT",
    # Exact Brain load_config() env_mappings keys.
    "POSTGRES_DSN",
    "POSTGRES_POOL_MIN_SIZE",
    "POSTGRES_POOL_MAX_SIZE",
    "POSTGRES_RLS_ENABLED",
    "PGVECTOR_DIM",
    "CU_BRAIN_EMBEDDING_PROVIDER",
    "CU_BRAIN_EMBEDDING_PROFILE",
    "CU_BRAIN_EMBEDDING_MODEL",
    "CU_BRAIN_EMBEDDING_DIMENSION",
    "CU_BRAIN_EMBEDDING_ENDPOINT",
    "CU_BRAIN_EMBEDDING_API_KEY",
    "CU_BRAIN_EMBEDDING_DEVICE",
    "CU_BRAIN_EMBEDDING_MODEL_CACHE_DIR",
    "CU_BRAIN_ONNX_INTRA_OP_THREADS",
    "CU_BRAIN_ONNX_CPU_MEM_ARENA",
    "CU_BRAIN_ONNX_MEM_PATTERN",
    "CU_BRAIN_DEBUG",
    "BRAIN_INSTANCE_NAME",
    "BRAIN_SCHEMA",
    "CU_BRAIN_PROJECT_PATH",
    "CU_BRAIN_GRAPH_ENRICHMENT_ENABLED",
    "CU_BRAIN_GRAPH_ENRICHMENT_MAX_NODES",
    "CU_BRAIN_GRAPH_ENRICHMENT_MAX_EDGES",
    "CU_BRAIN_GRAPH_ENRICHMENT_MAX_BATCH_BYTES",
    "CU_BRAIN_GRAPH_ENRICHMENT_LEASE_TTL_SECONDS",
    "CU_BRAIN_GRAPH_ENRICHMENT_MAX_CONCURRENCY",
    "CU_BRAIN_GRAPH_ENRICHMENT_RETRY_LIMIT",
    "CU_BRAIN_SQLITE_PATH",
    "CU_BRAIN_SYNAPSES_ENABLED",
    "CU_BRAIN_SYNAPSES_DECAY_ENABLED",
    "CU_BRAIN_OUTCOME_RESOLVER_ENABLED",
    "CU_BRAIN_OUTCOME_POLICY_VERSION",
    "CU_BRAIN_UDB_ENABLED",
    "CU_BRAIN_UDB_MAX_QUERY_LIMIT",
    "CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED",
    "CU_BRAIN_EMBEDDING_MAX_INPUT_CHARS",
    "CU_BRAIN_EMBEDDING_MAX_PENDING",
    "CU_BRAIN_EMBEDDING_LEASE_SECONDS",
    "CU_BRAIN_READ_BULKHEAD_ENABLED",
    "CU_BRAIN_READ_BULKHEAD_GLOBAL_LIMIT",
    "CU_BRAIN_READ_BULKHEAD_PER_TENANT_LIMIT",
    "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS",
    "CU_BRAIN_READ_BULKHEAD_MAX_QUEUE",
    "CU_BRAIN_READ_BULKHEAD_PER_TENANT_QUEUE_LIMIT",
    "CU_BRAIN_SEARCH_CELLS_ENABLED",
    "CU_BRAIN_SEARCH_CELLS_MAX_DESCENDANT_DEPTH",
    "CU_BRAIN_SOURCE_LIFECYCLE_MAX_RECORDS",
    "CU_BRAIN_SOURCE_LIFECYCLE_MAX_RECORD_BYTES",
    "CU_BRAIN_SOURCE_LIFECYCLE_MAX_REVISION_BYTES",
    "CU_BRAIN_SOURCE_PURGE_ENABLED",
    "CU_BRAIN_SOURCE_PURGE_MAX_DEPENDENCY_ROWS",
    "BRAIN_CELL_EDGES_ENABLED",
    "BRAIN_ENGRAMS_ENABLED",
    "CU_BRAIN_CONSOLIDATION_ENABLED",
    "CU_BRAIN_CELL_EDGES_MAX_ENTRYPOINTS",
    # Unsupported alias held empty for the explicit closed-mapping regression.
    "CU_BRAIN_ENGRAMS_ENABLED",
)


def _clear_resolution_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _RESOLUTION_ENV_NAMES:
        # load_dotenv_chain() is non-overriding: empty sentinels stop checkout
        # .env values from contaminating resolution tests.
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", "")


def test_omitted_pool_mapping_stays_empty_across_dotenv_loading(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An empty sentinel prevents dotenv from restoring an omitted pool override."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=None)

    config = load_config(str(config_path))

    assert os.environ["POSTGRES_POOL_MIN_SIZE"] == ""
    assert config.postgres.pool_min_size == PostgresConfig().pool_min_size


def test_omitted_shared_tls_mapping_stays_empty_across_dotenv_loading(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A shared mapping sentinel prevents dotenv from enabling TLS."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=None)

    config = load_config(str(config_path))

    assert os.environ["GRPC_TLS_ENABLED"] == ""
    assert config.tls_enabled is False


def _write_brain_config(
    path: Path,
    *,
    engrams_enabled: str | None,
    consolidation_enabled: str | None = None,
) -> Path:
    engrams = "" if engrams_enabled is None else f"engrams:\n  enabled: {engrams_enabled}\n"
    consolidation = (
        ""
        if consolidation_enabled is None
        else f"consolidation:\n  enabled: {consolidation_enabled}\n"
    )
    path.write_text(
        "debug: true\n"
        "postgres:\n"
        "  vector_dim: 8\n"
        "embeddings:\n"
        "  provider: deterministic\n"
        "  dimension: 8\n"
        "  space_id: config-resolution-test-v1\n"
        f"{engrams}"
        f"{consolidation}",
        encoding="utf-8",
    )
    return path


def test_consolidation_gate_defaults_off_and_resolves_yaml_or_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The Brain-owned C0 gate is explicit and defaults closed."""
    _clear_resolution_environment(monkeypatch)
    default_path = _write_brain_config(tmp_path / "default.yml", engrams_enabled=None)
    assert load_config(str(default_path)).consolidation.enabled is False

    yaml_path = _write_brain_config(
        tmp_path / "yaml.yml", engrams_enabled=None, consolidation_enabled="true"
    )
    assert load_config(str(yaml_path)).consolidation.enabled is True

    environment_path = _write_brain_config(tmp_path / "environment.yml", engrams_enabled=None)
    monkeypatch.setenv("CU_BRAIN_CONSOLIDATION_ENABLED", "true")
    assert load_config(str(environment_path)).consolidation.enabled is True


def _engram_command(cell_id: UUID) -> EngramCommand:
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# Config-resolved Engram\n",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


async def _source_cell_id(store: SqliteBrainStore) -> UUID:
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="config-resolution-source"),
            scope_path="tenant_a.config_resolution",
            visibility="user",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="source:1",
                    search_text="config resolution source material",
                    presentation=KnowledgePresentation(filename="config-resolution.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id="tenant-a",
        source_id=created.source_id,
        source_revision_id=created.revision_id,
    )
    return snapshot.members[0].manifest_cell_id


@pytest.mark.asyncio
async def test_absent_setting_composes_default_off_and_does_not_mutate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    """An omitted setting reaches Brain composition as a closed gate."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=None)
    config = load_config(str(config_path))
    assert config.engrams.enabled is False

    set_core_config(config)
    composition = None
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "absent.sqlite3"), vector_dim=8)
        composition = create_brain_server_composition(config=config, storage=store)
        subject = engram_subject_factory("tenant-a", "user-a", "project-a")
        with pytest.raises(BrainValidationError, match="disabled by operator policy"):
            await composition.service.engram_curator.curate_engram_candidate(
                subject=subject,
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                command=_engram_command(uuid4()),
            )
        assert (
            await store.query_engrams(
                subject=subject,
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                query=EngramQuery(),
            )
            == ()
        )
        with pytest.raises(BrainValidationError, match="disabled by operator policy"):
            await composition.service.engram_curator.query_engrams(
                subject=subject,
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                query=EngramQuery(),
            )
        with pytest.raises(BrainValidationError, match="disabled by operator policy"):
            await composition.service.engram_curator.get_engram(
                subject=subject,
                tenant_id="tenant-a",
                user_id="user-a",
                project_id="project-a",
                engram_id=str(uuid4()),
                scope=SearchScope(mode="tenant"),
            )
    finally:
        if composition is not None:
            await composition.server.stop(0)
        reset_core_config()


@pytest.mark.asyncio
async def test_canonical_yaml_enables_curation_through_brain_composition(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    """A valid canonical YAML value configures the composed curator gate."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled="true")
    config = load_config(str(config_path))
    assert config.engrams.enabled is True

    set_core_config(config)
    composition = None
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "yaml-enabled.sqlite3"), vector_dim=8)
        composition = create_brain_server_composition(config=config, storage=store)
        cell_id = await _source_cell_id(store)
        subject = engram_subject_factory("tenant-a", "user-a", "project-a")
        record = await composition.service.engram_curator.curate_engram_candidate(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_engram_command(cell_id),
        )
        assert record.linked_cell_ids == (cell_id,)
        assert await store.query_engrams(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            query=EngramQuery(),
        ) == (record,)
    finally:
        if composition is not None:
            await composition.server.stop(0)
        reset_core_config()


@pytest.mark.asyncio
async def test_brain_env_enables_curation_through_brain_composition(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    """The approved environment source enables the composed curator gate."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=None)
    monkeypatch.setenv("BRAIN_ENGRAMS_ENABLED", "true")
    config = load_config(str(config_path))
    assert config.engrams.enabled is True

    set_core_config(config)
    composition = None
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "env-enabled.sqlite3"), vector_dim=8)
        composition = create_brain_server_composition(config=config, storage=store)
        cell_id = await _source_cell_id(store)
        subject = engram_subject_factory("tenant-a", "user-a", "project-a")
        record = await composition.service.engram_curator.curate_engram_candidate(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=_engram_command(cell_id),
        )
        assert await store.query_engrams(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            query=EngramQuery(),
        ) == (record,)
    finally:
        if composition is not None:
            await composition.server.stop(0)
        reset_core_config()


def test_unsupported_cu_env_does_not_enable_engrams(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The closed C0 mapping ignores the unsupported CU-prefixed variable."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=None)
    monkeypatch.setenv("CU_BRAIN_ENGRAMS_ENABLED", "true")

    assert load_config(str(config_path)).engrams.enabled is False


def _assert_invalid_config_does_not_construct_composition(
    monkeypatch: pytest.MonkeyPatch,
    expected_exception: type[Exception] | tuple[type[Exception], ...],
) -> None:
    class _UnexpectedService:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs
            raise AssertionError("invalid config must not construct BrainService or storage")

    monkeypatch.setattr(composition_module, "BrainService", _UnexpectedService)
    reset_core_config()
    try:
        with pytest.raises(expected_exception):
            _ = composition_module.create_production_brain_server_composition()
    finally:
        reset_core_config()


@pytest.mark.parametrize("invalid_value", ["not-a-bool", "[]"])
def test_invalid_yaml_fails_before_public_brain_composition_or_storage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, invalid_value: str
) -> None:
    """Invalid gate values fail during public config resolution."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=invalid_value)
    monkeypatch.setenv("CU_BRAIN_CONFIG_FILE", str(config_path))

    _assert_invalid_config_does_not_construct_composition(monkeypatch, ValidationError)


@pytest.mark.parametrize("invalid_value", ["not-a-bool", "[]"])
def test_invalid_env_fails_before_public_brain_composition_or_storage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, invalid_value: str
) -> None:
    """Invalid environment gate values reject before Brain construction."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=None)
    monkeypatch.setenv("CU_BRAIN_CONFIG_FILE", str(config_path))
    monkeypatch.setenv("BRAIN_ENGRAMS_ENABLED", invalid_value)

    _assert_invalid_config_does_not_construct_composition(monkeypatch, ValidationError)


@pytest.mark.parametrize(("yaml_enabled", "env_enabled"), [("true", "false"), ("false", "true")])
def test_conflicting_c0_sources_fail_before_public_brain_composition_or_storage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, yaml_enabled: str, env_enabled: str
) -> None:
    """Contradictory C0 values must not silently use generic env precedence."""
    _clear_resolution_environment(monkeypatch)
    config_path = _write_brain_config(tmp_path / "brain.yml", engrams_enabled=yaml_enabled)
    monkeypatch.setenv("CU_BRAIN_CONFIG_FILE", str(config_path))
    monkeypatch.setenv("BRAIN_ENGRAMS_ENABLED", env_enabled)

    _assert_invalid_config_does_not_construct_composition(monkeypatch, ConfigurationError)


def test_legacy_config_dir_conflict_fails_before_public_brain_composition(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The canonical legacy config-dir alias participates in C0 conflict checks."""
    _clear_resolution_environment(monkeypatch)
    legacy_config_dir = tmp_path / "legacy-config"
    legacy_config_dir.mkdir()
    _write_brain_config(legacy_config_dir / "brain.yml", engrams_enabled="true")
    monkeypatch.setenv("CONTEXTUNITY_CONFIG_DIR", str(legacy_config_dir))
    monkeypatch.setenv("BRAIN_ENGRAMS_ENABLED", "false")

    _assert_invalid_config_does_not_construct_composition(monkeypatch, ConfigurationError)
