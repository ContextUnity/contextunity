"""Observable contracts for the local Forge document embedding consumer."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.permissions import FORGE_DOCS_WRITER_AGENT_ID, brain_caller_permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBinding, ProjectBound, TokenBuilder
from contextunity.core.types import ContextUnitPayload
from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext
from contextunity.worker.jobs.embedding_enrichment_contracts import (
    EmbeddingBrainClient,
    EmbeddingEnrichmentResult,
    EmbeddingEnrichmentWorkflowRequest,
)


class _Brain(EmbeddingBrainClient):
    def __init__(self, *, capability: str = "ready") -> None:
        self.capability = capability
        self.claims = 0
        self.closed = False

    async def get_embedding_capability(self, *, tenant_id: str) -> ContextUnitPayload:
        assert tenant_id == "_doc"
        return {"status": self.capability}

    async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[ContextUnitPayload]:
        assert tenant_id == "_doc"
        assert limit > 0
        self.claims += 1
        return []

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> ContextUnitPayload:
        return {"status": "ready", "job_id": job_id, "lease_id": lease_id, "tenant_id": tenant_id}

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> ContextUnitPayload:
        raise AssertionError(f"unexpected failure write: {tenant_id}/{job_id}/{lease_id}/{error_code}")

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


def _install_brain_factory(monkeypatch: pytest.MonkeyPatch, brain: _Brain) -> None:
    def create_brain(*, host: str, token: ContextToken, bearer: str) -> _Brain:
        assert host == "127.0.0.1:50151"
        assert bearer
        assert token.agent_id == FORGE_DOCS_WRITER_AGENT_ID
        return brain

    monkeypatch.setattr("contextunity.forge.lab.brain_client.OperatorBrainClient", create_brain)


def _install_runtime_result(
    monkeypatch: pytest.MonkeyPatch,
    result: EmbeddingEnrichmentResult,
    *,
    observed_guards: list[Callable[[], bool] | None] | None = None,
) -> None:
    async def consume(
        _request: EmbeddingEnrichmentWorkflowRequest,
        *,
        brain: EmbeddingBrainClient,
        active_guard: Callable[[], bool] | None,
    ) -> EmbeddingEnrichmentResult:
        assert brain is not None
        if observed_guards is not None:
            observed_guards.append(active_guard)
        return result

    monkeypatch.setattr("contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment", consume)


@pytest.mark.asyncio
async def test_doc_embedding_loop_accepts_exact_docs_writer_bearer_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop

    brain = _Brain()
    _install_brain_factory(monkeypatch, brain)
    _install_runtime_result(
        monkeypatch,
        EmbeddingEnrichmentResult(status="completed", tenant_id="_doc", claimed=1, ready=1),
    )
    batches = 0

    def stop_after_batch() -> bool:
        nonlocal batches
        batches += 1
        return batches > 1

    await run_doc_embedding_loop(
        brain_url="127.0.0.1:50151",
        service_bearer=_writer_bearer(_writer_token()),
        stop_requested=stop_after_batch,
    )

    assert batches == 2
    assert brain.closed is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "token",
    [
        _writer_token(permissions=(*brain_caller_permissions("forge_docs_writer"), "admin:all")),
        _writer_token(allowed_tenants=("_doc", "tenant-a")),
        _writer_token(allowed_tenants=("tenant-a",)),
        _writer_token(permissions=()),
        _writer_token(user_id="operator"),
        _writer_token(agent_id="local:wrong-agent"),
        _writer_token(project_binding=ProjectBound("project-a")),
    ],
    ids=["broad", "broad-tenant", "wrong-tenant", "missing", "user", "agent", "binding"],
)
async def test_doc_embedding_loop_rejects_non_exact_docs_writer_bearer(
    monkeypatch: pytest.MonkeyPatch,
    token: ContextToken,
) -> None:
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop

    _install_brain_factory(monkeypatch, _Brain())

    with pytest.raises(ConfigurationError, match="exact Forge docs writer"):
        await run_doc_embedding_loop(brain_url="127.0.0.1:50151", service_bearer=_writer_bearer(token))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("bearer", "message"),
    [
        ("", "service bearer"),
        ("malformed", "could not be parsed"),
        (_writer_bearer(_writer_token(ttl_s=-1)), "expired"),
    ],
    ids=["missing", "malformed", "expired"],
)
async def test_doc_embedding_loop_rejects_unusable_docs_writer_bearer(
    monkeypatch: pytest.MonkeyPatch,
    bearer: str,
    message: str,
) -> None:
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop

    _install_brain_factory(monkeypatch, _Brain())

    with pytest.raises(ConfigurationError, match=message):
        await run_doc_embedding_loop(brain_url="127.0.0.1:50151", service_bearer=bearer)


@pytest.mark.asyncio
async def test_doc_embedding_loop_rejects_brain_unavailability_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop

    brain = _Brain()
    _install_brain_factory(monkeypatch, brain)
    _install_runtime_result(
        monkeypatch,
        EmbeddingEnrichmentResult(status="failed", tenant_id="_doc", reason="brain_unavailable"),
    )

    with pytest.raises(ConfigurationError, match="brain_unavailable"):
        await run_doc_embedding_loop(brain_url="127.0.0.1:50151", service_bearer=_writer_bearer(_writer_token()))

    assert brain.closed is True


@pytest.mark.asyncio
async def test_doc_embedding_loop_degrades_without_claiming_and_closes_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop

    brain = _Brain(capability="unavailable")
    _install_brain_factory(monkeypatch, brain)
    sleeps = 0

    async def bounded_sleep(seconds: float) -> None:
        nonlocal sleeps
        assert seconds == 0.25
        sleeps += 1

    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.asyncio.sleep", bounded_sleep)
    await run_doc_embedding_loop(
        brain_url="127.0.0.1:50151",
        service_bearer=_writer_bearer(_writer_token()),
        stop_requested=lambda: sleeps > 0,
    )

    assert brain.claims == 0
    assert brain.closed is True


@pytest.mark.asyncio
async def test_doc_embedding_loop_propagates_public_writer_guard_to_each_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop
    from contextunity.cli.local.mcp_brain_runtime import runtime_write_contract_fingerprint

    expected_contract = runtime_write_contract_fingerprint()
    context = LocalMcpWriteContractContext(runtime_state_path=Path("/runtime/state.json"), lease_id="lease-1")
    brain = _Brain()
    observed_guards: list[Callable[[], bool] | None] = []

    def authorize_writer(context_arg: LocalMcpWriteContractContext | None = None) -> str | None:
        assert context_arg == context
        return expected_contract

    _install_brain_factory(monkeypatch, brain)
    _install_runtime_result(
        monkeypatch,
        EmbeddingEnrichmentResult(status="completed", tenant_id="_doc", claimed=1, ready=1),
        observed_guards=observed_guards,
    )
    monkeypatch.setattr("contextunity.forge.mcp.write_contract.require_local_mcp_write_contract", authorize_writer)

    batches = 0

    def stop_after_batch() -> bool:
        nonlocal batches
        batches += 1
        return batches > 1

    await run_doc_embedding_loop(
        brain_url="127.0.0.1:50151",
        service_bearer=_writer_bearer(_writer_token()),
        stop_requested=stop_after_batch,
        write_contract_context=context,
    )

    assert len(observed_guards) == 1
    assert observed_guards[0] is not None
    assert observed_guards[0]() is True
    assert brain.closed is True


@pytest.mark.asyncio
async def test_embedding_runtime_stops_before_brain_write_when_guard_changes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import contextunity.worker.config as worker_config
    from contextunity.worker.jobs.embedding_enrichment_runtime import run_embedding_enrichment

    class GuardedBrain(EmbeddingBrainClient):
        def __init__(self) -> None:
            self.claims = 0
            self.embeds = 0
            self.failures = 0

        async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[ContextUnitPayload]:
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

        async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> ContextUnitPayload:
            self.embeds += 1
            return {"status": "ready"}

        async def fail_cell_embedding_job(
            self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
        ) -> ContextUnitPayload:
            self.failures += 1
            return {"status": "failed"}

    monkeypatch.setattr(
        worker_config,
        "get_config",
        lambda: SimpleNamespace(
            embedding_enrichment=SimpleNamespace(enabled=True, batch_size=1, dlq_path=str(tmp_path / "dlq.jsonl")),
            worker_tenants="tenant-a",
        ),
    )
    decisions = iter((True, False))
    brain = GuardedBrain()

    result = await run_embedding_enrichment(
        EmbeddingEnrichmentWorkflowRequest(tenant_id="tenant-a", max_attempts=1, initial_backoff_seconds=0.1),
        brain=brain,
        active_guard=lambda: next(decisions),
    )

    assert result.status == "failed"
    assert result.reason == "write_contract_changed"
    assert result.claimed == 1
    assert brain.claims == 1
    assert brain.embeds == 0
    assert brain.failures == 0


def test_jobs_worker_cancels_worker_after_embedding_failure_and_hands_off_writer_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    expected_contract = f"sha256:{'a' * 64}"
    worker_cancelled = False
    bearer = _writer_bearer(_writer_token())
    expected_context = LocalMcpWriteContractContext(runtime_state_path=Path("/runtime/state.json"), lease_id="lease-1")

    async def run_worker(**kwargs: object) -> None:
        nonlocal worker_cancelled
        on_active = kwargs["on_active"]
        assert callable(on_active)
        on_active()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            worker_cancelled = True
            raise

    async def reject_embedding_loop(
        *,
        brain_url: str | None = None,
        stop_requested: Callable[[], bool] | None = None,
        on_ready: Callable[[], None] | None = None,
        service_bearer: str,
        write_contract_context: LocalMcpWriteContractContext | None = None,
    ) -> None:
        assert brain_url == "127.0.0.1:50151"
        assert service_bearer == bearer
        assert write_contract_context == expected_context
        assert stop_requested is None
        assert on_ready is None
        raise ConfigurationError("write_contract_changed")

    def active_worker_guard(_contract: str) -> Callable[[], bool]:
        return lambda: True

    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", bearer)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", active_worker_guard)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.run_doc_embedding_loop", reject_embedding_loop)

    with pytest.raises(ConfigurationError, match="write_contract_changed"):
        forge_jobs_worker.run_local_forge_jobs_worker()

    assert worker_cancelled is True
