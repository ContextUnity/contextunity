"""Public Router Engram consolidation pipeline-step integration contracts."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core.engram_audience import TenantEngramAudience
from contextunity.core.sdk.types import ContextUnitPayload
from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.consolidation.models import EngramAudience
from contextunity.router.modules.models.types import ModelRequest, TextPart

from tests.integration_inproc.router.engram._support import (
    PROJECT_ID,
    TENANT_ID,
    VALID_OUTPUT,
    BrainStub,
    enable_consolidation,
    engram_harness,
    engram_token,
    make_service,
    project_request,
    run_consolidation_rpc,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.parametrize(
    ("enabled", "expected_status"),
    [
        pytest.param(False, grpc.StatusCode.FAILED_PRECONDITION, id="gate-off"),
        pytest.param(True, grpc.StatusCode.PERMISSION_DENIED, id="user-audience"),
    ],
)
async def test_disabled_gate_or_user_audience_rejects_before_brain(
    router_permission_config: RouterConfig,
    enabled: bool,
    expected_status: grpc.StatusCode,
) -> None:
    config = enable_consolidation(router_permission_config) if enabled else router_permission_config
    brain = BrainStub(has_source=False)
    request = project_request()
    payload = request.model_dump(mode="json")
    if enabled:
        payload["audience"] = {
            "kind": "user",
            "tenant_id": TENANT_ID,
            "project_id": PROJECT_ID,
            "user_id": "engram-test-user",
        }
    reference: ContextUnitPayload = {
        "kind": "operation",
        "operation_id": str(request.operation_id),
        "audience": payload["audience"],
    }
    async with engram_harness(config, make_service(config, brain)) as harness:
        consolidate = engram_token(harness, "router:engram:consolidate")
        read = engram_token(harness, "router:engram:read")
        with pytest.raises(grpc.aio.AioRpcError) as rejected:
            await harness.invoke_engram_rpc("RunEngramConsolidation", payload, token=consolidate)
        with pytest.raises(grpc.aio.AioRpcError) as status_rejected:
            await harness.invoke_engram_rpc("GetEngramConsolidationStatus", reference, token=read)
        with pytest.raises(grpc.aio.AioRpcError) as explain_rejected:
            await harness.invoke_engram_rpc("ExplainEngramConsolidation", reference, token=read)
    assert rejected.value.code() is expected_status
    assert status_rejected.value.code() is expected_status
    assert explain_rejected.value.code() is expected_status
    assert brain.receipt is None
    assert brain.selection_calls == brain.receipt_calls == brain.record_calls == 0


@pytest.mark.parametrize(
    ("has_source", "source_content"),
    [
        pytest.param(False, None, id="empty-selection"),
        pytest.param(True, "password=[REDACTED:API key param]", id="fully-redacted"),
        pytest.param(True, "password=correct horse battery", id="multiword-credential"),
        pytest.param(True, "contact=alice@example.com", id="contact-only"),
    ],
)
async def test_non_actionable_sources_complete_no_change_without_llm(
    router_permission_config: RouterConfig,
    has_source: bool,
    source_content: str | None,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = BrainStub(has_source=has_source, source_content=source_content)

    async def unexpected_generate(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        raise AssertionError("non-actionable source selection must not invoke a model")

    service = make_service(config, brain, generate=unexpected_generate)
    request = project_request()
    async with engram_harness(config, service) as harness:
        receipt = await run_consolidation_rpc(harness, request)
        replayed = await run_consolidation_rpc(harness, request)
        with pytest.raises(grpc.aio.AioRpcError) as denied:
            await run_consolidation_rpc(harness, request, permission="router:engram:read")
    assert receipt.status == "no_change"
    assert replayed.operation_id == receipt.operation_id
    assert replayed.status == "no_change"
    assert brain.selection_calls == 1
    assert brain.generation_calls == 0
    assert brain.receipt is not None
    assert brain.receipt_calls == 2
    assert denied.value.code() is grpc.StatusCode.PERMISSION_DENIED


async def test_tenant_audience_uses_signed_producer_project(
    router_permission_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = BrainStub(has_source=False)

    def brain_client_factory(_: RouterConfig, __: EngramAudience, producer_project_id: str) -> BrainStub:
        brain.producer_project_ids.append(producer_project_id)
        return brain

    service = make_service(config, brain_client_factory=brain_client_factory)
    request = project_request(TenantEngramAudience(kind="tenant", tenant_id=TENANT_ID))
    async with engram_harness(config, service) as harness:
        receipt = await run_consolidation_rpc(harness, request)
    assert receipt.status == "no_change"
    assert brain.producer_project_ids == [PROJECT_ID]
    assert brain.selection_calls == 1


@pytest.mark.parametrize(
    "source_content",
    [
        pytest.param(None, id="default-secret-redactions"),
        pytest.param(
            "password=correct horse battery\n"
            "contact=alice@example.com\n"
            "Useful fact: database retries use bounded backoff.",
            id="adjacent-fact-preserved",
        ),
    ],
)
async def test_successful_consolidation_commits_only_redacted_evidence(
    router_permission_config: RouterConfig,
    source_content: str | None,
) -> None:
    config = enable_consolidation(router_permission_config)
    brain = BrainStub(has_source=True, source_content=source_content)
    prompts: list[str] = []

    async def generate(_: RouterConfig, request: ModelRequest) -> str:
        brain.generation_calls += 1
        text_parts = [part.text for part in request.parts if isinstance(part, TextPart)]
        assert len(text_parts) == 1
        prompts.append(text_parts[0])
        return VALID_OUTPUT

    async with engram_harness(config, make_service(config, brain, generate=generate)) as harness:
        receipt = await run_consolidation_rpc(harness, project_request())
    prompt = prompts[0]
    assert receipt.status == "committed"
    assert brain.generation_calls == len(prompts) == 1
    assert "[REDACTED_EMAIL]" in prompt
    assert all(secret not in prompt for secret in ("alice@example.com", "correct horse battery", "correct-horse"))
    if source_content is None:
        assert all(marker in prompt for marker in ("Source text", "[REDACTED]", "[REDACTED_TOKEN]"))
        assert "test.token.value" not in prompt
        assert "\x01" not in prompt
    else:
        assert "Useful fact: database retries" in prompt
    assert len(prompt.encode("utf-8")) <= config.memory.engram_consolidation.max_input_tokens * 4
