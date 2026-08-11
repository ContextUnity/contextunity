"""Local MCP document embedding lifecycle tests."""

from __future__ import annotations

import pytest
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


def test_brain_client_activates_local_forge_verifier_before_parsing_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from contextunity.cli.local import doc_embeddings

    calls: list[str] = []
    token = object()
    client = object()

    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        lambda service: calls.append(service),
    )
    monkeypatch.setattr(
        "contextunity.core.operator_credentials.load_profile_token",
        lambda: "local-bearer",
    )
    monkeypatch.setattr(
        "contextunity.forge.config.get_config",
        lambda: SimpleNamespace(),
    )

    def resolve(bearer: str, _config: object) -> object:
        assert calls == ["forge"]
        assert bearer == "local-bearer"
        return token

    monkeypatch.setattr(
        "contextunity.forge.auth.operator_bearer.resolve_context_token_from_bearer",
        resolve,
    )
    monkeypatch.setattr(
        "contextunity.forge.lab.brain_client.OperatorBrainClient",
        lambda **kwargs: (
            client if kwargs == {"host": "127.0.0.1:50151", "token": token, "bearer": "local-bearer"} else None
        ),
    )

    assert doc_embeddings._brain_client("127.0.0.1:50151") is client


@pytest.mark.asyncio
async def test_doc_embedding_loop_claims_and_embeds_in_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings

    brain = _Brain()
    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda: brain)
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

    await doc_embeddings.run_doc_embedding_loop(stop_requested=lambda: calls > 0)

    assert calls == 1
    assert brain.closed is True


def test_embedding_thread_stop_observes_writer_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    import threading

    from contextunity.cli.local import doc_embeddings

    fail = threading.Event()
    exited = threading.Event()

    async def failed_loop(**kwargs: object) -> None:
        on_ready = kwargs["on_ready"]
        assert callable(on_ready)
        on_ready()
        try:
            await asyncio.to_thread(fail.wait)
            raise RuntimeError("embedding writer failed")
        finally:
            exited.set()

    monkeypatch.setattr(doc_embeddings, "run_doc_embedding_loop", failed_loop)
    handle = doc_embeddings.start_doc_embedding_thread()
    fail.set()
    assert exited.wait(timeout=1)

    with pytest.raises(RuntimeError, match="embedding writer failed"):
        handle.stop()


def test_embedding_startup_timeout_joins_writer_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    import threading

    from contextunity.cli.local import doc_embeddings

    real_event = threading.Event
    events_created = 0
    stopped = real_event()

    class ImmediateTimeoutEvent:
        def set(self) -> None:
            return None

        def wait(self, timeout: float | None = None) -> bool:
            assert timeout == 10
            return False

    def event_factory() -> threading.Event | ImmediateTimeoutEvent:
        nonlocal events_created
        events_created += 1
        if events_created == 2:
            return ImmediateTimeoutEvent()
        return real_event()

    async def delayed_stop(**kwargs: object) -> None:
        stop_requested = kwargs["stop_requested"]
        assert callable(stop_requested)
        while not stop_requested():
            await asyncio.sleep(0.001)
        await asyncio.sleep(0.05)
        stopped.set()

    monkeypatch.setattr(doc_embeddings.threading, "Event", event_factory)
    monkeypatch.setattr(doc_embeddings, "run_doc_embedding_loop", delayed_stop)

    try:
        with pytest.raises(RuntimeError, match="did not become ready"):
            doc_embeddings.start_doc_embedding_thread()
        assert stopped.is_set()
    finally:
        assert stopped.wait(timeout=1)


@pytest.mark.asyncio
async def test_doc_embedding_loop_fails_closed_when_brain_gate_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import doc_embeddings
    from contextunity.core.exceptions import ConfigurationError

    brain = _Brain(capability="unavailable")
    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda: brain)

    with pytest.raises(ConfigurationError, match="embedding_disabled"):
        await doc_embeddings.run_doc_embedding_loop()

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

    monkeypatch.setattr(doc_embeddings, "_brain_client", lambda: brain)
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
        await doc_embeddings.run_doc_embedding_loop()

    assert brain.closed is True
