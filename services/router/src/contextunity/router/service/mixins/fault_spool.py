"""Authorized Router-local FaultSpool operator RPC handlers."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.authz.context import require_auth_context
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolOperatorStatus,
    FaultSpoolPolicyDisposition,
    FaultSpoolTerminalPurgeResult,
)
from contextunity.core.sdk.payload import get_int, get_required_str
from grpc.aio import ServicerContext

from contextunity.router.core.config.main import get_core_config
from contextunity.router.cortex.fault_spool import get_router_fault_spool, replay_router_fault_spool
from contextunity.router.cortex.fault_spool_store import fault_spool_operator_record
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service_health import publish_fault_spool_status

ContextUnit = contextunit_pb2.ContextUnit


class FaultSpoolMixin:
    """Expose the current Router instance's sanitized spool operator surface."""

    async def GetFaultSpoolStatus(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Return gate-aware tenant-free state without opening a disabled spool."""
        unit = parse_unit(request)
        operator_status = await _operator_status()
        return make_response(
            payload={"fault_spool": operator_status.model_dump(mode="json")},
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    async def ListFaultSpoolRecords(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Return bounded safe record projections from this Router instance only."""
        unit = parse_unit(request)
        payload = unit.payload
        limit = get_int(payload, "limit", default=20)
        if limit < 1 or limit > 100:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "fault spool limit must be between 1 and 100",
            )
        if not _fault_spool_enabled():
            return make_response(
                payload={
                    "fault_spool": FaultSpoolOperatorStatus(enabled=False).model_dump(mode="json"),
                    "records": [],
                },
                trace_id=str(unit.trace_id),
                security=unit.security,
            )
        spool = get_router_fault_spool()
        records = await asyncio.to_thread(spool.inspect, limit=limit)
        return make_response(
            payload={
                "fault_spool": (await _operator_status()).model_dump(mode="json"),
                "records": [
                    fault_spool_operator_record(record).model_dump(mode="json")
                    for record in records
                ],
            },
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    async def ReplayFaultSpool(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Run one C0-bounded replay batch under Router service tenant authority."""
        unit = parse_unit(request)
        if not _fault_spool_enabled():
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION, "Router FaultSpool is disabled"
            )
        batch = await replay_router_fault_spool()
        return make_response(
            payload={"batch": batch.model_dump(mode="json")},
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    async def DiscardFaultSpoolRecord(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Persist an authenticated policy disposition; never silently skip a record."""
        unit = parse_unit(request)
        if not _fault_spool_enabled():
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION, "Router FaultSpool is disabled"
            )
        payload = unit.payload
        try:
            record_id = UUID(get_required_str(payload, "record_id"))
        except ValueError:
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT, "fault spool record_id must be a UUID"
            )
            raise AssertionError("gRPC abort did not terminate request")
        auth = require_auth_context()
        actor_id = auth.token.agent_id or auth.token.user_id or auth.token.token_id
        disposition = FaultSpoolPolicyDisposition(
            disposition_id=get_required_str(payload, "disposition_id"),
            actor_id=actor_id,
            reason_code=get_required_str(payload, "reason_code"),
            disposed_at=datetime.now(UTC),
        )
        discarded = await asyncio.to_thread(
            get_router_fault_spool().discard_by_policy,
            record_id,
            disposition,
        )
        return make_response(
            payload={"record": fault_spool_operator_record(discarded).model_dump(mode="json")},
            trace_id=str(unit.trace_id),
            security=unit.security,
        )

    async def PurgeFaultSpoolTerminalRecords(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Run the C0 retention purge after interceptor-enforced operator authorization."""
        unit = parse_unit(request)
        if not _fault_spool_enabled():
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION, "Router FaultSpool is disabled"
            )
        auth = require_auth_context()
        actor_id = auth.token.agent_id or auth.token.user_id or auth.token.token_id
        result: FaultSpoolTerminalPurgeResult = await asyncio.to_thread(
            get_router_fault_spool().purge_terminal,
            actor_id=actor_id,
        )
        return make_response(
            payload={"purge": result.model_dump(mode="json")},
            trace_id=str(unit.trace_id),
            security=unit.security,
        )


async def _operator_status() -> FaultSpoolOperatorStatus:
    if not _fault_spool_enabled():
        return FaultSpoolOperatorStatus(enabled=False)
    status = await asyncio.to_thread(get_router_fault_spool().status)
    _ = await publish_fault_spool_status(status)
    return FaultSpoolOperatorStatus(enabled=True, status=status)


def _fault_spool_enabled() -> bool:
    return get_core_config().memory.udb.fault_spool_enabled


__all__ = ["FaultSpoolMixin"]
