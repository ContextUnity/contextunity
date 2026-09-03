"""Worker command behavior tests."""

from __future__ import annotations

from collections.abc import Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import grpc
import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.config import reset_core_config
from contextunity.worker.cli import app
from contextunity.worker.config import reset_config
from typer.testing import CliRunner

_PLATFORM_SECRET = "cli-test-platform-secret"


def _claim_cell_embedding_jobs(
    request: contextunit_pb2.ContextUnit,
    context: object,
) -> contextunit_pb2.ContextUnit:
    _ = request, context
    return ContextUnit(
        payload={
            "jobs": [
                {
                    "job_id": "job-1",
                    "cell_id": "cell-1",
                    "content_hash": "sha256:job-1",
                    "profile": "default",
                    "lease_id": "lease-1",
                    "attempt": 1,
                }
            ]
        }
    ).to_protobuf(contextunit_pb2)


def _embed_claimed_cell(
    request: contextunit_pb2.ContextUnit,
    context: object,
) -> contextunit_pb2.ContextUnit:
    _ = request, context
    return ContextUnit(payload={"status": "ready"}).to_protobuf(contextunit_pb2)


@contextmanager
def _ready_embedding_brain() -> Generator[str, None, None]:
    server = grpc.server(ThreadPoolExecutor(max_workers=1))
    handlers = {
        "ClaimCellEmbeddingJobs": grpc.unary_unary_rpc_method_handler(
            _claim_cell_embedding_jobs,
            request_deserializer=contextunit_pb2.ContextUnit.FromString,
            response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
        ),
        "EmbedClaimedCell": grpc.unary_unary_rpc_method_handler(
            _embed_claimed_cell,
            request_deserializer=contextunit_pb2.ContextUnit.FromString,
            response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
        ),
    }
    server.add_generic_rpc_handlers(
        (grpc.method_handlers_generic_handler("contextunity.brain.BrainService", handlers),)
    )
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        server.stop(grace=None).wait()


@pytest.fixture(autouse=True)
def reset_worker_config() -> Iterator[None]:
    """Prevent cached Worker and shared config from crossing CLI cases."""
    reset_config()
    reset_core_config()
    yield
    reset_config()
    reset_core_config()


def test_embedding_command_runs_local_consume_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_PLATFORM_SECRET", _PLATFORM_SECRET)
    monkeypatch.setenv("WORKER_EMBEDDING_ENRICHMENT_ENABLED", "true")
    monkeypatch.setenv("WORKER_TENANTS", "tenant-a")
    with _ready_embedding_brain() as brain_endpoint:
        monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_endpoint)
        result = CliRunner().invoke(app, ["embedding-enrichment", "--tenant", "tenant-a"])

    assert result.exit_code == 0, result.output
    assert '"tenant_id": "tenant-a"' in result.output
    assert '"claimed": 1' in result.output
    assert '"ready": 1' in result.output


def test_embedding_command_rejects_retry_policy_override() -> None:
    result = CliRunner().invoke(
        app,
        ["embedding-enrichment", "--tenant", "tenant-a", "--max-attempts", "9"],
    )

    assert result.exit_code != 0


def test_embedding_command_requires_explicit_tenant_for_multi_tenant_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WORKER_TENANTS", "tenant-a,tenant-b")
    result = CliRunner().invoke(app, ["embedding-enrichment"])

    assert result.exit_code != 0
    assert "multiple entries" in result.output
