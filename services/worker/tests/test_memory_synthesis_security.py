"""Security boundary tests for Memory Synthesis."""

from __future__ import annotations

import pytest
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.memory_synthesis import MemorySynthesisRequest, run_memory_synthesis
from memory_synthesis_helpers import FakeBrain, FakeDlq, configure_memory_synthesis_env, reset_memory_synthesis_env
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def _memory_synthesis_config(monkeypatch: pytest.MonkeyPatch):
    configure_memory_synthesis_env(monkeypatch)
    yield
    reset_memory_synthesis_env()


@pytest.mark.asyncio
async def test_memory_synthesis_trigger_mode_mismatch_rejects_even_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", "scheduled")
    reset_config()
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme", trigger_mode="admin"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "rejected"
    assert result.reason == "trigger_mode_disabled"
    assert brain.upserts == []


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_reserved_tenant_before_brain_call() -> None:
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="_doc"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "rejected"
    assert result.reason == "reserved_tenant"
    assert brain.upserts == []


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_test_tenant_before_brain_call() -> None:
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="_test"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "rejected"
    assert result.reason == "reserved_tenant"
    assert brain.upserts == []
    assert brain.get_calls == []


@pytest.mark.asyncio
async def test_memory_synthesis_rejects_tenant_outside_worker_allowlist() -> None:
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="unknown_tenant"),
        brain=brain,
        dlq_writer=FakeDlq(),
    )

    assert result.status == "rejected"
    assert result.reason == "tenant_not_allowed"
    assert brain.upserts == []
    assert brain.get_calls == []


@pytest.mark.asyncio
async def test_memory_synthesis_requires_worker_tenant_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKER_TENANTS", "")
    reset_config()
    brain = FakeBrain([], fail_get=True)

    with pytest.raises(ValidationError, match="WORKER_TENANTS"):
        await run_memory_synthesis(
            MemorySynthesisRequest(tenant_id="acme"),
            brain=brain,
            dlq_writer=FakeDlq(),
        )
    assert brain.upserts == []


@pytest.mark.asyncio
async def test_owned_brain_client_is_scoped_and_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.worker.jobs import memory_synthesis_runtime as runtime

    captured: dict[str, object] = {}

    class CapturingBrain(FakeBrain):
        def __init__(self) -> None:
            super().__init__([])
            self.closed = False

        async def close(self) -> None:
            self.closed = True

    client = CapturingBrain()

    def create_client(*, host: str, allowed_tenants: tuple[str, ...]) -> CapturingBrain:
        captured["host"] = host
        captured["allowed_tenants"] = allowed_tenants
        return client

    monkeypatch.setattr(
        runtime,
        "create_brain_client",
        create_client,
    )

    result = await runtime.run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), dlq_writer=FakeDlq())

    assert result.status == "completed"
    assert captured["allowed_tenants"] == ("acme",)
    assert client.closed is True


@pytest.mark.asyncio
async def test_owned_brain_client_closes_after_upstream_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.worker.jobs import memory_synthesis_runtime as runtime

    class FailingBrain(FakeBrain):
        def __init__(self) -> None:
            super().__init__([], fail_get=True)
            self.closed = False

        async def close(self) -> None:
            self.closed = True

    client = FailingBrain()
    monkeypatch.setattr(runtime, "create_brain_client", lambda **_kwargs: client)

    result = await runtime.run_memory_synthesis(MemorySynthesisRequest(tenant_id="acme"), dlq_writer=FakeDlq())

    assert result.status == "failed"
    assert client.closed is True


def test_memory_synthesis_request_rejects_endpoint_and_dlq_path_overrides() -> None:
    with pytest.raises(ValidationError):
        MemorySynthesisRequest.model_validate({"tenant_id": "acme", "brain_endpoint": "attacker:50051"})

    with pytest.raises(ValidationError):
        MemorySynthesisRequest.model_validate({"tenant_id": "acme", "dlq_path": "/etc/passwd.jsonl"})
