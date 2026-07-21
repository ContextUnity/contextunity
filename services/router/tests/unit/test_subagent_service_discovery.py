from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.subagents import prompt_generator as prompt_module
from contextunity.router.cortex.subagents.prompt_generator import SubAgentPromptGenerator
from contextunity.router.cortex.subagents.spawner import SubAgentSpawner


def _token() -> ContextToken:
    return ContextToken(
        token_id="test",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )


def test_prompt_generator_uses_discovered_brain_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "contextunity.router.core.config.get_core_config",
        lambda: SimpleNamespace(brain_url="brain.mesh:50051"),
    )
    generator = SubAgentPromptGenerator()
    assert generator._brain_endpoint == "brain.mesh:50051"


def test_prompt_generator_propagates_endpoint_and_tenant_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: dict[str, object] = {}

    class _BrainClient:
        def __init__(self, *, host: str, token: ContextToken) -> None:
            created.update(host=host, token=token)

    monkeypatch.setattr(prompt_module, "BrainClient", _BrainClient)
    monkeypatch.setattr(
        "contextunity.router.core.brain_token.get_brain_service_token",
        lambda *, allowed_tenants: ContextToken(
            token_id="brain",
            permissions=("brain:read",),
            allowed_tenants=allowed_tenants,
        ),
    )
    generator = SubAgentPromptGenerator(brain_endpoint="brain.mesh:50051")
    client = generator._brain_client("tenant-a")

    assert isinstance(client, _BrainClient)
    assert created["host"] == "brain.mesh:50051"
    assert isinstance(created["token"], ContextToken)
    assert created["token"].allowed_tenants == ("tenant-a",)


@pytest.mark.asyncio
async def test_prompt_generation_degrades_without_brain_query_results() -> None:
    client = SimpleNamespace(search_cells=AsyncMock(side_effect=ConnectionError("brain down")))
    generator = SubAgentPromptGenerator(brain_endpoint="brain.mesh:50051")
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(generator, "_brain_client", lambda _tenant_id: client)
        manifest = await generator.generate_manifest(
            {"description": "inspect"},
            "task_executor",
            "tenant-a",
        )
    assert "inspect" in manifest


@pytest.mark.asyncio
async def test_spawner_propagates_token_to_discovered_worker_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = object()
    get_worker = AsyncMock(return_value=worker)
    monkeypatch.setattr(
        "contextunity.router.cortex.subagents.spawner.get_worker_client",
        get_worker,
    )
    spawner = object.__new__(SubAgentSpawner)
    spawner._worker_client = None
    spawner._worker_token = None
    token = _token()

    assert await spawner._get_worker_client(token) is worker
    get_worker.assert_awaited_once_with(token=token)
