"""Router consolidation runner and timer committing through real Brain RPC."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import GetEngramOperationReceiptRequest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.router.core.config import RouterConfig
from contextunity.router.core.registry import graph_registry
from contextunity.router.cortex.consolidation.models import EngramConsolidationRequest
from contextunity.router.cortex.consolidation.runner import EngramConsolidationRunner
from contextunity.router.cortex.consolidation.service import EngramConsolidationService
from contextunity.router.modules.models.types import ModelRequest

from services.brain.tests.engram_evidence_test_support import TENANT_ID
from tests.integration_inproc.brain.engram_operation_support import (
    PROJECT_AUDIENCE,
    PROJECT_ID,
    PROJECT_SCOPE_PATH,
    engram_operation_harness,
    grant_sources,
    owned_engram,
    service_client,
    shared_source,
)
from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.router.harness import ManifestBundleBuilder, RouterHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_DRAFT = json_dumps(
    {
        "markdown": "A current project fact",
        "kind": "runbook",
        "linked_cell_aliases": ["c1"],
        "evidence_aliases": ["c1"],
        "submitted_confidence": 0.8,
    }
)
_COMPLETION = json_dumps(
    {
        "id": "chatcmpl-scheduled",
        "object": "chat.completion",
        "created": 0,
        "model": "scheduled-engram",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": _DRAFT}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
    }
).encode()


@asynccontextmanager
async def _granted_brain() -> AsyncGenerator[BrainHarness]:
    """Serve Brain holding one project source granted for consolidation."""
    async with engram_operation_harness() as brain:
        await grant_sources(brain, PROJECT_AUDIENCE, await shared_source(brain, PROJECT_SCOPE_PATH))
        yield brain


def _enable_consolidation(config: RouterConfig) -> None:
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"enabled": True, "window_seconds": 604_800, "max_targets_per_tick": 2}
    )


async def test_production_runner_uses_generated_brain_client_for_commit(router_permission_config: RouterConfig) -> None:
    """The Router runner crosses its real Brain SDK client into Brain gRPC and SQLite."""
    _enable_consolidation(router_permission_config)
    operation_id = uuid4()
    generation_calls: list[ModelRequest] = []

    async def generate(_: RouterConfig, request: ModelRequest) -> str:
        generation_calls.append(request)
        return _DRAFT

    async with _granted_brain() as brain:
        service = EngramConsolidationService(
            lambda: router_permission_config,
            brain_client_factory=lambda _config, audience, project_id: service_client(
                brain, audience, producer_project_id=project_id
            ),
            generate=generate,
        )
        result = await EngramConsolidationRunner(service).run(
            EngramConsolidationRequest(operation_id=operation_id, audience=PROJECT_AUDIENCE),
            initiator_user_id=None,
            producer_project_id=PROJECT_ID,
        )
        async with service_client(brain, PROJECT_AUDIENCE) as client:
            persisted = await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(operation_id=operation_id, audience=PROJECT_AUDIENCE)
            )
    assert result.status == "committed"
    assert result.engram_id is not None
    assert len(generation_calls) == 1
    assert persisted == result


@asynccontextmanager
async def _local_model(requests: list[bytes]) -> AsyncGenerator[str]:
    """Serve one OpenAI-compatible completion endpoint recording raw HTTP requests."""

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            content_length = next(
                int(line.partition(b":")[2].strip())
                for line in headers.split(b"\r\n")
                if line.lower().startswith(b"content-length:")
            )
            requests.append(headers + await reader.readexactly(content_length))
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(_COMPLETION)).encode()
                + b"\r\nConnection: close\r\n\r\n"
                + _COMPLETION
            )
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1"
    finally:
        server.close()
        await server.wait_closed()


@asynccontextmanager
async def _scheduled_router(
    config: RouterConfig, brain: BrainHarness, provider_requests: list[bytes]
) -> AsyncGenerator[RouterHarness]:
    """Serve Router with the real local-model adapter and Brain-backed consolidation."""

    def brain_client(
        _config: RouterConfig, audience: ProjectEngramAudience | TenantEngramAudience, project_id: str
    ) -> BrainClient:
        return service_client(brain, audience, producer_project_id=project_id)

    registry_keys = set(graph_registry.list_keys())
    try:
        async with _local_model(provider_requests) as model_url:
            _enable_consolidation(config)
            config.local.ollama_base_url = model_url
            config.models.default_llm = "local/scheduled-engram"
            async with RouterHarness(
                config=config,
                project_id=PROJECT_ID,
                tenants=(TENANT_ID,),
                redis_mode="disabled",
                engram_consolidation=EngramConsolidationService(lambda: config, brain_client_factory=brain_client),
                platform_secret="bootstrap-secret",
            ) as router:
                yield router
    finally:
        for key in set(graph_registry.list_keys()) - registry_keys:
            graph_registry.unregister(key)


async def test_registered_timer_uses_model_gateway_and_commits_brain_receipt(
    router_permission_config: RouterConfig,
) -> None:
    """A registered timer tick commits the generated Engram through Brain RPC."""
    provider_requests: list[bytes] = []
    bundle = ManifestBundleBuilder(PROJECT_ID, (TENANT_ID,), "scheduled-engram-test")
    async with _granted_brain() as brain:
        async with _scheduled_router(router_permission_config, brain, provider_requests) as router:
            response = await router.register_manifest(bundle)
            assert response.get("status") == "ok"
            scopes = router.dispatcher.active_engram_scopes()
            assert any(target.audience == PROJECT_AUDIENCE for target in scopes)
            await router.dispatcher.consolidation_timer().run_once()

        with brain.storage.get_sqlite_connection() as db:
            [operation] = db.execute(
                "SELECT operation_id FROM engram_operations WHERE tenant_id=? AND owner_kind='project' AND owner_id=?",
                (TENANT_ID, PROJECT_ID),
            ).fetchall()
        async with service_client(brain, PROJECT_AUDIENCE) as client:
            receipt = await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(
                    operation_id=UUID(operation["operation_id"]), audience=PROJECT_AUDIENCE
                )
            )
        assert receipt.status == "committed"
        assert receipt.engram_id is not None
        engram = await owned_engram(brain, PROJECT_AUDIENCE, receipt.engram_id)
    assert engram is not None
    assert engram.markdown == "A current project fact"
    assert len(provider_requests) == 1


async def test_registered_timer_sends_selected_sources_to_the_local_model(
    router_permission_config: RouterConfig,
) -> None:
    """A registered timer tick issues one JSON-mode completion over the granted source."""
    provider_requests: list[bytes] = []
    bundle = ManifestBundleBuilder(PROJECT_ID, (TENANT_ID,), "scheduled-engram-test")
    async with _granted_brain() as brain:
        async with _scheduled_router(router_permission_config, brain, provider_requests) as router:
            await router.register_manifest(bundle)
            await router.dispatcher.consolidation_timer().run_once()

    [provider_request] = provider_requests
    request_head, request_body = provider_request.split(b"\r\n\r\n", 1)
    assert request_head.startswith(b"POST /v1/chat/completions HTTP/1.1")
    provider_payload = as_json_dict(json_loads(request_body))
    assert provider_payload["model"] == "scheduled-engram"
    assert provider_payload["response_format"] == {"type": "json_object"}
    messages = as_json_dict_list(provider_payload["messages"])
    selected_prompt = next(message["content"] for message in messages if message.get("role") == "user")
    assert isinstance(selected_prompt, str)
    assert "operator-approved source material" in selected_prompt
    assert '"alias":"c1"' in selected_prompt
