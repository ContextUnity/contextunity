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

    async def fake_consume(_request: object, *, brain: object) -> EmbeddingEnrichmentResult:
        nonlocal calls
        calls += 1
        assert brain is not None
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
