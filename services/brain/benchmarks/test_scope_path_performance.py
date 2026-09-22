"""CP-5A authenticated indexed scope-path SearchCells baseline."""

from __future__ import annotations

import time
from pathlib import Path

import grpc
import pytest
from contextunity.core import ContextToken, brain_pb2_grpc
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.sdk import BrainClient
from contextunity.core.search_cells import SearchScope
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.protocols.cells import CellUpsertInput
from contextunity.brain.storage.sqlite import SqliteBrainStore

_PLATFORM_SECRET = "scope-path-benchmark-secret"
_SAMPLE_COUNT = 20
_P95_INDEX = 18


def _config() -> BrainConfig:
    return BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=_PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic",
            dimension=8,
            space_id="scope-path-benchmark-v1",
        ),
    )


def _reader_token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=("brain:read",),
        ttl_s=60,
        project_binding=ProjectBound("scope-path-benchmark"),
        allowed_tenants=("tenant-a",),
        user_id="benchmark",
        agent_id="scope-path-benchmark",
    )


@pytest.mark.asyncio
@pytest.mark.slow
async def test_exact_scope_path_search_cells_p95_under_10ms_for_50k_cells(tmp_path: Path) -> None:
    config = _config()
    set_core_config(config)
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-benchmark.sqlite3"), vector_dim=8)
    server = grpc.aio.server(
        interceptors=[BrainPermissionInterceptor(shield_url="", config=config)]
    )
    try:
        persisted = await store.upsert_cells(
            tenant_id="tenant-a",
            cells=tuple(
                CellUpsertInput(
                    cell_id=str(index),
                    cell_kind="fact",
                    content=f"scope benchmark marker {index % 500}",
                    source_type="manual",
                    scope_path=f"system.blueprints.s{index % 500}",
                )
                for index in range(50_000)
            ),
        )
        assert len(persisted) == 50_000
        brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(storage=store), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        async with BrainClient(
            host=f"127.0.0.1:{port}",
            token=_reader_token(),
            tenant_id="tenant-a",
            auth_backend=HmacBackend("scope-path-benchmark", project_secret=_PLATFORM_SECRET),
        ) as client:
            warmup = await client.search_cells(
                tenant_id="tenant-a",
                query_text="scope benchmark marker 42",
                scope=SearchScope(mode="exact", path="system.blueprints.s42"),
                limit=1,
                retrieval_strategy="keyword",
            )
            assert warmup.summary.decision == "applied"
            assert len(warmup.require_applied()) == 1

            samples_ms: list[float] = []
            for _ in range(_SAMPLE_COUNT):
                started = time.perf_counter()
                result = await client.search_cells(
                    tenant_id="tenant-a",
                    query_text="scope benchmark marker 42",
                    scope=SearchScope(mode="exact", path="system.blueprints.s42"),
                    limit=1,
                    retrieval_strategy="keyword",
                )
                samples_ms.append((time.perf_counter() - started) * 1_000)
                assert result.summary.decision == "applied"
                assert len(result.require_applied()) == 1

        p95_ms = sorted(samples_ms)[_P95_INDEX]
        print(
            {
                "operation": "search_cells_exact_scope_keyword",
                "p95_ms": p95_ms,
                "target_ms": 10.0,
                "target_met": p95_ms <= 10.0,
                "samples_ms": samples_ms,
            }
        )
        assert p95_ms <= 10.0, {"p95_ms": p95_ms, "samples_ms": samples_ms}
    finally:
        await server.stop(0)
        await store.close()
        reset_core_config()
