"""In-process Router proof for the config-gated Brain Engram reader."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from contextunity.brain.core.config import load_config, reset_core_config, set_core_config
from contextunity.brain.service.composition import create_brain_server_composition
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.config import (
    get_core_config as get_shared_core_config,
)
from contextunity.core.config import (
    reset_core_config as reset_shared_core_config,
)
from contextunity.core.engrams import EngramQuery
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.types import coerce_compiler_node_spec
from contextunity.router.cortex.types import GraphState, NodeFunc, require_graph_state

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, engram_command, source_cell_id
from tests.integration.brain.engram_test_support import engram_verified_subject

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROJECT_ID = "platform"
_PLATFORM_SECRET = "router-config-resolution-test-secret"


_ROUTER_CONFIG_ENV_NAMES = (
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
    "CU_BRAIN_CELL_EDGES_MAX_ENTRYPOINTS",
    "CU_BRAIN_ENGRAMS_ENABLED",
    "CU_BRAIN_CONFIG_FILE",
    "CU_CONFIG_DIR",
    "CONTEXTUNITY_CONFIG_DIR",
)


def _isolate_config_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Block checkout dotenv values from changing this config-resolution proof."""
    for name in _ROUTER_CONFIG_ENV_NAMES:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", "")


def _write_router_config(path: Path) -> Path:
    path.write_text(
        "debug: true\n"
        "redis:\n"
        "  enabled: false\n"
        "security:\n"
        f"  platform_secret: {_PLATFORM_SECRET}\n"
        "postgres:\n"
        "  vector_dim: 8\n"
        "embeddings:\n"
        "  provider: deterministic\n"
        "  dimension: 8\n"
        "  space_id: router-config-resolution-v1\n"
        "engrams:\n"
        "  enabled: false\n",
        encoding="utf-8",
    )
    return path


def _router_state(token: ContextToken) -> GraphState:
    return require_graph_state(
        {
            "tenant_id": TENANT_ID,
            "messages": [],
            "metadata": {"project_id": _PROJECT_ID},
            "dynamic": {},
            "__token__": token,
        }
    )


def _reader_token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_READ,),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(TENANT_ID,),
        user_id=USER_ID,
        ttl_s=3600.0,
    )


def _engram_node(engram_id: UUID) -> NodeFunc:
    return make_platform_node(
        coerce_compiler_node_spec(
            {
                "name": "brain_get_engram",
                "type": "tool",
                "tool_binding": "brain_get_engram",
                "tool_kind": "platform",
                "config": {"tool_config": {"engram_id": str(engram_id)}},
            }
        ),
        {},
    )


@pytest.mark.asyncio
async def test_router_brain_get_engram_fails_closed_when_yaml_gate_is_off(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A real registered Router reader cannot expose an eligible Engram when off."""
    _isolate_config_environment(monkeypatch)
    config_path = _write_router_config(tmp_path / "brain.yml")
    monkeypatch.setenv("CU_PLATFORM_SECRET", _PLATFORM_SECRET)
    config = load_config(str(config_path))
    assert config.engrams.enabled is False
    config = config.model_copy(update={"local_mode": True})

    set_core_config(config)
    composition = None
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "router-config.sqlite3"), vector_dim=8)
        cell_id = await source_cell_id(store)
        record = await store.curate_engram(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id=_PROJECT_ID,
            command=engram_command(cell_id),
        )
        assert record.eligibility.eligible is True
        before = await store.query_engrams(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id=_PROJECT_ID,
            query=EngramQuery(),
        )

        composition = create_brain_server_composition(config=config, storage=store)
        port = composition.server.add_insecure_port("127.0.0.1:0")
        await composition.server.start()
        reader_token = _reader_token()
        brain_url = f"127.0.0.1:{port}"
        monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_url)
        reset_shared_core_config()
        assert get_shared_core_config().brain_url == brain_url
        reset_shared_core_config()
        set_signing_backend(HmacBackend("platform", project_secret=_PLATFORM_SECRET))
        with pytest.raises(PlatformServiceError, match="disabled by operator policy"):
            await _engram_node(record.engram_id)(_router_state(reader_token), {})

        after = await store.query_engrams(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id=_PROJECT_ID,
            query=EngramQuery(),
        )
        assert after == before
        assert all(item.eligibility.eligible for item in after)
    finally:
        if composition is not None:
            await composition.server.stop(0)
        reset_signing_backend()
        reset_core_config()
        reset_shared_core_config()


@pytest.mark.asyncio
async def test_router_brain_get_engram_defaults_to_tenant_scope_without_project_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verified tenant authority is the default when the tool has no static scope."""
    _isolate_config_environment(monkeypatch)
    monkeypatch.setenv("CU_PLATFORM_SECRET", _PLATFORM_SECRET)
    loaded_config = load_config(str(_write_router_config(tmp_path / "scope-router.yml")))
    config = loaded_config.model_copy(
        update={
            "local_mode": True,
            "engrams": loaded_config.engrams.model_copy(update={"enabled": True}),
        }
    )
    set_core_config(config)
    composition = None
    try:
        store = SqliteBrainStore(db_path=str(tmp_path / "scope-router.sqlite3"), vector_dim=8)
        cell_id = await source_cell_id(store)
        record = await store.curate_engram(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id=_PROJECT_ID,
            command=engram_command(cell_id, markdown="# router secret"),
        )
        composition = create_brain_server_composition(config=config, storage=store)
        port = composition.server.add_insecure_port("127.0.0.1:0")
        await composition.server.start()
        monkeypatch.setenv("CU_BRAIN_GRPC_URL", f"127.0.0.1:{port}")
        reset_shared_core_config()
        set_signing_backend(HmacBackend("platform", project_secret=_PLATFORM_SECRET))
        result = await _engram_node(record.engram_id)(_router_state(_reader_token()), {})
        output = result["final_output"]
        assert is_object_dict(output)
        assert output == {"kind": "markdown", "markdown": record.model_dump(mode="json")}
    finally:
        if composition is not None:
            await composition.server.stop(0)
        reset_signing_backend()
        reset_core_config()
        reset_shared_core_config()
