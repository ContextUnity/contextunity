"""Local MCP document embedding lifecycle tests."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.permissions import FORGE_DOCS_WRITER_AGENT_ID, brain_caller_permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import parse_token_string, serialize_token
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBinding, ProjectBound, TokenBuilder
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.jobs.embedding_enrichment_contracts import EmbeddingEnrichmentResult


class _Brain:
    def __init__(self, *, capability: str = "ready") -> None:
        self.capability = capability
        self.claims = 0
        self.embedded: list[tuple[str, str]] = []
        self.closed = False

    async def get_embedding_capability(self, *, tenant_id: str) -> ContextUnitPayload:
        assert tenant_id == "_doc"
        return {
            "status": self.capability,
            "reason_code": "embedding_disabled" if self.capability != "ready" else None,
        }

    async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[ContextUnitPayload]:
        assert tenant_id == "_doc"
        assert limit > 0
        self.claims += 1
        return [{"job_id": "job-1", "lease_id": "lease-1"}]

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> ContextUnitPayload:
        assert tenant_id == "_doc"
        self.embedded.append((job_id, lease_id))
        return {"status": "ready"}

    async def fail_cell_embedding_job(self, **_kwargs: object) -> ContextUnitPayload:
        raise AssertionError("ready jobs must not be failed")

    async def close(self) -> None:
        self.closed = True


def _writer_token(
    *,
    permissions: tuple[str, ...] | None = None,
    allowed_tenants: tuple[str, ...] = ("_doc",),
    user_id: str | None = None,
    agent_id: str = FORGE_DOCS_WRITER_AGENT_ID,
    project_binding: ProjectBinding = PlatformBound(),
    ttl_s: int = 60,
) -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=brain_caller_permissions("forge_docs_writer") if permissions is None else permissions,
        ttl_s=ttl_s,
        project_binding=project_binding,
        allowed_tenants=allowed_tenants,
        user_id=user_id,
        agent_id=agent_id,
    )


def _writer_bearer(token: ContextToken) -> str:
    return serialize_token(token, backend=HmacBackend("platform", "test-secret"))


def test_brain_client_accepts_exact_docs_writer_service_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings
    from contextunity.cli.local.forge import mint_local_forge_docs_service_bearer

    calls: list[str] = []
    bearer = mint_local_forge_docs_service_bearer(platform_secret="minting-secret")
    token = parse_token_string(bearer)
    assert token is not None
    client = object()
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)
    monkeypatch.delenv("CU_PROJECT_SECRET", raising=False)
    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        lambda service: calls.append(service),
    )
    monkeypatch.setattr(
        "contextunity.forge.auth.operator_bearer.resolve_context_token_from_bearer",
        lambda *_args, **_kwargs: pytest.fail("sanitized worker must not resolve a signing verifier"),
    )
    monkeypatch.setattr(
        "contextunity.forge.config.get_config",
        lambda: pytest.fail("sanitized worker must not load Forge verifier configuration"),
    )
    monkeypatch.setattr(
        "contextunity.forge.lab.brain_client.OperatorBrainClient",
        lambda **kwargs: client if kwargs == {"host": "127.0.0.1:50151", "token": token, "bearer": bearer} else None,
    )

    assert (
        doc_embeddings._brain_client(
            "127.0.0.1:50151",
            service_bearer=bearer,
        )
        is client
    )
    assert calls == ["forge"]


@pytest.mark.parametrize(
    "token_factory",
    [
        lambda: _writer_token(permissions=(*brain_caller_permissions("forge_docs_writer"), "admin:all")),
        lambda: _writer_token(allowed_tenants=("_doc", "tenant-a")),
        lambda: _writer_token(allowed_tenants=("tenant-a",)),
        lambda: _writer_token(permissions=()),
        lambda: _writer_token(user_id="operator"),
        lambda: _writer_token(agent_id="local:wrong-agent"),
        lambda: _writer_token(project_binding=ProjectBound("project-a")),
    ],
    ids=["broad", "broad-tenant", "wrong-tenant", "missing", "user", "agent", "binding"],
)
def test_brain_client_rejects_non_exact_docs_writer_service_token(
    monkeypatch: pytest.MonkeyPatch,
    token_factory: Callable[[], ContextToken],
) -> None:
    from contextunity.cli.local import doc_embeddings

    bearer = _writer_bearer(token_factory())
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr(
        "contextunity.forge.lab.brain_client.OperatorBrainClient",
        lambda **_kwargs: pytest.fail("invalid service token must not create a Brain client"),
    )

    with pytest.raises(ConfigurationError, match="exact Forge docs writer"):
        doc_embeddings._brain_client("127.0.0.1:50151", service_bearer=bearer)


def test_brain_client_rejects_missing_or_malformed_service_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings

    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    with pytest.raises(ConfigurationError, match="service bearer"):
        doc_embeddings._brain_client("127.0.0.1:50151", service_bearer="")
    with pytest.raises(ConfigurationError, match="could not be parsed"):
        doc_embeddings._brain_client("127.0.0.1:50151", service_bearer="malformed")


def test_brain_client_rejects_expired_docs_writer_service_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings

    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr(
        "contextunity.forge.lab.brain_client.OperatorBrainClient",
        lambda **_kwargs: pytest.fail("expired service token must not create a Brain client"),
    )

    with pytest.raises(ConfigurationError, match="service bearer is expired"):
        doc_embeddings._brain_client(
            "127.0.0.1:50151",
            service_bearer=_writer_bearer(_writer_token(ttl_s=-1)),
        )


@pytest.mark.asyncio
async def test_doc_embedding_loop_claims_and_embeds_in_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings

    brain = _Brain()
    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda *_args, **_kwargs: brain)
    calls = 0

    async def fake_consume(
        _request: object,
        *,
        brain: object,
        active_guard: object,
    ) -> EmbeddingEnrichmentResult:
        nonlocal calls
        calls += 1
        assert brain is not None
        assert active_guard is None
        return EmbeddingEnrichmentResult(
            status="completed",
            tenant_id="_doc",
            claimed=1,
            ready=1,
        )

    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        fake_consume,
    )

    await doc_embeddings.run_doc_embedding_loop(service_bearer="writer", stop_requested=lambda: calls > 0)

    assert calls == 1
    assert brain.closed is True


@pytest.mark.asyncio
async def test_doc_embedding_loop_surfaces_brain_unavailability_after_readiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings

    brain = _Brain()
    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda *_args, **_kwargs: brain)
    calls = 0

    async def transient_consume(
        _request: object,
        *,
        brain: object,
        active_guard: object,
    ) -> EmbeddingEnrichmentResult:
        nonlocal calls
        calls += 1
        assert brain is not None
        assert active_guard is None
        return EmbeddingEnrichmentResult(status="failed", tenant_id="_doc", reason="brain_unavailable")

    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        transient_consume,
    )
    with pytest.raises(ConfigurationError, match="brain_unavailable"):
        await doc_embeddings.run_doc_embedding_loop(service_bearer="writer")

    assert calls == 1
    assert brain.closed is True


@pytest.mark.asyncio
async def test_doc_embedding_loop_fails_on_first_brain_unavailability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings

    brain = _Brain()
    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda *_args, **_kwargs: brain)
    calls = 0

    async def unavailable(
        _request: object,
        *,
        brain: object,
        active_guard: object,
    ) -> EmbeddingEnrichmentResult:
        nonlocal calls
        calls += 1
        assert brain is not None
        assert active_guard is None
        return EmbeddingEnrichmentResult(status="failed", tenant_id="_doc", reason="brain_unavailable")

    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        unavailable,
    )
    with pytest.raises(ConfigurationError, match="brain_unavailable"):
        await doc_embeddings.run_doc_embedding_loop(service_bearer="writer")

    assert calls == 1
    assert brain.closed is True


def test_jobs_worker_surfaces_writer_contract_failure_to_owning_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from contextunity.cli.local import doc_embeddings, forge_jobs_worker

    expected_contract = f"sha256:{'a' * 64}"
    jobs_worker_cancelled = False
    brain = _Brain()

    async def run_worker(**kwargs: object) -> None:
        nonlocal jobs_worker_cancelled
        on_active = kwargs["on_active"]
        assert callable(on_active)
        on_active()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            jobs_worker_cancelled = True
            raise

    async def reject_changed_contract(
        _request: object,
        *,
        brain: object,
        active_guard: object,
    ) -> EmbeddingEnrichmentResult:
        assert brain is not None
        assert callable(active_guard)
        assert active_guard() is False
        return EmbeddingEnrichmentResult(
            status="failed",
            tenant_id="_doc",
            reason="write_contract_changed",
        )

    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", _writer_bearer(_writer_token()))
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", lambda _contract: lambda: True)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda *_args, **_kwargs: brain)
    monkeypatch.setattr(doc_embeddings, "_background_writer_guard", lambda _context: lambda: False)
    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        reject_changed_contract,
    )

    with pytest.raises(ConfigurationError, match="write_contract_changed"):
        forge_jobs_worker.run_local_forge_jobs_worker()

    assert jobs_worker_cancelled is True
    assert brain.closed is True


def test_jobs_worker_permits_embedding_batch_with_exact_docs_writer_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from contextunity.cli.local import doc_embeddings, forge_jobs_worker

    class BatchObserved(Exception):
        pass

    expected_contract = f"sha256:{'a' * 64}"
    bearer = _writer_bearer(_writer_token())
    brain = _Brain()
    jobs_worker_cancelled = False
    batches = 0

    async def run_worker(**kwargs: object) -> None:
        nonlocal jobs_worker_cancelled
        on_active = kwargs["on_active"]
        assert callable(on_active)
        on_active()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            jobs_worker_cancelled = True
            raise

    def writer_guard(context: object) -> Callable[[], bool]:
        assert getattr(context, "lease_id") == "lease-1"
        return lambda: True

    async def observe_batch(
        _request: object,
        *,
        brain: object,
        active_guard: object,
    ) -> EmbeddingEnrichmentResult:
        nonlocal batches
        assert brain is not None
        assert callable(active_guard)
        assert active_guard() is True
        batches += 1
        raise BatchObserved

    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", bearer)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", lambda _contract: lambda: True)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr(doc_embeddings, "_background_writer_guard", writer_guard)
    monkeypatch.setattr(
        "contextunity.forge.lab.brain_client.OperatorBrainClient",
        lambda **kwargs: (
            brain
            if kwargs["host"] == "127.0.0.1:50151" and kwargs["bearer"] == bearer
            else pytest.fail("exact docs writer bearer must create the embedding client")
        ),
    )
    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        observe_batch,
    )

    with pytest.raises(BatchObserved):
        forge_jobs_worker.run_local_forge_jobs_worker()

    assert batches == 1
    assert jobs_worker_cancelled is True
    assert brain.closed is True


@pytest.mark.asyncio
async def test_doc_embedding_loop_degrades_when_brain_gate_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings

    brain = _Brain(capability="unavailable")
    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda *_args, **_kwargs: brain)
    stops = 0

    async def stop_after_one_sleep(_seconds: float) -> None:
        nonlocal stops
        stops += 1

    monkeypatch.setattr(doc_embeddings.asyncio, "sleep", stop_after_one_sleep)

    await doc_embeddings.run_doc_embedding_loop(service_bearer="writer", stop_requested=lambda: stops > 0)

    assert brain.claims == 0
    assert brain.closed is True


@pytest.mark.asyncio
async def test_embedding_runtime_stops_before_brain_write_when_guard_changes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from types import SimpleNamespace

    import contextunity.worker.config as worker_config
    from contextunity.worker.jobs.embedding_enrichment_contracts import (
        EmbeddingEnrichmentWorkflowRequest,
    )
    from contextunity.worker.jobs.embedding_enrichment_runtime import run_embedding_enrichment

    class GuardedBrain:
        def __init__(self) -> None:
            self.claims = 0
            self.embeds = 0
            self.failures = 0

        async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int):
            self.claims += 1
            return [
                {
                    "job_id": "job-1",
                    "cell_id": "cell-1",
                    "content_hash": "sha256:one",
                    "profile": "default",
                    "lease_id": "lease-1",
                    "attempt": 1,
                }
            ]

        async def embed_claimed_cell(self, **_kwargs: object):
            self.embeds += 1
            return {"status": "ready"}

        async def fail_cell_embedding_job(self, **_kwargs: object):
            self.failures += 1
            return {"status": "failed"}

    monkeypatch.setattr(
        worker_config,
        "get_config",
        lambda: SimpleNamespace(
            embedding_enrichment=SimpleNamespace(
                enabled=True,
                batch_size=1,
                dlq_path=str(tmp_path / "dlq.jsonl"),
            ),
            worker_tenants="tenant-a",
        ),
    )
    decisions = iter((True, False))
    brain = GuardedBrain()

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(
            tenant_id="tenant-a",
            max_attempts=1,
            initial_backoff_seconds=0.1,
        ),
        brain=brain,
        active_guard=lambda: next(decisions),
    )

    assert result.status == "failed"
    assert result.reason == "write_contract_changed"
    assert result.claimed == 1
    assert brain.claims == 1
    assert brain.embeds == 0
    assert brain.failures == 0


@pytest.mark.asyncio
async def test_doc_embedding_loop_propagates_writer_guard_to_each_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings
    from contextunity.core.exceptions import ConfigurationError

    brain = _Brain()

    def guard() -> bool:
        return False

    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda *_args, **_kwargs: brain)
    monkeypatch.setattr(doc_embeddings, "_background_writer_guard", lambda _context: guard)

    async def guarded_consume(
        _request: object,
        *,
        brain: object,
        active_guard: object,
    ) -> EmbeddingEnrichmentResult:
        assert brain is not None
        assert active_guard is guard
        return EmbeddingEnrichmentResult(
            status="failed",
            tenant_id="_doc",
            reason="write_contract_changed",
        )

    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        guarded_consume,
    )

    with pytest.raises(ConfigurationError, match="write_contract_changed"):
        await doc_embeddings.run_doc_embedding_loop(service_bearer="writer")

    assert brain.closed is True
