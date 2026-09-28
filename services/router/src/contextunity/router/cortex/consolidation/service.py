"""Router orchestration for one Brain-owned Engram operation receipt."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from contextunity.core import get_contextunit_logger
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import (
    EngramOperationReceipt,
    FinalizeEngramConsolidationRequest,
    GetEngramOperationReceiptRequest,
    RecordEngramOperationAttemptRequest,
)
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.engram_sources import SelectEngramSourcesReceipt, SelectEngramSourcesRequest
from contextunity.core.exceptions import ContextUnityError, PlatformServiceError
from contextunity.core.project_binding import ProjectBound
from contextunity.core.sdk import BrainClient
from contextunity.core.signing.service_auth import configure_service_signing_backend
from contextunity.core.tokens import ContextToken

from contextunity.router.core.config.engram_consolidation import EngramConsolidationSettings
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.modules.models.types import ModelRequest

from .models import EngramAudience, EngramConsolidationRequest, EngramOperationRef

logger = get_contextunit_logger(__name__)


class _BrainOperations(Protocol):
    async def select_engram_sources(
        self, request: SelectEngramSourcesRequest
    ) -> SelectEngramSourcesReceipt: ...

    async def record_engram_operation_attempt(
        self, request: RecordEngramOperationAttemptRequest
    ) -> EngramOperationReceipt: ...

    async def finalize_engram_consolidation(
        self, request: FinalizeEngramConsolidationRequest
    ) -> EngramOperationReceipt: ...

    async def get_engram_operation_receipt(
        self, request: GetEngramOperationReceiptRequest
    ) -> EngramOperationReceipt: ...

    async def close(self) -> None: ...


class EngramConsolidationService:
    """Own Brain access, runtime configuration, and receipt status for Router."""

    def __init__(
        self,
        config_getter: Callable[[], RouterConfig],
        *,
        brain_client_factory: Callable[
            [RouterConfig, ProjectEngramAudience | TenantEngramAudience, str], _BrainOperations
        ]
        | None = None,
        generate: Callable[[RouterConfig, ModelRequest], Awaitable[str]] | None = None,
    ) -> None:
        self._config_getter = config_getter
        self._brain_client_factory = brain_client_factory or _brain_client_for
        self._generate = generate

    def config(self) -> RouterConfig:
        """Read one resolved Router configuration snapshot for an operation."""
        return self._config_getter()

    def settings(self) -> EngramConsolidationSettings:
        return self.config().memory.engram_consolidation

    @property
    def generate_override(self) -> Callable[[RouterConfig, ModelRequest], Awaitable[str]] | None:
        """Expose the optional model seam used by focused Router tests."""
        return self._generate

    def open_brain_client(
        self,
        config: RouterConfig,
        audience: EngramAudience,
        producer_project_id: str,
    ) -> _BrainOperations:
        """Create a Brain client bound to one exact audience and producer project."""
        if not producer_project_id.strip():
            raise ContextUnityError(
                "Router consolidation requires a registered producer project",
                code="FAILED_PRECONDITION",
            )
        return self._brain_client_factory(config, audience, producer_project_id)

    async def status(
        self, reference: EngramOperationRef, *, producer_project_id: str
    ) -> EngramOperationReceipt:
        """Return Brain's exact operation receipt without creating Router state."""
        config = self.config()
        if not config.memory.engram_consolidation.enabled:
            raise ContextUnityError(
                "Router Engram consolidation is disabled", code="FAILED_PRECONDITION"
            )
        client = self.open_brain_client(config, reference.audience, producer_project_id)
        try:
            return await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(
                    operation_id=reference.operation_id, audience=reference.audience
                )
            )
        finally:
            await client.close()


class _ConsolidationRunner(Protocol):
    async def run(
        self,
        request: EngramConsolidationRequest,
        *,
        initiator_user_id: str | None,
        producer_project_id: str,
    ) -> EngramOperationReceipt: ...


@dataclass(frozen=True, slots=True)
class ConsolidationTarget:
    """One registered audience and the exact project used to authenticate its work."""

    audience: EngramAudience
    producer_project_id: str


