"""Public Router transport proof for Brain-owned Engram consolidation."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import NamedTuple, TypeGuard
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import (
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import (
    EngramOperationFailureCode,
    EngramOperationReceipt,
    EngramOperationStatus,
    EngramServiceAudience,
    FinalizeEngramConsolidationRequest,
    FinishEngramConsolidation,
    GetEngramOperationReceiptRequest,
    RecordEngramOperationAttemptRequest,
    ServiceEngramOperationActorAudit,
    decode_engram_operation_receipt,
)
from contextunity.core.engram_sources import (
    EngramSelectedCell,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.project_binding import ProjectBound
from contextunity.core.sdk.payload import get_str
from contextunity.core.sdk.types import ContextUnitPayload
from contextunity.core.tokens import ContextToken
from contextunity.router.core.config import RouterConfig
from contextunity.router.core.registry import graph_registry
from contextunity.router.cortex.compiler.platform_tools.brain.transport_pool import BrainTransportPool
from contextunity.router.cortex.consolidation.models import (
    EngramAudience,
    EngramConsolidationRequest,
    EngramOperationRef,
)
from contextunity.router.cortex.consolidation.runner import EngramConsolidationRunner
from contextunity.router.cortex.consolidation.service import (
    ConsolidationTarget,
    ConsolidationTimer,
    EngramConsolidationService,
)
from contextunity.router.modules.models.types import ModelBudgetExceededError, ModelRequest, TextPart
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.interceptors import RouterPermissionInterceptor
from contextunity.router.service.server import (
    close_brain_transport_after_consolidation,
    start_consolidation_timer_if_enabled,
)

from tests.integration_inproc.router_registration_push_support import (
    RegistrationClient,
    registration_bundle,
)
from tests.integration_inproc.router_registration_push_support import (
    registration_router_config as _router_config,
)
from tests.integration_inproc.router_registration_push_support import (
    registration_signing_backend as _signing_backend,
)

router_config = _router_config
signing_backend = _signing_backend

PROJECT_ID = "engram-inproc-project"
TENANT_ID = "engram-inproc-tenant"
_VALID_OUTPUT = (
    '{"markdown":"A fact","kind":"summary","linked_cell_aliases":["c1"],'
    '"evidence_aliases":["c1"],"submitted_confidence":0.8}'
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class ReceiptInput(NamedTuple):
    operation_id: UUID
    audience: EngramServiceAudience
    input_digest: str


def _is_exception_group(value: BaseException | None) -> TypeGuard[ExceptionGroup[Exception]]:
    return isinstance(value, ExceptionGroup)


class BrainStub:
    """In-process Brain SDK seam that owns all returned receipts."""

    generation_calls: int
    commit_calls: int

    def __init__(self, *, has_source: bool, source_content: str | None = None) -> None:
        self.has_source = has_source
        self.source_content = source_content or (
            "Source text\ncontact=alice@example.com\npassword=correct-horse\n"
            "Authorization: Bearer test.token.value\nsk-12345678901234567890\x01"
        )
        self.generation_calls = 0
        self.selection_calls = 0
        self.receipt_calls = 0
        self.record_calls = 0
        self.finalization_requests: list[FinalizeEngramConsolidationRequest] = []
        self.commit_calls = 0
        self.producer_project_ids: list[str] = []
        self.receipt: EngramOperationReceipt | None = None

    async def select_engram_sources(self, request: SelectEngramSourcesRequest) -> SelectEngramSourcesReceipt:
        self.selection_calls += 1
        assert isinstance(request.audience, (ProjectEngramAudience, TenantEngramAudience))
        if not self.has_source:
            return SelectEngramSourcesReceipt(
                audience=request.audience,
                accepted_at_start=request.accepted_at_start,
                accepted_at_end=request.accepted_at_end,
                tenant_authority_revision=1 if isinstance(request.audience, TenantEngramAudience) else None,
            )
        now = request.accepted_at_start + timedelta(seconds=1)
        cell_id = str(uuid4())
        return SelectEngramSourcesReceipt(
            audience=request.audience,
            accepted_at_start=request.accepted_at_start,
            accepted_at_end=request.accepted_at_end,
            tenant_authority_revision=1 if isinstance(request.audience, TenantEngramAudience) else None,
            cells=(
                EngramSelectedCell(
                    source_id=str(uuid4()),
                    source_revision_id=str(uuid4()),
                    accepted_at=now,
                    manifest_hash="a" * 64,
                    grant_id=str(uuid4()),
                    grant_revision=1,
                    cell_id=cell_id,
                    record_key="record-1",
                    content=self.source_content,
                    content_hash="b" * 64,
                ),
            ),
        )

    async def record_engram_operation_attempt(
        self,
        request: RecordEngramOperationAttemptRequest,
    ) -> EngramOperationReceipt:
        self.record_calls += 1
        self.receipt = make_receipt(request, "running")
        return self.receipt

    async def finalize_engram_consolidation(
        self,
        request: FinalizeEngramConsolidationRequest,
    ) -> EngramOperationReceipt:
        self.finalization_requests.append(request)
        if request.action == "commit":
            self.commit_calls += 1
            status = "committed"
            failure_code = None
        else:
            status = request.status
            failure_code = request.failure_code
        self.receipt = make_receipt(request, status, failure_code=failure_code)
        return self.receipt

    async def get_engram_operation_receipt(
        self,
        request: GetEngramOperationReceiptRequest,
    ) -> EngramOperationReceipt:
        self.receipt_calls += 1
        if self.receipt is None:
            raise PlatformServiceError(
                "Operation receipt does not exist",
                upstream_error_code="BRAIN_ENGRAM_OPERATION_NOT_FOUND",
            )
        assert self.receipt.operation_id == request.operation_id
        return self.receipt

    async def close(self) -> None:
        return None


class RetryBrainStub(BrainStub):
    """Fail one bounded selection call, then recover on the next timer tick."""

    async def select_engram_sources(self, request: SelectEngramSourcesRequest) -> SelectEngramSourcesReceipt:
        if self.selection_calls == 0:
            self.selection_calls += 1
            raise RuntimeError("private source payload")
        return await super().select_engram_sources(request)


def make_receipt(
    request: RecordEngramOperationAttemptRequest | FinalizeEngramConsolidationRequest | ReceiptInput,
    status: EngramOperationStatus,
    *,
    failure_code: EngramOperationFailureCode | None = None,
) -> EngramOperationReceipt:
    now = datetime.now(UTC)
    values: dict[str, object] = {
        "operation_id": request.operation_id,
        "audience": request.audience,
        "actor_audit": ServiceEngramOperationActorAudit(kind="service", id="contextunity.router"),
        "input_digest_version": 2,
        "input_digest": request.input_digest,
        "attempt_count": 1,
        "first_attempt_at": now,
        "last_attempt_at": now,
        "status": status,
    }
    if status == "no_change":
        values["failure_code"] = failure_code or "no_eligible_sources"
    if status in {"retryable_failure", "rejected"}:
        values["failure_code"] = failure_code
    if status == "committed":
        values["engram_id"] = uuid4()
        values["outcome_revision"] = 1
        values["output_digest"] = "c" * 64
    return EngramOperationReceipt.model_validate(values)


def enable_consolidation(config: RouterConfig) -> RouterConfig:
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"enabled": True, "model_id": "openai/gpt-5-mini"}
    )
    return config


def make_service(
    config: RouterConfig,
    brain: BrainStub | None = None,
    *,
    generate: Callable[[RouterConfig, ModelRequest], Awaitable[str]] | None = None,
    brain_client_factory: Callable[[RouterConfig, EngramAudience, str], BrainStub] | None = None,
) -> EngramConsolidationService:
    if brain_client_factory is None and brain is not None:
        selected_brain = brain

        def use_brain(
            _config: RouterConfig,
            _audience: EngramAudience,
            _project_id: str,
        ) -> BrainStub:
            return selected_brain

        brain_client_factory = use_brain
    return EngramConsolidationService(
        lambda: config,
        brain_client_factory=brain_client_factory,
        generate=generate,
    )


def _project_request(audience: EngramAudience | None = None) -> EngramConsolidationRequest:
    return EngramConsolidationRequest(
        operation_id=uuid4(),
        audience=audience or ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=PROJECT_ID),
    )


async def _run_runner(
    service: EngramConsolidationService,
    request: EngramConsolidationRequest,
) -> EngramOperationReceipt:
    return await EngramConsolidationRunner(service).run(
        request,
        initiator_user_id=None,
        producer_project_id=PROJECT_ID,
    )


def make_timer(
    config: RouterConfig,
    brain: BrainStub,
    *,
    project_scope: bool = False,
) -> ConsolidationTimer:
    service = make_service(config, brain)
    targets: tuple[ConsolidationTarget, ...] = ()
    if project_scope:
        audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=PROJECT_ID)
        targets = (ConsolidationTarget(audience=audience, producer_project_id=PROJECT_ID),)
    return ConsolidationTimer(EngramConsolidationRunner(service), lambda: targets, service.settings)


def _token(builder: TokenBuilder, permission: str) -> ContextToken:
    return builder.mint_root(
        user_ctx={},
        permissions=(permission,),
        project_binding=ProjectBound(PROJECT_ID),
        allowed_tenants=(TENANT_ID,),
        user_id="engram-test-user",
        ttl_s=60,
    )


@asynccontextmanager
async def router_server(
    config: RouterConfig,
    service: EngramConsolidationService,
    dispatcher: DispatcherService | None = None,
) -> AsyncGenerator[str]:
    server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=config)])
    router_pb2_grpc.add_RouterServiceServicer_to_server(
        dispatcher or DispatcherService(engram_consolidation=service), server
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5)


async def _call(
    address: str,
    method: str,
    payload: ContextUnitPayload,
    token: ContextToken | None,
) -> EngramOperationReceipt:
    channel = grpc.aio.insecure_channel(address)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        rpc = getattr(stub, method)
        metadata = () if token is None else create_grpc_metadata_with_token(token, backend=get_signing_backend())
        response = await rpc(ContextUnit(payload=payload).to_protobuf(contextunit_pb2), metadata=metadata)
        return decode_engram_operation_receipt(ContextUnit.from_protobuf(response).payload)
    finally:
        await channel.close()


async def _run_rpc(
    address: str,
    request: EngramConsolidationRequest,
    permission: str = "router:engram:consolidate",
) -> EngramOperationReceipt:
    return await _call(
        address,
        "RunEngramConsolidation",
        request.model_dump(mode="json"),
        _token(TokenBuilder(), permission),
    )


@pytest.mark.parametrize(
    ("enabled", "expected_status"),
    [
        pytest.param(False, grpc.StatusCode.FAILED_PRECONDITION, id="gate-off"),
        pytest.param(True, grpc.StatusCode.PERMISSION_DENIED, id="user-audience"),
    ],
)
async def test_disabled_gate_or_user_audience_rejects_before_brain(
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
    enabled: bool,
    expected_status: grpc.StatusCode,
) -> None:
    signing_backend(PROJECT_ID)
    config = enable_consolidation(router_config) if enabled else router_config
    brain = BrainStub(has_source=False)
    service = make_service(config, brain)
    request = _project_request()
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
    consolidate = _token(TokenBuilder(), "router:engram:consolidate")
    read = _token(TokenBuilder(), "router:engram:read")
    async with router_server(config, service) as address:
        with pytest.raises(grpc.aio.AioRpcError) as rejected:
            await _call(address, "RunEngramConsolidation", payload, consolidate)
        with pytest.raises(grpc.aio.AioRpcError) as status_rejected:
            await _call(address, "GetEngramConsolidationStatus", reference, read)
        with pytest.raises(grpc.aio.AioRpcError) as explain_rejected:
            await _call(address, "ExplainEngramConsolidation", reference, read)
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
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
    has_source: bool,
    source_content: str | None,
) -> None:
    signing_backend(PROJECT_ID)
    config = enable_consolidation(router_config)
    brain = BrainStub(has_source=has_source, source_content=source_content)

    async def unexpected_generate(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        raise AssertionError("non-actionable source selection must not invoke a model")

    service = make_service(config, brain, generate=unexpected_generate)
    request = _project_request()
    consolidate = _token(TokenBuilder(), "router:engram:consolidate")
    async with router_server(config, service) as address:
        receipt = await _call(address, "RunEngramConsolidation", request.model_dump(mode="json"), consolidate)
        replayed = await _call(address, "RunEngramConsolidation", request.model_dump(mode="json"), consolidate)
        with pytest.raises(grpc.aio.AioRpcError) as denied:
            await _call(
                address,
                "RunEngramConsolidation",
                request.model_dump(mode="json"),
                _token(TokenBuilder(), "router:engram:read"),
            )
    assert receipt.status == "no_change"
    assert replayed.operation_id == receipt.operation_id
    assert replayed.status == "no_change"
    assert brain.selection_calls == 1
    assert brain.generation_calls == 0
    assert brain.receipt is not None
    assert brain.receipt_calls == 2
    assert denied.value.code() is grpc.StatusCode.PERMISSION_DENIED


async def test_unrelated_receipt_read_failure_stops_before_source_selection(
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
) -> None:
    signing_backend(PROJECT_ID)
    config = enable_consolidation(router_config)

    class _UnavailableReceiptBrain(BrainStub):
        async def get_engram_operation_receipt(
            self,
            request: GetEngramOperationReceiptRequest,
        ) -> EngramOperationReceipt:
            self.receipt_calls += 1
            raise PlatformServiceError(
                "Brain receipt read failed",
                upstream_error_code="BRAIN_STORAGE_UNAVAILABLE",
            )

    brain = _UnavailableReceiptBrain(has_source=False)
    service = make_service(config, brain)
    request = _project_request()
    async with router_server(config, service) as address:
        with pytest.raises(grpc.aio.AioRpcError):
            await _run_rpc(address, request)

    assert brain.receipt_calls == 1
    assert brain.selection_calls == 0
    assert brain.record_calls == 0


async def test_tenant_audience_uses_signed_producer_project(
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
) -> None:
    signing_backend(PROJECT_ID)
    config = enable_consolidation(router_config)
    brain = BrainStub(has_source=False)

    def brain_client_factory(_: RouterConfig, __: EngramAudience, producer_project_id: str) -> BrainStub:
        brain.producer_project_ids.append(producer_project_id)
        return brain

    service = make_service(config, brain_client_factory=brain_client_factory)
    request = _project_request(TenantEngramAudience(kind="tenant", tenant_id=TENANT_ID))
    async with router_server(config, service) as address:
        receipt = await _run_rpc(address, request)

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
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
    source_content: str | None,
) -> None:
    config = enable_consolidation(router_config)
    brain = BrainStub(has_source=True, source_content=source_content)
    prompts: list[str] = []

    async def generate(_: RouterConfig, request: ModelRequest) -> str:
        brain.generation_calls += 1
        text_parts = [part.text for part in request.parts if isinstance(part, TextPart)]
        assert len(text_parts) == 1
        prompts.append(text_parts[0])
        return _VALID_OUTPUT

    service = make_service(config, brain, generate=generate)
    signing_backend(PROJECT_ID)
    async with router_server(config, service) as address:
        receipt = await _call(
            address,
            "RunEngramConsolidation",
            _project_request().model_dump(mode="json"),
            _token(TokenBuilder(), "router:engram:consolidate"),
        )

    prompt = prompts[0]
    assert receipt.status == "committed"
    assert brain.generation_calls == 1
    assert len(prompts) == 1
    assert "[REDACTED_EMAIL]" in prompt
    assert "alice@example.com" not in prompt
    assert "correct horse battery" not in prompt
    assert "correct-horse" not in prompt
    if source_content is None:
        assert "Source text" in prompt
        assert "[REDACTED]" in prompt
        assert "[REDACTED_TOKEN]" in prompt
        assert "test.token.value" not in prompt
        assert "\x01" not in prompt
    else:
        assert "Useful fact: database retries" in prompt
    assert len(prompt.encode("utf-8")) <= config.memory.engram_consolidation.max_input_tokens * 4


async def test_generation_failure_is_terminal_and_operation_replay_does_not_regenerate(
    router_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_config)
    brain = BrainStub(has_source=True, source_content="A useful source fact")

    async def fail_generation(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        raise RuntimeError("provider response must not escape into receipt metadata")

    service = make_service(config, brain, generate=fail_generation)
    request = _project_request()
    first = await _run_runner(service, request)
    replay = await _run_runner(service, request)

    assert first.status == replay.status == "retryable_failure"
    assert first.failure_code == replay.failure_code == "provider_failed"
    assert brain.generation_calls == brain.selection_calls == brain.record_calls == 1
    assert len(brain.finalization_requests) == 1
    assert brain.commit_calls == 0


async def test_model_cost_budget_exceeded_is_rejected_without_commit(
    router_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_config)
    brain = BrainStub(has_source=True, source_content="A useful source fact")

    async def exceed_budget(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        raise ModelBudgetExceededError("Synthetic consolidation cost cap reached")

    receipt = await _run_runner(make_service(config, brain, generate=exceed_budget), _project_request())

    assert receipt.status == "rejected"
    assert receipt.failure_code == "budget_exceeded"
    assert brain.generation_calls == 1
    assert len(brain.finalization_requests) == 1
    assert brain.commit_calls == 0


@pytest.mark.parametrize(
    ("generated_output", "failure_code"),
    [
        pytest.param(
            '{"markdown":"A fact","kind":"summary","linked_cell_aliases":["c999"],'
            '"evidence_aliases":["c1"],"submitted_confidence":0.8}',
            "invalid_output",
            id="unknown-cell-alias",
        ),
        pytest.param("x" * 1025, "budget_exceeded", id="output-budget"),
    ],
)
async def test_invalid_or_oversized_model_output_is_rejected_without_commit(
    router_config: RouterConfig,
    generated_output: str,
    failure_code: str,
) -> None:
    config = enable_consolidation(router_config)
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"max_output_bytes": 1024}
    )
    brain = BrainStub(has_source=True, source_content="A useful source fact")

    async def generate(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        return generated_output

    receipt = await _run_runner(make_service(config, brain, generate=generate), _project_request())

    assert receipt.status == "rejected"
    assert receipt.failure_code == failure_code
    assert brain.generation_calls == 1
    assert len(brain.finalization_requests) == 1
    assert brain.commit_calls == 0


async def test_brain_commit_failure_is_terminalized_as_retryable_receipt(
    router_config: RouterConfig,
) -> None:
    config = enable_consolidation(router_config)

    class _UnavailableCommitBrain(BrainStub):
        async def finalize_engram_consolidation(
            self,
            request: FinalizeEngramConsolidationRequest,
        ) -> EngramOperationReceipt:
            if request.action == "commit":
                self.finalization_requests.append(request)
                self.commit_calls += 1
                raise PlatformServiceError("Brain commit transport failed", code="UNAVAILABLE")
            return await super().finalize_engram_consolidation(request)

    brain = _UnavailableCommitBrain(has_source=True, source_content="A useful source fact")

    async def generate(_: RouterConfig, __: ModelRequest) -> str:
        brain.generation_calls += 1
        return _VALID_OUTPUT

    service = make_service(config, brain, generate=generate)
    receipt = await _run_runner(service, _project_request())

    assert receipt.status == "retryable_failure"
    assert receipt.failure_code == "capture_unavailable"
    assert brain.generation_calls == brain.commit_calls == 1
    assert len(brain.finalization_requests) == 2


async def test_generation_failure_remains_primary_when_brain_finish_fails(
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    signing_backend(PROJECT_ID)
    config = enable_consolidation(router_config)

    class _UnavailableFinishBrain(BrainStub):
        async def finalize_engram_consolidation(
            self,
            request: FinalizeEngramConsolidationRequest,
        ) -> EngramOperationReceipt:
            self.finalization_requests.append(request)
            raise LookupError("Brain finish unavailable")

    direct_brain = _UnavailableFinishBrain(has_source=True, source_content="A useful source fact")

    async def fail_generation(_: RouterConfig, __: ModelRequest) -> str:
        raise RuntimeError("provider failed secret=provider-token-42")

    direct_service = make_service(config, direct_brain, generate=fail_generation)
    request = _project_request()

    with pytest.raises(PlatformServiceError, match="could not store") as internal:
        await _run_runner(direct_service, request)
    causes = internal.value.__cause__
    assert _is_exception_group(causes)
    details = repr(causes)
    assert details.index("RuntimeError('provider failed") < details.index("LookupError('Brain finish unavailable')")

    brain = _UnavailableFinishBrain(has_source=True, source_content="A useful source fact")
    service = make_service(config, brain, generate=fail_generation)
    async with router_server(config, service) as address:
        with pytest.raises(grpc.aio.AioRpcError) as raised:
            await _call(
                address,
                "RunEngramConsolidation",
                request.model_dump(mode="json"),
                _token(TokenBuilder(), "router:engram:consolidate"),
            )

    assert raised.value.code() is grpc.StatusCode.UNAVAILABLE
    assert "provider-token-42" not in (raised.value.details() or "")
    assert "provider-token-42" not in caplog.text
    assert len(brain.finalization_requests) == 1


async def test_status_and_explain_read_from_brain(
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
) -> None:
    signing_backend(PROJECT_ID)
    config = enable_consolidation(router_config)
    brain = BrainStub(has_source=False)
    service = make_service(config, brain)
    request = EngramConsolidationRequest(
        operation_id=uuid4(), audience=ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=PROJECT_ID)
    )
    brain.receipt = make_receipt(
        ReceiptInput(request.operation_id, request.audience, "d" * 64),
        "no_change",
    )
    reference = EngramOperationRef(kind="operation", operation_id=request.operation_id, audience=request.audience)
    reader = _token(TokenBuilder(), "router:engram:read")
    async with router_server(config, service) as address:
        status = await _call(address, "GetEngramConsolidationStatus", reference.model_dump(mode="json"), reader)
        explain = await _call(address, "ExplainEngramConsolidation", reference.model_dump(mode="json"), reader)
    assert status.status == explain.status == "no_change"
    assert brain.receipt_calls == 2


def test_disabled_gate_does_not_construct_consolidation_timer(
    router_config: RouterConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispatcher = DispatcherService(engram_consolidation=make_service(router_config))

    def unexpected_timer() -> ConsolidationTimer:
        pytest.fail("disabled consolidation must not construct a timer")

    monkeypatch.setattr(dispatcher, "consolidation_timer", unexpected_timer)
    timer, task = start_consolidation_timer_if_enabled(dispatcher, enabled=False)
    assert timer is task is None


async def test_timer_covers_registered_projects_and_retries_each_tenant_once(
    router_config: RouterConfig,
    signing_backend: Callable[[str], None],
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = enable_consolidation(router_config)
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"max_targets_per_tick": 20}
    )
    service = make_service(config)
    dispatcher = DispatcherService(engram_consolidation=service)
    project_ids = tuple(f"engram-project-{uuid4().hex}" for _ in range(3))
    registry_keys_before = set(graph_registry.list_keys())
    try:
        async with router_server(config, service, dispatcher) as address:
            client = RegistrationClient(address, TokenBuilder())
            try:
                for project_id in project_ids:
                    signing_backend(project_id)
                    bundle = registration_bundle(project_id=project_id)
                    bundle["allowed_tenants"] = [TENANT_ID]
                    registered = await client.register(bundle)
                    assert get_str(registered, "status") == "ok"
            finally:
                await client.close()
    finally:
        for graph_key in set(graph_registry.list_keys()) - registry_keys_before:
            graph_registry.unregister(graph_key)

    targets = dispatcher.active_engram_scopes()
    project_targets = [target for target in targets if isinstance(target.audience, ProjectEngramAudience)]
    tenant_targets = [target for target in targets if isinstance(target.audience, TenantEngramAudience)]
    assert len(project_targets) == 3
    assert len(tenant_targets) == 3
    assert {target.producer_project_id for target in tenant_targets} == set(project_ids)

    class RejectFirstTenantProducer:
        def __init__(self) -> None:
            self.calls: list[tuple[EngramConsolidationRequest, str]] = []
            self.tenant_attempts = 0

        async def run(
            self,
            request: EngramConsolidationRequest,
            *,
            initiator_user_id: str | None,
            producer_project_id: str,
        ) -> EngramOperationReceipt:
            self.calls.append((request, producer_project_id))
            if isinstance(request.audience, TenantEngramAudience):
                self.tenant_attempts += 1
                if self.tenant_attempts == 1:
                    raise RuntimeError("tenant authority rejected producer")
            assert isinstance(request.audience, (ProjectEngramAudience, TenantEngramAudience))
            receipt_request = ReceiptInput(request.operation_id, request.audience, "d" * 64)
            return make_receipt(receipt_request, "no_change")

    runner = RejectFirstTenantProducer()
    timer = ConsolidationTimer(runner, dispatcher.active_engram_scopes, service.settings)
    with caplog.at_level(logging.INFO, logger="contextunity.router.cortex.consolidation.service"):
        await timer.run_once()

    project_calls = [
        (request, producer) for request, producer in runner.calls if isinstance(request.audience, ProjectEngramAudience)
    ]
    tenant_calls = [
        (request, producer) for request, producer in runner.calls if isinstance(request.audience, TenantEngramAudience)
    ]
    assert len(project_calls) == 3
    assert len(tenant_calls) == 2
    assert tenant_calls[0][0].operation_id == tenant_calls[1][0].operation_id
    assert tenant_calls[0][0].audience == tenant_calls[1][0].audience
    assert tenant_calls[0][1] != tenant_calls[1][1]
    completed = [
        record
        for record in caplog.records
        if record.msg == "Router Engram consolidation completed operation_id=%s status=%s"
    ]
    assert len(completed) == 4
    assert {vars(record)["operation_id"] for record in completed} == {
        str(request.operation_id) for request, _ in project_calls + tenant_calls
    }
    assert all(vars(record)["receipt_status"] == "no_change" for record in completed)
    failed = [record for record in caplog.records if record.msg == "Router Engram consolidation failed operation_id=%s"]
    assert len(failed) == 1
    assert vars(failed[0])["operation_id"] == str(tenant_calls[0][0].operation_id)
    assert vars(failed[0])["failure_type"] == "RuntimeError"
    assert "tenant authority rejected producer" not in caplog.text


@pytest.mark.parametrize("mismatch", ("operation_id", "audience"))
async def test_timer_rejects_foreign_receipt_before_emitting_completion_telemetry(
    router_config: RouterConfig,
    caplog: pytest.LogCaptureFixture,
    mismatch: str,
) -> None:
    config = enable_consolidation(router_config)
    audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=PROJECT_ID)

    class ForeignThenRejectedRunner:
        def __init__(self) -> None:
            self.operation_ids: list[UUID] = []

        async def run(
            self,
            request: EngramConsolidationRequest,
            *,
            initiator_user_id: str | None,
            producer_project_id: str,
        ) -> EngramOperationReceipt:
            self.operation_ids.append(request.operation_id)
            if len(self.operation_ids) == 1:
                foreign_id = uuid4() if mismatch == "operation_id" else request.operation_id
                foreign_audience = (
                    ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id="foreign-project")
                    if mismatch == "audience"
                    else audience
                )
                return make_receipt(ReceiptInput(foreign_id, foreign_audience, "d" * 64), "no_change")
            return make_receipt(
                ReceiptInput(request.operation_id, audience, "d" * 64),
                "rejected",
                failure_code="invalid_output",
            )

    runner = ForeignThenRejectedRunner()
    timer = ConsolidationTimer(
        runner,
        lambda: (ConsolidationTarget(audience=audience, producer_project_id=PROJECT_ID),),
        lambda: config.memory.engram_consolidation,
    )
    with caplog.at_level(logging.INFO, logger="contextunity.router.cortex.consolidation.service"):
        await timer.run_once()
        await timer.run_once()

    assert runner.operation_ids[0] == runner.operation_ids[1]
    failed = [record for record in caplog.records if record.msg == "Router Engram consolidation failed operation_id=%s"]
    completed = [
        record
        for record in caplog.records
        if record.msg == "Router Engram consolidation completed operation_id=%s status=%s"
    ]
    assert len(failed) == len(completed) == 1
    assert vars(failed[0])["operation_id"] == str(runner.operation_ids[0])
    assert vars(failed[0])["failure_type"] == "PlatformServiceError"
    assert vars(completed[0])["operation_id"] == str(runner.operation_ids[0])
    assert vars(completed[0])["receipt_status"] == "rejected"
    assert completed[0].levelno == logging.WARNING


async def test_consolidation_timer_retries_after_brain_failure(router_config: RouterConfig) -> None:
    brain = RetryBrainStub(has_source=False)
    timer = make_timer(enable_consolidation(router_config), brain, project_scope=True)

    await timer.run_once()
    await timer.run_once()

    assert brain.selection_calls == 2
    assert brain.record_calls == 1
    assert len(brain.finalization_requests) == 1
    finalization = brain.finalization_requests[0]
    assert isinstance(finalization, FinishEngramConsolidation)
    assert finalization.status == "no_change"


async def test_consolidation_timer_waits_before_first_scheduled_run(router_config: RouterConfig) -> None:
    config = enable_consolidation(router_config)
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"interval_seconds": 3600}
    )
    brain = BrainStub(has_source=False)
    timer = make_timer(config, brain, project_scope=True)
    task = asyncio.create_task(timer.run_forever())

    await asyncio.sleep(0.01)
    assert brain.selection_calls == 0
    timer.stop()
    await asyncio.wait_for(task, timeout=1)
    assert brain.selection_calls == 0


async def test_shutdown_preserves_brain_transport_when_timer_resists_cancellation(
    router_config: RouterConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timer = make_timer(enable_consolidation(router_config), BrainStub(has_source=False))
    pool = BrainTransportPool(
        channel_config=router_config,
        configured_brain_host=router_config.brain_url,
        resolved_brain_host=router_config.brain_url,
    )
    begin_shutdown = AsyncMock()
    close = AsyncMock()
    monkeypatch.setattr(pool, "begin_shutdown", begin_shutdown)
    monkeypatch.setattr(pool, "close", close)
    started = asyncio.Event()
    release = asyncio.Event()

    async def cancellation_resistant_task() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    task = asyncio.create_task(cancellation_resistant_task())
    await started.wait()
    try:
        with pytest.raises(RuntimeError, match="remains active"):
            await close_brain_transport_after_consolidation(timer, task, pool, timeout_seconds=0.01)
        assert not task.done()
        begin_shutdown.assert_not_awaited()
        close.assert_not_awaited()
    finally:
        release.set()
        await asyncio.wait_for(task, timeout=1)
    await close_brain_transport_after_consolidation(timer, task, pool, timeout_seconds=0.01)
    begin_shutdown.assert_awaited_once()
    close.assert_awaited_once()
