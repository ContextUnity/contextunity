"""Documentation-job Brain failure classification regressions."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import grpc
import pytest
from contextunity.core.exceptions import PlatformServiceError

from contextunity.forge.documentation import execution as documentation_execution
from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.documentation.sources import DiscoveredDoc
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(tmp_path: Path) -> LocalWorkspace:
    cache_dir = tmp_path / "workspace-1"
    cache_dir.mkdir()
    return LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache_dir,
        workspace_id="workspace-1",
        instance_token="fixture-instance",
    )


def _identity(value: bytes) -> bytes:
    return value


async def _inproc_rpc_error(status: grpc.StatusCode) -> grpc.aio.AioRpcError:
    async def abort_request(
        _request: bytes, context: grpc.aio.ServicerContext[bytes, bytes]
    ) -> bytes:
        await context.abort(status, "expected transport failure")

    server = grpc.aio.server()
    server.add_generic_rpc_handlers(
        (
            grpc.method_handlers_generic_handler(
                "documentation.failure",
                {"Classify": grpc.unary_unary_rpc_method_handler(abort_request)},
            ),
        )
    )
    port = server.add_insecure_port("127.0.0.1:0")
    assert port != 0
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    try:
        call = channel.unary_unary(
            "/documentation.failure/Classify",
            request_serializer=_identity,
            response_deserializer=_identity,
        )
        with pytest.raises(grpc.aio.AioRpcError) as captured:
            await call(b"")
        return captured.value
    finally:
        await channel.close()
        await server.stop(grace=None)


@pytest.mark.parametrize(
    ("status", "retryable"),
    [
        (grpc.StatusCode.UNAVAILABLE, True),
        (grpc.StatusCode.DEADLINE_EXCEEDED, True),
        (grpc.StatusCode.INTERNAL, False),
    ],
)
def test_only_selected_grpc_transport_causes_are_retryable(
    status: grpc.StatusCode, retryable: bool
) -> None:
    rpc_error = asyncio.run(_inproc_rpc_error(status))
    try:
        raise PlatformServiceError("Brain transport failure") from rpc_error
    except PlatformServiceError as error:
        classified = documentation_execution.classify_brain_ingest_error(error)

    assert classified.error_code == "documentation_brain_ingest_failed"
    assert classified.retryable is retryable


def test_stale_brain_source_revision_terminally_fails_without_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    source = workspace.root / "docs" / "adr" / "0019.md"
    source.parent.mkdir(parents=True)
    source.write_text("# ADR 0019\n", encoding="utf-8")
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:adr-0019",
        revision="request-revision",
        payload={
            "service": None,
            "force": False,
            "paths": ["docs/adr/0019.md"],
            "deleted_source_paths": [],
        },
    )
    ingests = 0

    class Brain:
        async def ingest_document(self, *, command: object) -> object:
            nonlocal ingests
            ingests += 1
            raise PlatformServiceError(
                "Brain source is already active",
                upstream_error_code="BRAIN_STALE_SOURCE_REVISION",
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain]:
        yield Brain()

    def discover_docs_for_refresh(
        _service: str | None, _paths: list[str] | None
    ) -> list[DiscoveredDoc]:
        return [
            {
                "rel_path": "docs/adr/0019.md",
                "path": str(source),
                "service": "contextunity.docs",
                "source_group": "contextunity.docs",
            }
        ]

    monkeypatch.setattr(
        documentation_jobs.ingestion, "discover_docs_for_refresh", discover_docs_for_refresh
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: SimpleNamespace(librarian_max_file_bytes=1024, monorepo_path=workspace.root),
    )
    monkeypatch.setattr(documentation_jobs.ingestion, "documentation_tenant", lambda: "_doc")
    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", open_brain)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "brain_stale_source_revision"
    assert ingests == 1
    assert (
        repository.latest_document_lifecycle_receipt(
            workspace_id=workspace.workspace_id,
            document_key=f"forge:{workspace.workspace_id}:docs/adr/0019.md",
        )
        is None
    )


def test_delete_stale_brain_source_revision_preserves_active_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.delete.v1",
        resource_key="docs:delete",
        revision="request-revision",
        payload={"source_paths": ["docs/old.md"]},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    document_key = f"forge:{workspace.workspace_id}:docs/old.md"
    active_revision = str(uuid4())
    repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": document_key,
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(uuid4()),
            "revision_id": active_revision,
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    expected_active_receipt = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=document_key,
    )
    assert expected_active_receipt is not None

    class Brain:
        async def delete_document(self, *, command: object) -> object:
            raise PlatformServiceError(
                "Brain source is already newer",
                upstream_error_code="BRAIN_STALE_SOURCE_REVISION",
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain]:
        yield Brain()

    monkeypatch.setattr(documentation_execution.ingestion, "open_brain_for_refresh", open_brain)

    with pytest.raises(ForgeJobHandlerError) as error:
        asyncio.run(
            documentation_execution.delete_source(
                "docs/old.md",
                workspace,
                claim=claim,
                repository=repository,
            )
        )

    assert error.value.error_code == "brain_stale_source_revision"
    assert error.value.retryable is False
    receipt = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=document_key,
    )
    assert receipt == expected_active_receipt
    assert queued["job_id"] == claim["job_id"]
