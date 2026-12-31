"""Closed ToolExecutorStream BiDi protocol handler."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import Protocol
from uuid import UUID

import grpc
from contextunity.core import ContextUnit, contextunit_pb2, get_contextunit_logger
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.sdk.payload import wire_payload_from_field
from contextunity.core.sdk.streaming.delivery import (
    AcceptedAck,
    DeliveryProtocolError,
    ExecutorHeartbeat,
    ExecutorReady,
    ExecutorRegistered,
    FinalDeliveryReceipt,
    RouterKeepalive,
    parse_delivery_message,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload
from grpc.aio import ServicerContext

from contextunity.router.service.mixins.execution.types import ProjectToolMap
from contextunity.router.service.stream_executors import (
    StreamExecutorManager,
    get_stream_executor_manager,
)

logger = get_contextunit_logger(__name__)


class StreamHost(Protocol):
    _project_tools: dict[str, list[str]]

    async def stream_reader(
        self,
        request_iterator: AsyncIterator[contextunit_pb2.ContextUnit],
        manager: StreamExecutorManager,
        send_queue: asyncio.Queue[ContextUnitPayload | None],
        ctx: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
        auth_ctx: VerifiedAuthContext,
    ) -> None: ...


class StreamMixin:
    """Mixin providing the authenticated closed delivery stream."""

    _project_tools: ProjectToolMap = {}

    async def ToolExecutorStream(
        self: StreamHost,
        request_iterator: AsyncIterator[contextunit_pb2.ContextUnit],
        context: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        from contextunity.core.authz.context import get_auth_context

        auth_ctx = get_auth_context()
        if auth_ctx is None:
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "verified auth token required")
        manager = get_stream_executor_manager()
        send_queue: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()
        stream_done = manager.track_stream(send_queue)
        reader_task = asyncio.create_task(
            self.stream_reader(request_iterator, manager, send_queue, context, auth_ctx)
        )
        try:
            while not context.cancelled():
                try:
                    payload = await asyncio.wait_for(send_queue.get(), timeout=30.0)
                except asyncio.TimeoutError:
                    payload = RouterKeepalive().to_payload()
                if payload is None:
                    break
                yield ContextUnit(
                    payload=payload,
                    provenance=["router:tool_delivery:v1"],
                ).to_protobuf(contextunit_pb2)
        finally:
            _ = reader_task.cancel()
            # Release before any await: a cancelled handler abandons a reader still
            # closing its iterator, and untracking publishes completed teardown.
            # ``_authorize_ready`` confines registration to the bound project.
            binding = auth_ctx.project_binding
            if isinstance(binding, ProjectBound):
                _ = manager.unregister(binding.project_id, send_queue=send_queue)
            try:
                # ``wait`` raises only when this handler itself is cancelled.
                _ = await asyncio.wait({reader_task})
            finally:
                manager.untrack_stream(send_queue, stream_done)
            if not reader_task.cancelled():
                reader_task.result()

    async def stream_reader(
        self,
        request_iterator: AsyncIterator[contextunit_pb2.ContextUnit],
        manager: StreamExecutorManager,
        send_queue: asyncio.Queue[ContextUnitPayload | None],
        ctx: ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
        auth_ctx: VerifiedAuthContext,
    ) -> None:
        project_id: str | None = None
        executor_instance_id: UUID | None = None
        try:
            async for wire in request_iterator:
                raw = wire_payload_from_field(wire.payload)
                try:
                    manager.validate_message_size(raw)
                    message = parse_delivery_message(raw)
                except ValueError:
                    await ctx.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        "unknown or malformed tool-delivery protocol message",
                    )
                    return
                if isinstance(message, ExecutorReady):
                    if project_id is not None:
                        await ctx.abort(
                            grpc.StatusCode.FAILED_PRECONDITION, "duplicate executor_ready"
                        )
                        return
                    project_id = message.project_id
                    executor_instance_id = message.executor_instance_id
                    try:
                        self._authorize_ready(auth_ctx, message)
                    except PermissionError as exc:
                        await ctx.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
                        return
                    registered = set(self._project_tools.get(project_id, []))
                    extra = set(message.tools) - registered
                    if extra:
                        await send_queue.put(
                            DeliveryProtocolError(error_code="unregistered_tool").to_payload()
                        )
                        return
                    _ = manager.register(
                        project_id,
                        message.executor_instance_id,
                        message.tools,
                        send_queue,
                        resume_window_seconds=message.resume_window_seconds,
                    )
                    await send_queue.put(
                        ExecutorRegistered(
                            project_id=project_id,
                            executor_instance_id=message.executor_instance_id,
                        ).to_payload()
                    )
                elif isinstance(message, AcceptedAck):
                    if project_id is None or executor_instance_id is None:
                        await ctx.abort(
                            grpc.StatusCode.FAILED_PRECONDITION, "executor_ready required"
                        )
                        return
                    if message.executor_instance_id != executor_instance_id:
                        await ctx.abort(
                            grpc.StatusCode.PERMISSION_DENIED, "executor instance mismatch"
                        )
                        return
                    manager.resolve_ack(project_id, message)
                elif isinstance(message, FinalDeliveryReceipt):
                    if project_id is None or executor_instance_id is None:
                        await ctx.abort(
                            grpc.StatusCode.FAILED_PRECONDITION, "executor_ready required"
                        )
                        return
                    if message.executor_instance_id != executor_instance_id:
                        await ctx.abort(
                            grpc.StatusCode.PERMISSION_DENIED, "executor instance mismatch"
                        )
                        return
                    manager.resolve_receipt(project_id, message)
                elif isinstance(message, ExecutorHeartbeat):
                    if project_id is None or executor_instance_id is None:
                        await ctx.abort(
                            grpc.StatusCode.FAILED_PRECONDITION, "executor_ready required"
                        )
                        return
                    if message.executor_instance_id != executor_instance_id:
                        await ctx.abort(
                            grpc.StatusCode.PERMISSION_DENIED, "executor instance mismatch"
                        )
                        return
                else:
                    await ctx.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        "message direction is not accepted from project executor",
                    )
                    return
        except asyncio.CancelledError:
            logger.info("ToolExecutorStream reader cancelled: project=%s", project_id or "unknown")
        finally:
            # Release as soon as the reader ends; the queue identity check keeps a
            # rejected or replaced stream from releasing another live executor.
            if project_id is not None:
                _ = manager.unregister(project_id, send_queue=send_queue)
            with contextlib.suppress(asyncio.QueueFull):
                send_queue.put_nowait(None)

    @staticmethod
    def _authorize_ready(auth_ctx: VerifiedAuthContext, ready: ExecutorReady) -> None:
        token = auth_ctx.token
        binding = auth_ctx.project_binding
        if not isinstance(binding, ProjectBound) or binding.project_id != ready.project_id:
            raise PermissionError("token project does not match executor project")
        # Project binding authorizes this stream. ``allowed_tenants`` scopes
        # delivery requests and intentionally need not contain the project id.
        if not (
            token.has_permission("stream:executor")
            or token.has_permission(f"stream:executor:{ready.project_id}")
        ):
            raise PermissionError("stream executor permission required")


__all__ = ["StreamMixin"]
