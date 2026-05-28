"""Stream mixin — ToolExecutorStream bidi stream handler."""

from __future__ import annotations

import asyncio
import contextlib
import secrets
import threading
from typing import Protocol

import grpc
from contextunity.core import ContextUnit, contextunit_pb2, get_contextunit_logger
from contextunity.core.discovery import get_project_stream_secret
from google.protobuf.json_format import MessageToDict

from contextunity.router.service.stream_executors import get_stream_executor_manager

logger = get_contextunit_logger(__name__)


class StreamHost(Protocol):
    _stream_secrets: dict[str, str]
    _stream_secrets_lock: threading.Lock

    async def _stream_reader(
        self,
        request_iterator,
        manager,
        send_queue: asyncio.Queue[dict[str, object] | None],
        context,
        auth_ctx,
    ) -> None: ...


class StreamMixin:
    """Mixin providing ToolExecutorStream bidi RPC handler."""

    async def ToolExecutorStream(self: StreamHost, request_iterator, context):
        """Handle bidirectional stream for project-side tool execution.

        This is an async generator: yields ContextUnit messages to the project
        while concurrently reading from request_iterator.

        Flow:
        1. Project sends 'ready' with project_id and tool list
        2. Router yields 'execute' requests when tools are invoked
        3. Project sends 'result' or 'error' responses
        """
        manager = get_stream_executor_manager()
        project_id: str | None = None
        send_queue: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
        stream_done = manager.track_stream(send_queue)

        # Start background task to read incoming messages from project
        from contextunity.core.authz.context import get_auth_context

        auth_ctx = get_auth_context()
        if auth_ctx is None:
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED,
                "ToolExecutorStream requires a verified auth token",
            )
            return

        reader_task = asyncio.create_task(
            self._stream_reader(request_iterator, manager, send_queue, context, auth_ctx)
        )

        try:
            # Yield outgoing messages to project
            while not context.cancelled():
                try:
                    message = await asyncio.wait_for(send_queue.get(), timeout=30.0)
                except asyncio.TimeoutError:
                    # Send keepalive
                    unit = ContextUnit(
                        payload={"action": "keepalive"},
                        provenance=["router:stream_keepalive"],
                    )
                    yield unit.to_protobuf(contextunit_pb2)
                    continue

                # Check if reader signalled shutdown
                if message is None:
                    break

                # Extract project_id from ready message for logging
                if message.get("action") == "_registered":
                    pid = message.get("project_id")
                    project_id = pid if isinstance(pid, str) else None
                    continue

                unit = ContextUnit(
                    payload=message,
                    provenance=["router:stream_executor"],
                )
                yield unit.to_protobuf(contextunit_pb2)

        except asyncio.CancelledError:
            logger.info(
                "ToolExecutorStream sender stopped (server shutdown/cancel): project_id=%s",
                project_id or "unknown",
            )
        except Exception as e:  # graceful-degrade: stream cleanup must not crash
            logger.warning(
                "ToolExecutorStream sender ended: project=%s error=%s",
                project_id or "unknown",
                e,
            )
        finally:
            reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reader_task
            if project_id:
                manager.unregister(project_id)
                logger.info(
                    "ToolExecutorStream: project '%s' disconnected",
                    project_id,
                )
            manager.untrack_stream(send_queue, stream_done)

    async def _stream_reader(
        self: StreamHost,
        request_iterator,
        manager,
        send_queue: asyncio.Queue[dict[str, object] | None],
        context,
        auth_ctx,
    ):
        """Read incoming messages from project stream.

        Runs as background task. Processes ready, result, error, heartbeat.
        """
        project_id: str | None = None

        try:
            async for msg in request_iterator:
                payload = MessageToDict(msg.payload)
                action = payload.get("action", "")

                if action == "ready":
                    project_id = payload.get("project_id", "")
                    tool_names = payload.get("tools", [])
                    stream_secret = payload.get("stream_secret", "")

                    if not project_id or not tool_names:
                        logger.warning(
                            "ToolExecutorStream: invalid ready — project_id=%s tools=%s",
                            project_id,
                            tool_names,
                        )
                        continue

                    token = auth_ctx.token
                    token_project = auth_ctx.project_id or ""
                    if token_project and token_project != project_id:
                        await context.abort(
                            grpc.StatusCode.PERMISSION_DENIED,
                            "ToolExecutorStream token project does not match ready.project_id",
                        )
                        return
                    if not token.can_access_tenant(project_id):
                        await context.abort(
                            grpc.StatusCode.PERMISSION_DENIED,
                            "ToolExecutorStream token is not scoped to ready.project_id",
                        )
                        return
                    if not (
                        token.has_permission("stream:executor")
                        or token.has_permission(f"stream:executor:{project_id}")
                    ):
                        await context.abort(
                            grpc.StatusCode.PERMISSION_DENIED,
                            "ToolExecutorStream requires stream executor permission",
                        )
                        return

                    # ── Verify stream secret ─────────────────────────
                    # Secret is generated on every RegisterManifest and cached
                    # both in memory and Redis so restarts or multi-router
                    # deployments can accept the project reconnect.

                    with self._stream_secrets_lock:
                        stored = self._stream_secrets.get(project_id)
                    if not stored:
                        stored = get_project_stream_secret(project_id)
                        if stored:
                            with self._stream_secrets_lock:
                                self._stream_secrets[project_id] = stored

                    if not stored:
                        logger.warning(
                            "ToolExecutorStream: no stored secret for "
                            "project '%s' — register or re-register tools first.",
                            project_id,
                        )
                        await send_queue.put(
                            {
                                "action": "error",
                                "error": (
                                    f"No stream secret found for project "
                                    f"'{project_id}'. Register tools first "
                                    f"to obtain a stream_secret."
                                ),
                            }
                        )
                        continue

                    if not secrets.compare_digest(stored.encode(), stream_secret.encode()):
                        logger.warning(
                            "ToolExecutorStream: authentication FAILED for "
                            "project '%s' — stream_secret mismatch.",
                            project_id,
                        )
                        await send_queue.put(
                            {
                                "action": "error",
                                "error": (
                                    f"Stream authentication failed for project "
                                    f"'{project_id}'. Invalid stream_secret. "
                                    f"Re-register tools to obtain a new secret."
                                ),
                            }
                        )
                        continue

                    logger.info(
                        "ToolExecutorStream: project '%s' authenticated",
                        project_id,
                    )

                    manager.register(project_id, tool_names, send_queue)
                    logger.info(
                        "ToolExecutorStream: project '%s' authenticated and ready, tools=%s",
                        project_id,
                        tool_names,
                    )

                    # Signal the sender about the project
                    await send_queue.put(
                        {
                            "action": "_registered",
                            "project_id": project_id,
                        }
                    )

                elif action in ("result", "error"):
                    request_id = payload.get("request_id", "")
                    if not project_id or not request_id:
                        continue

                    if action == "error":
                        error_msg = payload.get("error", "Unknown error")
                        manager.resolve_result(
                            project_id,
                            request_id,
                            {"error": error_msg},
                        )
                        logger.warning(
                            "ToolExecutorStream: error from '%s' req=%s: %s",
                            project_id,
                            request_id,
                            error_msg,
                        )
                    else:
                        manager.resolve_result(project_id, request_id, payload)
                        logger.info(
                            "ToolExecutorStream: result from '%s' req=%s rows=%s",
                            project_id,
                            request_id,
                            payload.get("row_count", "?"),
                        )

                elif action == "heartbeat":
                    pass

                else:
                    logger.warning(
                        "ToolExecutorStream: unknown action '%s'",
                        action,
                    )

        except asyncio.CancelledError:
            logger.info(
                "ToolExecutorStream reader stopped (server shutdown/cancel): project_id=%s",
                project_id or "unknown",
            )
            return
        except Exception as e:  # graceful-degrade: stream cleanup must not crash
            logger.warning(
                "ToolExecutorStream reader ended: project=%s error=%s",
                project_id or "unknown",
                e,
            )
        finally:
            # Signal sender to stop
            with contextlib.suppress(asyncio.QueueFull):
                send_queue.put_nowait(None)


__all__ = ["StreamMixin"]
