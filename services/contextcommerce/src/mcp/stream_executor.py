"""Bidi stream executor — connects to Router's ToolExecutorStream.

ContextCommerce registers as a remote tool executor via a bidirectional gRPC stream.
When Router needs to execute tools (e.g. `export_unmatched_products`), it sends
the request through the stream, Commerce executes locally, and returns results.

Usage:
    # In apps.py ready():
    start_executor_stream(router_url, "traverse", ["bulk_link_products", "export_unmatched_products"])
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable

from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)

# ── Constants ──
_RECONNECT_DELAY_MIN = 5
_RECONNECT_DELAY_MAX = 30
_HEARTBEAT_INTERVAL = 30

_session_counter = 0
_session_lock = threading.Lock()


def _next_session() -> int:
    """Increment and return global session counter."""
    global _session_counter
    with _session_lock:
        _session_counter += 1
        return _session_counter


def start_executor_stream(
    router_url: str,
    project_id: str,
    tool_names: list[str],
    register_fn: Callable[[], str | None] | None = None,
    stream_secret: str = "",  # nosec B107
) -> threading.Thread:
    """Start bidi stream executor in a background daemon thread."""
    thread = threading.Thread(
        target=_run_stream_loop,
        args=(router_url, project_id, tool_names, register_fn, stream_secret),
        daemon=True,
        name=f"stream-executor-{project_id}",
    )
    thread.start()
    logger.info(
        "Started stream executor | project=%s tools=%s router=%s",
        project_id,
        tool_names,
        router_url,
    )
    return thread


def _run_stream_loop(
    router_url: str,
    project_id: str,
    tool_names: list[str],
    register_fn: Callable[[], str | None] | None = None,
    stream_secret: str = "",  # nosec B107
):
    """Reconnect loop — keeps stream alive with exponential backoff."""
    delay = _RECONNECT_DELAY_MIN

    while True:
        session = _next_session()
        is_reconnect = session > 1

        if is_reconnect:
            logger.info("Reconnecting (session #%d) | project=%s router=%s", session, project_id, router_url)
        else:
            logger.info("Connecting (session #%d) | project=%s router=%s", session, project_id, router_url)

        if is_reconnect and register_fn is not None:
            try:
                logger.info("Re-registering tools (session #%d)...", session)
                new_secret = register_fn()
                if new_secret:
                    stream_secret = new_secret
                logger.info("Re-registration OK (session #%d)", session)
                delay = _RECONNECT_DELAY_MIN
            except Exception as e:
                logger.warning(
                    "Re-registration failed (session #%d): %s — aborting session...",
                    session,
                    _format_grpc_error(e),
                )
                time.sleep(delay)
                delay = min(delay * 2, _RECONNECT_DELAY_MAX)
                continue

        try:
            _run_stream(router_url, project_id, tool_names, session, stream_secret)
            logger.warning("Stream ended gracefully (session #%d) | reconnecting immediately", session)
            delay = _RECONNECT_DELAY_MIN
        except Exception as e:
            reason = _format_grpc_error(e)
            logger.warning("Disconnected (session #%d): %s — retry in %ds", session, reason, delay)
        time.sleep(delay)
        delay = min(delay * 2, _RECONNECT_DELAY_MAX)


def _format_grpc_error(e: Exception) -> str:
    """Format gRPC error into a concise one-liner."""
    try:
        import grpc

        if isinstance(e, grpc.RpcError):
            code = e.code().name if hasattr(e.code(), "name") else str(e.code())
            details = e.details() or "no details"
            return f"gRPC {code}: {details}"
    except ImportError:
        pass
    return str(e)[:120]


def _run_stream(
    router_url: str,
    project_id: str,
    tool_names: list[str],
    session: int,
    stream_secret: str = "",  # nosec B107
):
    """Run a single stream session."""
    import grpc
    from contextcore import router_pb2_grpc
    from contextcore.grpc_utils import create_channel_sync
    from contextcore.signing import get_signing_backend
    from contextcore.token_utils import create_grpc_metadata_with_token
    from contextcore.tokens import ContextToken

    token = ContextToken(
        token_id=f"{project_id}-executor",
        permissions=("tool:execute", "stream:executor", "tools:register"),
        allowed_tenants=(project_id,),
        exp_unix=time.time() + 3600,
    )
    backend = get_signing_backend()
    metadata = create_grpc_metadata_with_token(token, backend=backend)

    channel = create_channel_sync(router_url)
    try:
        logger.info("Connected (session #%d) | channel ready", session)
        stub = router_pb2_grpc.RouterServiceStub(channel)
        response_queue: queue.Queue = queue.Queue()
        heartbeat_count = 0

        def request_generator():
            nonlocal heartbeat_count
            from contextcore import ContextUnit, context_unit_pb2

            ready_unit = ContextUnit(
                payload={
                    "action": "ready",
                    "project_id": project_id,
                    "tools": tool_names,
                    "stream_secret": stream_secret,
                },
                provenance=[f"{project_id}:stream_executor:ready"],
            )
            yield ready_unit.to_protobuf(context_unit_pb2)
            logger.info("Ready (session #%d) | tools=%s, waiting for requests...", session, tool_names)

            while True:
                try:
                    msg = response_queue.get(timeout=_HEARTBEAT_INTERVAL)
                    if msg is None:
                        break
                    yield msg
                except queue.Empty:
                    heartbeat_count += 1
                    hb = ContextUnit(
                        payload={"action": "heartbeat"},
                        provenance=[f"{project_id}:stream_executor:heartbeat"],
                    )
                    yield hb.to_protobuf(context_unit_pb2)
                    logger.debug("Heartbeat #%d (session #%d)", heartbeat_count, session)

        responses = stub.ToolExecutorStream(
            request_generator(),
            metadata=metadata,
            wait_for_ready=True,
        )

        for msg in responses:
            from google.protobuf.json_format import MessageToDict

            payload = MessageToDict(msg.payload)
            action = payload.get("action", "")

            if action == "execute":
                # Tools execute asynchronously mapping to BiDi module
                _handle_execute(
                    payload=payload,
                    project_id=project_id,
                    response_queue=response_queue,
                    session=session,
                )
            elif action == "keepalive":
                logger.debug("Router keepalive (session #%d)", session)
            elif action == "_registered":
                logger.info("Stream authenticated by Router (session #%d)", session)
            elif action == "error":
                logger.warning(
                    "Router stream returned error (session #%d): %s", session, payload.get("error", "unknown")
                )
            else:
                logger.warning("Unknown action '%s' (session #%d)", action, session)

    except grpc.RpcError:
        raise
    finally:
        channel.close()


def _handle_execute(
    payload: dict,
    project_id: str,
    response_queue: queue.Queue,
    session: int,
):
    """Handle an execute request from Router — execute the mapped BiDi tool locally."""
    from asgiref.sync import async_to_sync
    from contextcore import ContextUnit, context_unit_pb2

    from .tools import registry

    request_id = payload.get("request_id", "")
    tool_name = payload.get("tool", "")
    args = payload.get("args", {})

    logger.info("Execute (session #%d) | tool=%s req=%s...", session, tool_name, request_id[:8])
    start = time.time()

    try:
        if tool_name not in registry.tools:
            raise ValueError(f"Tool '{tool_name}' not registered in ContextCommerce BiDi tools.")

        tool_func = registry.tools[tool_name]

        # BiDi tools in ContextCommerce are primarily async functions.
        result = async_to_sync(tool_func)(**args)

        # Ensure result is a dictionary to attach BiDi metadata
        if not isinstance(result, dict):
            if result is None:
                result = {"status": "success"}
            else:
                result = {"result": result}

        elapsed_ms = int((time.time() - start) * 1000)
        result["action"] = "result"
        result["request_id"] = request_id

        logger.info(
            "Result (session #%d) | req=%s... time=%dms keys=%s",
            session,
            request_id[:8],
            elapsed_ms,
            list(result.keys()),
        )
    except Exception as e:
        elapsed_ms = int((time.time() - start) * 1000)
        logger.error(
            "Failed (session #%d) | req=%s... error=%s time=%dms",
            session,
            request_id[:8],
            str(e),
            elapsed_ms,
        )
        result = {
            "action": "error",
            "request_id": request_id,
            "error": str(e),
        }

    resp_unit = ContextUnit(
        payload=result,
        provenance=[f"{project_id}:stream_executor:result"],
    )
    response_queue.put(resp_unit.to_protobuf(context_unit_pb2))