class ConsolidationTimer:
    """Own timer lifecycle and derive work only from active registered scopes."""

    def __init__(
        self,
        runner: _ConsolidationRunner,
        active_scopes: Callable[[], tuple[ConsolidationTarget, ...]],
        settings: Callable[[], EngramConsolidationSettings],
    ) -> None:
        self._runner = runner
        self._active_scopes = active_scopes
        self._settings = settings
        self._stop = asyncio.Event()

    async def run_once(self) -> None:
        """Run at most the configured number of active registered scopes."""
        settings = self._settings()
        if not settings.enabled:
            return
        bucket = int(datetime.now(UTC).timestamp()) // settings.interval_seconds
        targets = self._active_scopes()
        if targets:
            start = bucket % len(targets)
            targets = targets[start:] + targets[:start]
        completed_operations: set[UUID] = set()
        for target in targets[: settings.max_targets_per_tick]:
            audience = target.audience
            if isinstance(audience, ProjectEngramAudience):
                scope_key = f"project/{audience.tenant_id}/{audience.project_id}"
            else:
                scope_key = f"tenant/{audience.tenant_id}"
            operation_id = uuid5(
                NAMESPACE_URL,
                f"contextunity.router/engram/{scope_key}/{bucket}",
            )
            if operation_id in completed_operations:
                continue
            try:
                receipt = await self._runner.run(
                    EngramConsolidationRequest(operation_id=operation_id, audience=audience),
                    initiator_user_id=None,
                    producer_project_id=target.producer_project_id,
                )
                if receipt.operation_id != operation_id or receipt.audience != audience:
                    raise PlatformServiceError(
                        "Brain returned an Engram receipt for a different operation scope",
                        code="DATA_LOSS",
                    )
                log_completed = (
                    logger.info if receipt.status in {"committed", "no_change"} else logger.warning
                )
                log_completed(
                    "Router Engram consolidation completed operation_id=%s status=%s",
                    str(operation_id),
                    receipt.status,
                    extra={
                        "operation_id": str(operation_id),
                        "receipt_status": receipt.status,
                        "engram_id": str(receipt.engram_id)
                        if receipt.engram_id is not None
                        else None,
                    },
                )
                completed_operations.add(operation_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Router Engram consolidation failed operation_id=%s",
                    str(operation_id),
                    extra={"operation_id": str(operation_id), "failure_type": type(exc).__name__},
                )

    async def run_forever(self) -> None:
        """Run interval buckets until Router shutdown asks the owned task to stop."""
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._settings().interval_seconds)
            except TimeoutError:
                await self.run_once()

    def stop(self) -> None:
        """Request cooperative shutdown of the process-local timer."""
        self._stop.set()


def _brain_client_for(
    config: RouterConfig,
    audience: ProjectEngramAudience | TenantEngramAudience,
    producer_project_id: str,
) -> BrainClient:
    """Mint a short-lived signed Router service token for one exact Brain scope."""
    if not producer_project_id.strip():
        raise ContextUnityError(
            "Tenant receipt requires its exact producer project", code="FAILED_PRECONDITION"
        )
    try:
        backend = configure_service_signing_backend(
            config.security,
            project_id=producer_project_id,
            local_mode=config.local_mode,
            shield_enabled=bool(config.shield_url.strip()),
            shield_url=config.shield_url.strip(),
            service_name="router",
            allowed_tenants=(audience.tenant_id,),
            register_global=False,
        )
    except Exception as exc:
        raise PlatformServiceError(
            "Router Engram service signing is unavailable", code="UNAVAILABLE"
        ) from exc
    issued_at = time.time()
    token = ContextToken(
        token_id=str(uuid4()),
        project_binding=ProjectBound(producer_project_id),
        permissions=("brain:engram:consolidate",),
        allowed_tenants=(audience.tenant_id,),
        exp_unix=issued_at + 299,
        iat=issued_at,
        provenance=("service:contextunity.router:engram_consolidation",),
        service_binding=EngramServiceBinding(
            issuer="contextunity.router",
            service_id="contextunity.router",
            purpose="engram_consolidation",
            tenant_id=audience.tenant_id,
            producer_project_id=producer_project_id,
            audience=audience,
        ),
    )
    return BrainClient(
        host=config.brain_url, token=token, tenant_id=audience.tenant_id, auth_backend=backend
    )
