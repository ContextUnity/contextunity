"""Single Router owner for closed federated-tool delivery and active-run resume."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from hashlib import sha256
from uuid import UUID, uuid4

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.streaming.delivery import (
    AcceptedAck,
    DeliveryRequest,
    DeliveryStatusRequest,
    FinalDeliveryReceipt,
)
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from contextunity.router.modules.observability.tool_effects import (
    ToolAdapterOutcome,
    ToolAdapterTerminalError,
    ToolAdapterTerminalEvidence,
)
from contextunity.router.service.stream_result import validate_stream_result

logger = get_contextunit_logger(__name__)


class DeliveryUnknownError(ConnectionError):
    """Delivery outcome cannot be proven and therefore cannot be replayed."""


@dataclass(slots=True)
class PendingRequest:
    """One active GraphRun delivery retained across stream replacement."""

    request: DeliveryRequest
    future: asyncio.Future[ToolAdapterOutcome[JsonDict]]
    accepted: asyncio.Event = field(default_factory=asyncio.Event)
    sent_executor_instance_id: UUID | None = None
    resume_attempts: int = 0
    created_at: float = field(default_factory=time.monotonic)
    resume_deadline: float = 0.0


@dataclass(slots=True)
class StreamExecutor:
    """One authenticated project executor session."""

    project_id: str
    executor_instance_id: UUID
    tool_names: frozenset[str]
    resume_window_seconds: int
    send_queue: asyncio.Queue[ContextUnitPayload | None]
    pending: dict[UUID, PendingRequest] = field(default_factory=dict)


class StreamExecutorManager:
    """Bounded delivery, ACK, status and resume owner for active graph runs."""

    def __init__(self) -> None:
        from contextunity.router.core.config.main import get_core_config

        cfg = get_core_config().federated_delivery
        self._max_pending = cfg.max_pending_per_project
        self._max_message_bytes = cfg.max_message_bytes
        self._ack_timeout = cfg.ack_timeout_seconds
        self._resume_window_seconds = cfg.resume_window_seconds
        self._max_resume_attempts = cfg.max_resume_attempts
        self._executors: dict[str, StreamExecutor] = {}
        self._suspended: dict[str, dict[UUID, PendingRequest]] = {}
        self._streams: dict[
            int, tuple[asyncio.Queue[ContextUnitPayload | None], asyncio.Event]
        ] = {}

    def track_stream(self, send_queue: asyncio.Queue[ContextUnitPayload | None]) -> asyncio.Event:
        done = asyncio.Event()
        self._streams[id(send_queue)] = (send_queue, done)
        return done

    def untrack_stream(
        self, send_queue: asyncio.Queue[ContextUnitPayload | None], done: asyncio.Event
    ) -> None:
        _ = self._streams.pop(id(send_queue), None)
        done.set()

    def register(
        self,
        project_id: str,
        executor_instance_id: UUID,
        tool_names: Iterable[str],
        send_queue: asyncio.Queue[ContextUnitPayload | None],
        *,
        resume_window_seconds: int = 300,
    ) -> StreamExecutor:
        previous = self._executors.get(project_id)
        pending = previous.pending if previous is not None else self._suspended.pop(project_id, {})
        effective_resume_window = min(self._resume_window_seconds, resume_window_seconds)
        executor = StreamExecutor(
            project_id=project_id,
            executor_instance_id=executor_instance_id,
            tool_names=frozenset(tool_names),
            resume_window_seconds=effective_resume_window,
            send_queue=send_queue,
            pending=pending,
        )
        if previous is not None and previous.send_queue is not send_queue:
            with contextlib.suppress(asyncio.QueueFull):
                previous.send_queue.put_nowait(None)
        self._executors[project_id] = executor
        now = time.monotonic()
        for item in pending.values():
            if item.future.done() or item.sent_executor_instance_id is None:
                continue
            item.resume_deadline = min(
                item.resume_deadline,
                item.created_at + effective_resume_window,
            )
            if now > item.resume_deadline:
                self._fail(item, DeliveryUnknownError("delivery resume window expired"))
                continue
            status = DeliveryStatusRequest(
                delivery_id=item.request.delivery_id,
                operation_id=item.request.operation_id,
                idempotency_key=item.request.idempotency_key,
                previous_executor_instance_id=item.sent_executor_instance_id,
            )
            self._put_nowait(executor, status.to_payload())
        logger.info("Stream executor registered: project=%s tools=%s", project_id, tool_names)
        return executor

    def unregister(
        self,
        project_id: str,
        send_queue: asyncio.Queue[ContextUnitPayload | None] | None = None,
    ) -> bool:
        executor = self._executors.get(project_id)
        if executor is None:
            return False
        if send_queue is not None and executor.send_queue is not send_queue:
            return False
        _ = self._executors.pop(project_id, None)
        if executor.pending:
            self._suspended[project_id] = executor.pending
        logger.info("Stream executor suspended: project=%s", project_id)
        return True

    async def drain_all(self) -> None:
        streams = list(self._streams.values())
        for send_queue, _done in streams:
            with contextlib.suppress(asyncio.QueueFull):
                send_queue.put_nowait(None)
        waits = [done.wait() for _queue, done in streams if not done.is_set()]
        if waits:
            with contextlib.suppress(TimeoutError):
                _ = await asyncio.wait_for(asyncio.gather(*waits), timeout=1.5)

    def is_available(self, project_id: str, tool_name: str) -> bool:
        executor = self._executors.get(project_id)
        return executor is not None and tool_name in executor.tool_names

    async def execute(
        self,
        project_id: str,
        tool_name: str,
        args: dict[str, object],
        timeout: float = 30.0,
        *,
        operation_id: UUID | None = None,
        idempotency_key: UUID | None = None,
    ) -> ToolAdapterOutcome[JsonDict]:
        executor = self._executors.get(project_id)
        if executor is None or tool_name not in executor.tool_names:
            raise ConnectionError(f"No active stream for project '{project_id}' tool '{tool_name}'")
        if len(executor.pending) >= self._max_pending:
            raise ConnectionError("Federated delivery pending budget exhausted")

        caller_tenant, user_id = self._resolve_caller(project_id)
        op_id = operation_id or uuid4()
        stable_key = idempotency_key or op_id
        delivery_id = uuid4()
        deadline_unix_ms = int((time.time() + timeout) * 1000)
        if not is_json_dict(args):
            raise ValueError("federated delivery arguments must be a JSON object")
        digest = sha256(json_dumps(args, sort_keys=True).encode("utf-8")).hexdigest()
        request = DeliveryRequest(
            delivery_id=delivery_id,
            operation_id=op_id,
            idempotency_key=stable_key,
            attempt_id=uuid4(),
            project_id=project_id,
            caller_tenant=caller_tenant,
            user_id=user_id or None,
            tool=tool_name,
            deadline_unix_ms=deadline_unix_ms,
            input_digest=digest,
            args=args,
        )
        loop = asyncio.get_running_loop()
        future: asyncio.Future[ToolAdapterOutcome[JsonDict]] = loop.create_future()
        created_at = time.monotonic()
        pending = PendingRequest(
            request=request,
            future=future,
            sent_executor_instance_id=executor.executor_instance_id,
            created_at=created_at,
            resume_deadline=created_at + executor.resume_window_seconds,
        )
        executor.pending[delivery_id] = pending
        self._put_nowait(executor, request.to_payload())
        try:
            await asyncio.wait_for(pending.accepted.wait(), timeout=min(timeout, self._ack_timeout))
            remaining = max(0.001, deadline_unix_ms / 1000 - time.time())
            return await asyncio.wait_for(asyncio.shield(future), timeout=remaining)
        except asyncio.TimeoutError as exc:
            raise DeliveryUnknownError(
                f"Federated delivery outcome unknown: project={project_id} tool={tool_name}"
            ) from exc
        finally:
            current = self._executors.get(project_id)
            if current is not None:
                _ = current.pending.pop(delivery_id, None)
            suspended = self._suspended.get(project_id)
            if suspended is not None:
                _ = suspended.pop(delivery_id, None)
                if not suspended:
                    _ = self._suspended.pop(project_id, None)

    def resolve_ack(self, project_id: str, ack: AcceptedAck) -> None:
        pending = self._pending(project_id, ack.delivery_id)
        if pending is None:
            return
        if (
            ack.operation_id != pending.request.operation_id
            or ack.idempotency_key != pending.request.idempotency_key
            or ack.executor_instance_id != pending.sent_executor_instance_id
        ):
            self._fail(pending, ValueError("conflicting delivery acknowledgement"))
            return
        pending.accepted.set()

    def resolve_receipt(self, project_id: str, receipt: FinalDeliveryReceipt) -> None:
        pending = self._pending(project_id, receipt.delivery_id)
        if pending is None:
            return
        executor = self._executors.get(project_id)
        expected_instance = (
            executor.executor_instance_id
            if receipt.outcome == "status" and executor is not None
            else pending.sent_executor_instance_id
        )
        if (
            receipt.operation_id != pending.request.operation_id
            or receipt.idempotency_key != pending.request.idempotency_key
            or receipt.executor_instance_id != expected_instance
        ):
            self._fail(pending, ValueError("conflicting final delivery receipt"))
            return
        # A correlated terminal/status receipt supersedes a lost AcceptedAck.
        pending.accepted.set()
        if receipt.effect_state == "not_started" and receipt.replay_safe:
            if (
                executor is None
                or time.monotonic() > pending.resume_deadline
                or pending.request.tool not in executor.tool_names
                or pending.resume_attempts >= self._max_resume_attempts
            ):
                self._fail(pending, DeliveryUnknownError("safe delivery resume unavailable"))
                return
            pending.resume_attempts += 1
            pending.sent_executor_instance_id = executor.executor_instance_id
            self._put_nowait(executor, pending.request.to_payload())
            return
        if receipt.outcome != "result" or receipt.result is None:
            self._fail(
                pending,
                ToolAdapterTerminalError(
                    ToolAdapterTerminalEvidence(
                        receipt_id=receipt.delivery_id,
                        operation_id=receipt.operation_id,
                        idempotency_key=receipt.idempotency_key,
                        effect_state=receipt.effect_state,
                        replay_safe=receipt.replay_safe,
                        effect_or_result_hash=receipt.result_digest,
                    )
                ),
            )
            return
        try:
            result = validate_stream_result(receipt.result)
        except ValueError as exc:
            self._fail(pending, ValueError(f"Invalid stream result: {exc}"))
            return
        result_digest = sha256(json_dumps(result, sort_keys=True).encode("utf-8")).hexdigest()
        if receipt.result_digest != result_digest:
            self._fail(pending, ValueError("final delivery receipt result digest mismatch"))
            return
        if not pending.future.done():
            pending.future.set_result(
                ToolAdapterOutcome(
                    result=result,
                    receipt_id=receipt.delivery_id,
                    operation_id=receipt.operation_id,
                    idempotency_key=receipt.idempotency_key,
                    effect_state=receipt.effect_state,
                    replay_safe=receipt.replay_safe,
                    effect_or_result_hash=receipt.result_digest,
                )
            )

    def get_executor(self, project_id: str) -> StreamExecutor | None:
        return self._executors.get(project_id)

    def _pending(self, project_id: str, delivery_id: UUID) -> PendingRequest | None:
        executor = self._executors.get(project_id)
        if executor is not None:
            item = executor.pending.get(delivery_id)
            if item is not None:
                return item
        return self._suspended.get(project_id, {}).get(delivery_id)

    def validate_message_size(self, payload: object) -> None:
        """Enforce the C0 wire budget in either stream direction."""
        size = len(json_dumps(payload).encode("utf-8"))
        if size > self._max_message_bytes:
            raise ValueError("federated delivery message exceeds C0 byte budget")

    def _put_nowait(self, executor: StreamExecutor, payload: ContextUnitPayload) -> None:
        self.validate_message_size(payload)
        executor.send_queue.put_nowait(payload)

    @staticmethod
    def _fail(pending: PendingRequest, exc: BaseException) -> None:
        pending.accepted.set()
        if not pending.future.done():
            pending.future.set_exception(exc)

    @staticmethod
    def _resolve_caller(project_id: str) -> tuple[str, str]:
        from contextunity.core.authz import resolve_token_tenant
        from contextunity.core.tokens import ProjectBound

        from contextunity.router.core.context import require_access_token

        token = require_access_token()
        tenant = resolve_token_tenant(token, boundary="Federated stream execution")
        binding = token.project_binding
        if not isinstance(binding, ProjectBound) or binding.project_id != project_id:
            raise SecurityError("Federated delivery target does not match token project binding")
        if not tenant:
            raise SecurityError("Federated delivery requires a verified caller tenant")
        return tenant, token.user_id or ""


_manager: StreamExecutorManager | None = None


def get_stream_executor_manager() -> StreamExecutorManager:
    global _manager
    if _manager is None:
        _manager = StreamExecutorManager()
    return _manager


__all__ = [
    "DeliveryUnknownError",
    "PendingRequest",
    "StreamExecutor",
    "StreamExecutorManager",
    "get_stream_executor_manager",
]
