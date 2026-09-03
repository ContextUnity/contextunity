"""Security boundary tests for Memory Synthesis."""

from __future__ import annotations

from collections.abc import Iterable

import pytest
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.memory_synthesis import MemorySynthesisRequest, run_memory_synthesis
from pydantic import ValidationError

from .memory_synthesis_helpers import FakeBrain, FakeDlq
from .memory_synthesis_helpers import memory_synthesis_config as _memory_synthesis_config

_AUTOUSE_FIXTURES = (_memory_synthesis_config,)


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
@pytest.mark.parametrize("tenant_id", ["_doc", "_test"])
async def test_memory_synthesis_rejects_reserved_tenant_before_brain_call(tenant_id: str) -> None:
    brain = FakeBrain([], fail_get=True)

    result = await run_memory_synthesis(
        MemorySynthesisRequest(tenant_id=tenant_id),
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

    captured_host: list[str] = []
    captured_tenants: list[tuple[str, ...]] = []

    class CapturingBrain(FakeBrain):
        def __init__(self) -> None:
            super().__init__([])
            self.closed = False

        async def close(self) -> None:
            self.closed = True

    client = CapturingBrain()

    def create_client(*, host: str, allowed_tenants: Iterable[str]) -> CapturingBrain:
        captured_host.append(host)
        captured_tenants.append(tuple(allowed_tenants))
        return client

    monkeypatch.setattr(
        runtime,
        "create_brain_client",
        create_client,
    )

    result = await runtime.run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        dlq_writer=FakeDlq(),
    )

    assert result.status == "completed"
    assert captured_tenants == [("acme",)]
    assert captured_host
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

    def create_client(*, host: str, allowed_tenants: Iterable[str]) -> FailingBrain:
        _ = (host, allowed_tenants)
        return client

    monkeypatch.setattr(runtime, "create_brain_client", create_client)

    result = await runtime.run_memory_synthesis(
        MemorySynthesisRequest(tenant_id="acme"),
        dlq_writer=FakeDlq(),
    )

    assert result.status == "failed"
    assert client.closed is True


def test_memory_synthesis_request_rejects_endpoint_and_dlq_path_overrides() -> None:
    with pytest.raises(ValidationError):
        MemorySynthesisRequest.model_validate({"tenant_id": "acme", "brain_endpoint": "attacker:50051"})

    with pytest.raises(ValidationError):
        MemorySynthesisRequest.model_validate({"tenant_id": "acme", "dlq_path": "/etc/passwd.jsonl"})
