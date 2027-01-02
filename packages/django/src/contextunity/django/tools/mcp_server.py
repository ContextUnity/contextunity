"""Zero-dependency MCP JSON-RPC 2.0 (2025-03-26) server over ``ToolRegistry``."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import sys
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import suppress
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import TextIOBase
from typing import Protocol, TextIO, TypeGuard, override, runtime_checkable
from uuid import uuid4

from asgiref.sync import async_to_sync, sync_to_async
from asgiref.typing import (
    ASGI3Application,
    ASGIReceiveCallable,
    ASGISendCallable,
    HTTPResponseBodyEvent,
    HTTPResponseStartEvent,
    Scope,
)
from contextunity.core.operator_credentials import is_loopback_host
from contextunity.core.parsing import json_loads
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.types import is_json_value, is_object_dict
from pydantic import ValidationError

from .auth import check_mcp_post
from .dispatcher import ToolCallRejection, ToolDispatcher, ToolOutcome, invoke_and_snapshot, snapshot_json_object
from .registry import ToolRegistry

logger = logging.getLogger("contextunity.django.tools.mcp_server")

MCP_PROTOCOL_VERSION = "2025-03-26"
DEFAULT_MAX_BODY_BYTES = 1024 * 1024
_JSONRPC_PARSE_ERROR = -32700
_JSONRPC_INVALID_REQUEST = -32600
_JSONRPC_METHOD_NOT_FOUND = -32601
_JSONRPC_INVALID_PARAMS = -32602
_JSONRPC_INTERNAL_ERROR = -32603

type JsonRpcId = str | int | float | None
type _Refusal = tuple[int, dict[str, object]]  # HTTP status and JSON-RPC error
type _CallbackResult = dict[str, object] | Awaitable[dict[str, object]]


def _is_jsonrpc_id(value: object) -> TypeGuard[JsonRpcId]:
    if isinstance(value, bool) or not (value is None or isinstance(value, (str, int, float))):
        return False
    try:
        return bool(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))
    except ValueError:  # NaN, infinity, a lone surrogate, or more digits than Python prints
        return False


def _jsonrpc_result(msg_id: JsonRpcId, result: dict[str, object]) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _jsonrpc_error(msg_id: JsonRpcId, code: int, message: str) -> dict[str, object]:
    encodable = message.encode("utf-8", "replace").decode("utf-8")
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": encodable}}


def _invalid_request(message: str) -> dict[str, object]:
    return _jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, message)


def _oversized_error(max_body_bytes: int) -> dict[str, object]:
    return _invalid_request(f"Request body exceeds {max_body_bytes} bytes.")


_INCOMPLETE: _Refusal = 400, _invalid_request("Incomplete request body.")


def _parse_content_length(values: Sequence[str], max_body_bytes: int) -> int | _Refusal | None:
    """Return the declared length, or a refusal when it is malformed, conflicting, or too large."""
    if not values:
        return None
    lengths = [raw.strip(" \t") for raw in values]
    significant = {value.lstrip("0") or "0" for value in lengths}
    if len(significant) > 1 or not all(value.isascii() and value.isdigit() for value in lengths):
        return 400, _invalid_request("Invalid Content-Length.")
    digits, limit_digits = significant.pop(), str(max_body_bytes)
    # Digits are compared as text because ``int`` is slow for, and refuses, very long strings
    if len(digits) > len(limit_digits) or (len(digits) == len(limit_digits) and digits > limit_digits):
        return 413, _oversized_error(max_body_bytes)
    return int(digits)


def _decode_jsonrpc_body(raw_body: bytes | str) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    try:
        parsed = json_loads(raw_body)
    except ValidationError:
        return None, _jsonrpc_error(None, _JSONRPC_PARSE_ERROR, "Parse error: body is not valid JSON.")
    if not is_json_value(parsed):
        return None, _jsonrpc_error(None, _JSONRPC_PARSE_ERROR, "Parse error: numbers must be finite.")
    if not is_object_dict(parsed):
        return None, _invalid_request("JSON-RPC message must be an object.")
    return parsed, None


def _parse_call_params(
    msg_id: JsonRpcId, params: object, label: str
) -> tuple[str, dict[str, object]] | dict[str, object]:
    if not is_object_dict(params):
        return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, f"{label} params must be an object.")
    name = params.get("name")
    if not isinstance(name, str) or not name:
        return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, f"{label} params.name must be a non-empty string.")
    raw_args = params.get("arguments", {})
    if raw_args is None:
        return name, {}
    if is_object_dict(raw_args):
        return name, raw_args
    return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, f"{label} params.arguments must be an object.")


def _format_tool_result(msg_id: JsonRpcId, outcome: ToolOutcome) -> dict[str, object]:
    return _jsonrpc_result(
        msg_id,
        {
            "content": [{"type": "text", "text": outcome.json_text}],
            "structuredContent": outcome.to_dict(),
            "isError": not outcome.ok,
        },
    )


async def _send_asgi_json(send: ASGISendCallable, status: int, payload: Mapping[str, object] | None) -> None:
    body = b"" if payload is None else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [(b"content-length", str(len(body)).encode("ascii"))]
    if payload is not None:
        headers.insert(0, (b"content-type", b"application/json"))
    start_event: HTTPResponseStartEvent = {
        "type": "http.response.start",
        "status": status,
        "headers": headers,
        "trailers": False,
    }
    body_event: HTTPResponseBodyEvent = {"type": "http.response.body", "body": body, "more_body": False}
    await send(start_event)
    await send(body_event)


async def _read_asgi_body(
    receive: ASGIReceiveCallable, max_body_bytes: int, expected_length: int | None
) -> bytes | _Refusal | None:
    """Return the whole body, a refusal for a wrong size, or ``None`` when the client left; check before copying."""
    chunks = bytearray()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return None
        chunk, more = message.get("body", b""), message.get("more_body", False)
        size = len(chunks) + len(chunk)
        if size > max_body_bytes:
            return 413, _oversized_error(max_body_bytes)
        if expected_length is not None and (size > expected_length or (not more and size < expected_length)):
            return _INCOMPLETE
        if not more:
            return b"".join((chunks, chunk)) if chunks else chunk
        chunks += chunk


@runtime_checkable
class _BinaryLineReader(Protocol):
    def readline(self, size: int = ..., /) -> bytes: ...


def _read_bounded_lines[T: (bytes, str)](
    readline: Callable[[int], T], join: Callable[[list[T]], T], nl: T, crlf: T, limit: int
) -> Iterator[T | None]:
    """Yield each line without its terminator, or ``None`` for a discarded line longer than ``limit``.

    Only LF and CRLF end a line. A text stream that keeps its newlines also ends a read after a lone CR.
    """
    size = limit + 2  # room for the longest terminator
    while chunk := readline(size):
        pieces, room = [chunk], size - len(chunk)
        while room > 0 and chunk and not chunk.endswith(nl):
            pieces.append(chunk := readline(room))
            room -= len(chunk)
        raw = join(pieces)
        line = raw[:-2] if raw.endswith(crlf) else raw.removesuffix(nl)
        yield line if len(line) <= limit else None
        while chunk and not chunk.endswith(nl):
            chunk = readline(size)


def _read_stdio_frames(stdin: TextIO, max_body_bytes: int) -> Iterator[bytes | str | None]:
    """Yield the lines of ``stdin``, with ``None`` for a line over ``max_body_bytes``; see ``serve_stdio``."""
    buffer: object = getattr(stdin, "buffer", None)
    if not isinstance(buffer, TextIOBase) and isinstance(buffer, _BinaryLineReader):
        yield from _read_bounded_lines(buffer.readline, b"".join, b"\n", b"\r\n", max_body_bytes)
        return
    for line in _read_bounded_lines(stdin.readline, "".join, "\n", "\r\n", max_body_bytes):
        try:
            encoded = None if line is None else line.encode("utf-8")
        except UnicodeEncodeError:
            yield line  # not valid UTF-8, so it becomes a parse error
        else:
            yield encoded if encoded is not None and len(encoded) <= max_body_bytes else None


def _snapshot_callback(raw: object) -> dict[str, object]:
    if not is_object_dict(raw):
        raise ValueError("MCP callback must return a JSON object")
    return snapshot_json_object(raw)[0]


async def _run_callback[*Args](callback: Callable[[*Args], _CallbackResult], *args: *Args) -> dict[str, object]:
    """Run a host callback, a sync one off the event loop; return a detached copy of its strict JSON object."""
    is_async = inspect.iscoroutinefunction(callback)
    return await invoke_and_snapshot(partial(callback, *args), is_async=is_async, snapshot=_snapshot_callback)


class McpJsonRpcServer:
    """Zero-dependency MCP JSON-RPC 2.0 (2025-03-26) server over a ``ToolRegistry``.

    The resource and prompt callbacks may be sync or async; sync ones run off the event loop. A ``KeyError`` from
    ``read_resource`` or ``get_prompt`` means an unknown item (``-32602``). All other callback and tool exceptions
    are logged and answered with a redacted ``-32603``. A request over ``max_body_bytes`` gets HTTP 413, or
    ``-32600`` on stdio, and is never parsed. Neither is an HTTP body that ends before its declared length.
    """

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        tenant: str,
        user_id: str,
        server_name: str = "contextunity-django",
        server_version: str = "0.1.0",
        list_resources: Callable[[], _CallbackResult] | None = None,
        read_resource: Callable[[str], _CallbackResult] | None = None,
        list_prompts: Callable[[], _CallbackResult] | None = None,
        get_prompt: Callable[[str, Mapping[str, object]], _CallbackResult] | None = None,
        auth_verifier: Callable[[str | None, str | None], bool] | None = None,
        max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
    ) -> None:
        if isinstance(max_body_bytes, bool) or max_body_bytes < 1:
            raise ValueError("max_body_bytes must be at least 1.")
        self._max_body_bytes = max_body_bytes
        self._registry = registry
        self._dispatcher = ToolDispatcher(registry)
        self.tenant = tenant
        self.user_id = user_id
        self.server_name = server_name
        self.server_version = server_version
        self._list_resources = list_resources
        self._read_resource = read_resource
        self._list_prompts = list_prompts
        self._get_prompt = get_prompt
        self._auth_verifier = auth_verifier

    def _capabilities(self) -> dict[str, object]:
        caps: dict[str, object] = {"tools": {"listChanged": False}}
        if self._list_resources is not None or self._read_resource is not None:
            caps["resources"] = {"listChanged": False}
        if self._list_prompts is not None or self._get_prompt is not None:
            caps["prompts"] = {"listChanged": False}
        return caps

    def _health_payload(self) -> dict[str, object]:
        return {"ok": True, "server": self.server_name, "tools": len(self._registry)}

    def _tool_descriptors(self) -> list[dict[str, object]]:
        return [
            {"name": spec.name, "description": spec.description, "inputSchema": spec.input_schema}
            for spec in self._registry.list_specs()
        ]

    def _build_context(self, tool_name: str) -> FederatedToolCallContext:
        return FederatedToolCallContext(
            project_id=self.tenant,
            tool_name=tool_name,
            request_id=f"mcp:{uuid4()}",
            caller_tenant=self.tenant,
            user_id=self.user_id,
        )

    def _validate_envelope(self, raw: Mapping[str, object]) -> tuple[JsonRpcId, str] | dict[str, object] | None:
        msg_id = raw.get("id")
        if not _is_jsonrpc_id(msg_id):
            return _invalid_request("Request id must be a string, finite number, or null.")
        if raw.get("jsonrpc") != "2.0":
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_REQUEST, "Invalid jsonrpc version.")
        method = raw.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_REQUEST, "Missing or invalid method.")
        if "id" not in raw:
            return None
        return msg_id, method

    async def _handle_tool_call(self, msg_id: JsonRpcId, params: object) -> dict[str, object]:
        parsed = _parse_call_params(msg_id, params, "tools/call")
        if not isinstance(parsed, tuple):
            return parsed
        name, arguments = parsed
        prepared = self._dispatcher.prepare_async(name, context=self._build_context(name), arguments=arguments)
        if isinstance(prepared, ToolCallRejection):
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(prepared.error))
        return _format_tool_result(msg_id, await prepared())

    async def _handle_resource_read(self, msg_id: JsonRpcId, params: object) -> dict[str, object]:
        if self._read_resource is None:
            return _jsonrpc_error(msg_id, _JSONRPC_METHOD_NOT_FOUND, "Method not found: resources/read")
        if not is_object_dict(params):
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, "resources/read params must be an object.")
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri:
            return _jsonrpc_error(
                msg_id, _JSONRPC_INVALID_PARAMS, "resources/read params.uri must be a non-empty string."
            )
        try:
            return _jsonrpc_result(msg_id, await _run_callback(self._read_resource, uri))
        except KeyError as error:
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(error))

    async def _handle_prompt_get(self, msg_id: JsonRpcId, params: object) -> dict[str, object]:
        if self._get_prompt is None:
            return _jsonrpc_error(msg_id, _JSONRPC_METHOD_NOT_FOUND, "Method not found: prompts/get")
        parsed = _parse_call_params(msg_id, params, "prompts/get")
        if not isinstance(parsed, tuple):
            return parsed
        try:
            return _jsonrpc_result(msg_id, await _run_callback(self._get_prompt, parsed[0], parsed[1]))
        except KeyError as error:
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(error))

    async def _handle_method(self, msg_id: JsonRpcId, method: str, params: object) -> dict[str, object]:
        if method == "tools/call":
            return await self._handle_tool_call(msg_id, params)
        if method == "initialize":
            return _jsonrpc_result(
                msg_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": self._capabilities(),
                    "serverInfo": {"name": self.server_name, "version": self.server_version},
                },
            )
        if method == "ping":
            return _jsonrpc_result(msg_id, {})
        if method == "tools/list":
            return _jsonrpc_result(msg_id, {"tools": self._tool_descriptors()})
        if method == "resources/list" and self._list_resources is not None:
            return _jsonrpc_result(msg_id, await _run_callback(self._list_resources))
        if method == "resources/read":
            return await self._handle_resource_read(msg_id, params)
        if method == "prompts/list" and self._list_prompts is not None:
            return _jsonrpc_result(msg_id, await _run_callback(self._list_prompts))
        if method == "prompts/get":
            return await self._handle_prompt_get(msg_id, params)
        return _jsonrpc_error(msg_id, _JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method}")

    def handle_message(self, raw: Mapping[str, object]) -> dict[str, object] | None:
        """Process one decoded JSON-RPC 2.0 message synchronously; return ``None`` for notifications."""
        return async_to_sync(self.handle_message_async)(raw)

    async def handle_message_async(self, raw: Mapping[str, object]) -> dict[str, object] | None:
        """Process one decoded JSON-RPC 2.0 message asynchronously; return ``None`` for notifications."""
        validated = self._validate_envelope(raw)
        if not isinstance(validated, tuple):
            return validated
        msg_id, method = validated
        try:
            return await self._handle_method(msg_id, method, raw.get("params"))
        except (Exception, asyncio.CancelledError) as error:
            task = asyncio.current_task()
            if isinstance(error, asyncio.CancelledError) and (task is None or task.cancelling()):
                raise  # The caller cancelled this request; otherwise only work inside the callback was cancelled
            logger.exception("MCP request %s failed", method)
            action = "tool call" if method == "tools/call" else method
            return _jsonrpc_error(msg_id, _JSONRPC_INTERNAL_ERROR, f"Internal error: {action} failed.")

    def serve_stdio(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        """Serve newline-delimited JSON-RPC 2.0 messages over stdio until the input ends.

        A stream with a binary ``buffer``, such as ``sys.stdin``, is limited by its raw bytes before decoding. A
        text-only stream is not a raw-byte transport: a line over ``max_body_bytes`` characters or UTF-8 bytes gets
        ``-32600``, and a shorter line with lone surrogates gets ``-32700`` without a count of its bytes.
        """
        limit = self._max_body_bytes
        for frame in _read_stdio_frames(stdin, limit):
            if frame is not None and not frame.strip():
                continue
            parsed, err = (None, _oversized_error(limit)) if frame is None else _decode_jsonrpc_body(frame)
            response = err if err is not None else self.handle_message(parsed) if parsed is not None else None
            if response is not None:
                _ = stdout.write(json.dumps(response, ensure_ascii=False, allow_nan=False) + "\n")
                stdout.flush()

    def make_http_server(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        *,
        require_auth: bool = True,
        mount_path: str = "/mcp",
    ) -> ThreadingHTTPServer:
        """Build a threaded Streamable HTTP server exposing ``GET /health`` and ``POST <mount_path>``.

        Raises ``ValueError`` when ``require_auth=False`` is combined with a non-loopback ``host``.
        """
        if not require_auth and not is_loopback_host(host):
            raise ValueError(f"require_auth=False needs a loopback host, got {host!r}.")
        mcp_server = self

        class _Handler(BaseHTTPRequestHandler):
            @override
            def log_message(self, format: str, *args: object) -> None:
                return

            def _send_json(self, status: int, payload: Mapping[str, object]) -> None:
                body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                _ = self.wfile.write(body)

            def do_GET(self) -> None:
                route = self.path.split("?", 1)[0]
                if route == "/health":
                    self._send_json(200, mcp_server._health_payload())
                    return
                if route == mount_path:
                    self._send_json(405, {"ok": False, "error": "Method not allowed"})
                    return
                self._send_json(404, {"ok": False, "error": "Not found"})

            def do_POST(self) -> None:
                if self.path.split("?", 1)[0] != mount_path:
                    self._send_json(404, {"ok": False, "error": "Not found"})
                    return
                headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in self.headers.items()]
                rejection = check_mcp_post(
                    headers,
                    client_host=self.client_address[0],
                    scheme="http",
                    server=(host, httpd.server_port),
                    require_auth=require_auth,
                    auth_verifier=mcp_server._auth_verifier,
                )
                if rejection is not None:
                    self._send_json(rejection.status, rejection.payload)
                    return
                if self.headers.get_all("Transfer-Encoding"):
                    self._send_json(400, _invalid_request("Transfer-Encoding is not supported."))
                    return
                lengths = self.headers.get_all("Content-Length", [])
                expected = _parse_content_length(lengths, mcp_server._max_body_bytes) or 0
                if isinstance(expected, tuple):
                    self._send_json(*expected)
                    return
                raw_body = self.rfile.read(expected)
                if len(raw_body) != expected:
                    self.close_connection = True
                    with suppress(OSError):  # the client may be gone
                        self._send_json(*_INCOMPLETE)
                    return
                parsed, err = _decode_jsonrpc_body(raw_body)
                if err is not None or parsed is None:
                    self._send_json(400, err or _invalid_request("Invalid request."))
                    return
                response = mcp_server.handle_message(parsed)
                if response is None:
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send_json(200, response)

        httpd = ThreadingHTTPServer((host, port), _Handler)
        return httpd

    def as_asgi_app(self, *, require_auth: bool = True, mount_path: str = "/mcp") -> ASGI3Application:
        """Return a pure ASGI 3 application exposing ``GET /health`` and ``POST <mount_path>``."""
        mcp_server = self

        async def _app(scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> None:
            if scope["type"] != "http":
                return
            route, method = scope["path"].split("?", 1)[0], scope["method"]
            if route == "/health" and method == "GET":
                await _send_asgi_json(send, 200, mcp_server._health_payload())
                return
            if route != mount_path:
                await _send_asgi_json(send, 404, {"ok": False, "error": "Not found"})
                return
            if method != "POST":
                await _send_asgi_json(send, 405, {"ok": False, "error": "Method not allowed"})
                return
            client = scope.get("client")
            rejection = await sync_to_async(check_mcp_post, thread_sensitive=True)(
                scope["headers"],
                client_host=client[0] if client else None,
                scheme=scope.get("scheme") or "http",
                server=scope.get("server"),
                require_auth=require_auth,
                auth_verifier=mcp_server._auth_verifier,
            )
            if rejection is not None:
                await _send_asgi_json(send, rejection.status, rejection.payload)
                return
            limit = mcp_server._max_body_bytes
            lengths = [v.decode("latin-1") for k, v in scope["headers"] if k.lower() == b"content-length"]
            expected = _parse_content_length(lengths, limit)
            body = expected if isinstance(expected, tuple) else await _read_asgi_body(receive, limit, expected)
            if body is None:
                return
            if isinstance(body, tuple):
                await _send_asgi_json(send, *body)
                return
            parsed, err = _decode_jsonrpc_body(body)
            if err is not None or parsed is None:
                await _send_asgi_json(send, 400, err or _invalid_request("Invalid request."))
                return
            response = await mcp_server.handle_message_async(parsed)
            await _send_asgi_json(send, 202 if response is None else 200, response)

        return _app


__all__ = ["DEFAULT_MAX_BODY_BYTES", "MCP_PROTOCOL_VERSION", "McpJsonRpcServer"]
