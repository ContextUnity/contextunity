"""Shared typed fixtures and protocol doubles for Router Engram consolidation tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import NamedTuple, TypeGuard
from uuid import UUID, uuid4

from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import (
    EngramOperationFailureCode,
    EngramOperationReceipt,
    EngramOperationStatus,
    EngramServiceAudience,
    FinalizeEngramConsolidationRequest,
    GetEngramOperationReceiptRequest,
    RecordEngramOperationAttemptRequest,
    ServiceEngramOperationActorAudit,
)
from contextunity.core.engram_sources import (
    EngramSelectedCell,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.types import ContextUnitPayload
from contextunity.core.signing import HmacBackend, set_signing_backend
from contextunity.core.tokens import ContextToken
from contextunity.router.core.config import RouterConfig
from contextunity.router.core.registry import graph_registry
from contextunity.router.cortex.consolidation.models import (
    EngramAudience,
    EngramConsolidationRequest,
)
from contextunity.router.cortex.consolidation.runner import EngramConsolidationRunner
from contextunity.router.cortex.consolidation.service import (
    ConsolidationTarget,
    ConsolidationTimer,
    EngramConsolidationService,
)
from contextunity.router.modules.models.types import ModelRequest
from contextunity.router.service.dispatcher_service import DispatcherService

from tests.integration_inproc.router.harness import ManifestBundleBuilder, RouterHarness

PROJECT_ID = "engram-inproc-project"
TENANT_ID = "engram-inproc-tenant"
VALID_OUTPUT = (
    '{"markdown":"A fact","kind":"summary","linked_cell_aliases":["c1"],'
    '"evidence_aliases":["c1"],"submitted_confidence":0.8}'
)
_DEFAULT_SOURCE_CONTENT = (
    "Source text\ncontact=alice@example.com\npassword=correct-horse\n"
    "Authorization: Bearer test.token.value\nsk-12345678901234567890\x01"
)
_REGISTRATION_GRAPH_KEY = "registration-push-graph"


class ReceiptInput(NamedTuple):
    operation_id: UUID
    audience: EngramServiceAudience
    input_digest: str


def is_exception_group(value: BaseException | None) -> TypeGuard[ExceptionGroup[Exception]]:
    return isinstance(value, ExceptionGroup)


class BrainStub:
    """In-process Brain SDK seam that owns all returned receipts."""

    generation_calls: int
    commit_calls: int

    def __init__(self, *, has_source: bool, source_content: str | None = None) -> None:
        self.has_source = has_source
        self.source_content = source_content or _DEFAULT_SOURCE_CONTENT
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
        if not isinstance(request.audience, (ProjectEngramAudience, TenantEngramAudience)):
            raise TypeError(f"Unsupported audience type: {type(request.audience).__name__}")
        tenant_revision = 1 if isinstance(request.audience, TenantEngramAudience) else None
        if not self.has_source:
            return SelectEngramSourcesReceipt(
                audience=request.audience,
                accepted_at_start=request.accepted_at_start,
                accepted_at_end=request.accepted_at_end,
                tenant_authority_revision=tenant_revision,
            )
        now = request.accepted_at_start + timedelta(seconds=1)
        return SelectEngramSourcesReceipt(
            audience=request.audience,
            accepted_at_start=request.accepted_at_start,
            accepted_at_end=request.accepted_at_end,
            tenant_authority_revision=tenant_revision,
            cells=(
                EngramSelectedCell(
                    source_id=str(uuid4()),
                    source_revision_id=str(uuid4()),
                    accepted_at=now,
                    manifest_hash="a" * 64,
                    grant_id=str(uuid4()),
                    grant_revision=1,
                    cell_id=str(uuid4()),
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
            status: EngramOperationStatus = "committed"
            failure_code: EngramOperationFailureCode | None = None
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
        if self.receipt.operation_id != request.operation_id:
            raise ValueError("Mismatched operation_id on stored receipt")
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

        def use_brain(_config: RouterConfig, _audience: EngramAudience, _project_id: str) -> BrainStub:
            return selected_brain

        brain_client_factory = use_brain
    return EngramConsolidationService(
        lambda: config,
        brain_client_factory=brain_client_factory,
        generate=generate,
    )


def project_request(audience: EngramAudience | None = None) -> EngramConsolidationRequest:
    return EngramConsolidationRequest(
        operation_id=uuid4(),
        audience=audience or ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=PROJECT_ID),
    )


async def run_runner(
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


def engram_harness(
    config: RouterConfig,
    service: EngramConsolidationService,
    *,
    dispatcher: DispatcherService | None = None,
) -> RouterHarness:
    return RouterHarness(
        config=config,
        project_id=PROJECT_ID,
        tenants=(TENANT_ID,),
        redis_mode="disabled",
        engram_consolidation=service,
        dispatcher=dispatcher,
    )


def engram_token(harness: RouterHarness, permission: str) -> ContextToken:
    return harness.token(
        "denied",
        extra_permissions=(permission,),
        user_id="engram-test-user",
        ttl_s=60.0,
    )


async def run_consolidation_rpc(
    harness: RouterHarness,
    request: EngramConsolidationRequest,
    permission: str = "router:engram:consolidate",
) -> EngramOperationReceipt:
    return await harness.invoke_engram_rpc(
        "RunEngramConsolidation",
        request.model_dump(mode="json"),
        token=engram_token(harness, permission),
    )


@asynccontextmanager
async def registered_engram_projects(
    config: RouterConfig,
    service: EngramConsolidationService,
    dispatcher: DispatcherService,
    project_ids: Sequence[str],
) -> AsyncGenerator[list[ContextUnitPayload]]:
    """Register canonical project bundles via RouterHarness and clean graph_registry."""
    registry_keys_before = set(graph_registry.list_keys())
    responses: list[ContextUnitPayload] = []
    try:
        async with engram_harness(config, service, dispatcher=dispatcher) as harness:
            secret = harness.config.security.platform_secret or "test-secret-1234"
            for project_id in project_ids:
                set_signing_backend(HmacBackend(project_id, secret))
                bundle = ManifestBundleBuilder(
                    project_id=project_id,
                    allowed_tenants=(TENANT_ID,),
                    default_graph=_REGISTRATION_GRAPH_KEY,
                ).with_federated_tools(
                    _REGISTRATION_GRAPH_KEY,
                    [
                        {
                            "name": "medical_lookup",
                            "type": "bidi",
                            "description": "Read tenant-scoped medical records",
                            "config": {"graph_key": _REGISTRATION_GRAPH_KEY},
                        }
                    ],
                    allowed_tools=("medical_lookup",),
                )
                responses.append(await harness.register_manifest(bundle))
        yield responses
    finally:
        for graph_key in set(graph_registry.list_keys()) - registry_keys_before:
            graph_registry.unregister(graph_key)
