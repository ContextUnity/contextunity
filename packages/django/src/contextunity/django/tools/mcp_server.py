"""Zero-dependency MCP JSON-RPC 2.0 (2025-03-26) server over ``ToolRegistry``."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TextIO, override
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
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.types import is_object_dict
from pydantic import ValidationError

from .auth import (
    extract_cookie_value,
    is_mcp_request_authorized,
    is_mcp_request_authorized_sync,
    session_cookie_name,
)
from .dispatcher import ToolDispatcher
from .registry import ToolRegistry

MCP_PROTOCOL_VERSION = "2025-03-26"
_JSONRPC_PARSE_ERROR = -32700
_JSONRPC_INVALID_REQUEST = -32600
_JSONRPC_METHOD_NOT_FOUND = -32601
_JSONRPC_INVALID_PARAMS = -32602
_UNAUTHORIZED = {
    "error": "Unauthorized MCP access.",
    "detail": "Provide a valid Django session cookie or Authorization header.",
}


def _jsonrpc_result(msg_id: object, result: object) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _jsonrpc_error(msg_id: object, code: int, message: str) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _decode_jsonrpc_body(raw_body: bytes) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    try:
        parsed: object = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        return None, _jsonrpc_error(None, _JSONRPC_PARSE_ERROR, f"Parse error: {error}")
    if not is_object_dict(parsed):
        return None, _jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, "JSON-RPC message must be an object.")
    return parsed, None


def _parse_call_params(msg_id: object, params: object, label: str) -> tuple[str, dict[str, object]] | dict[str, object]:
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


def _format_tool_result(msg_id: object, envelope: dict[str, object]) -> dict[str, object]:
    return _jsonrpc_result(
        msg_id,
        {
            "content": [{"type": "text", "text": json.dumps(envelope, ensure_ascii=False)}],
            "structuredContent": envelope,
            "isError": not bool(envelope.get("ok")),
        },
    )


def _asgi_header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", ()):
        if key.lower() == name:
            return value.decode("latin-1")
    return None


async def _send_asgi_json(send: ASGISendCallable, status: int, payload: Mapping[str, object] | None) -> None:
    body = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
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


async def _read_asgi_body(receive: ASGIReceiveCallable) -> bytes:
    chunks: list[bytes] = []
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            break
        body = message.get("body", b"")
        if body:
            chunks.append(body)
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


class McpJsonRpcServer:
    """Zero-dependency MCP JSON-RPC 2.0 (2025-03-26) server over a ``ToolRegistry``."""

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        tenant: str,
        user_id: str,
        server_name: str = "contextunity-django",
        server_version: str = "0.1.0",
        list_resources: Callable[[], dict[str, object]] | None = None,
        read_resource: Callable[[str], dict[str, object]] | None = None,
        list_prompts: Callable[[], dict[str, object]] | None = None,
        get_prompt: Callable[[str, Mapping[str, object]], dict[str, object]] | None = None,
        auth_verifier: Callable[[str | None, str | None], bool] | None = None,
    ) -> None:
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

    def _validate_envelope(self, raw: Mapping[str, object]) -> tuple[object, str] | dict[str, object] | None:
        has_id = "id" in raw
        msg_id: object = raw.get("id")
        if raw.get("jsonrpc") != "2.0":
            return _jsonrpc_error(msg_id if has_id else None, _JSONRPC_INVALID_REQUEST, "Invalid jsonrpc version.")
        method = raw.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(msg_id if has_id else None, _JSONRPC_INVALID_REQUEST, "Missing or invalid method.")
        if not has_id:
            return None
        return msg_id, method

    def _handle_resource_read(self, msg_id: object, params: object) -> dict[str, object]:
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
            return _jsonrpc_result(msg_id, self._read_resource(uri))
        except KeyError as error:
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(error))

    def _handle_prompt_get(self, msg_id: object, params: object) -> dict[str, object]:
        if self._get_prompt is None:
            return _jsonrpc_error(msg_id, _JSONRPC_METHOD_NOT_FOUND, "Method not found: prompts/get")
        parsed = _parse_call_params(msg_id, params, "prompts/get")
        if not isinstance(parsed, tuple):
            return parsed
        try:
            return _jsonrpc_result(msg_id, self._get_prompt(parsed[0], parsed[1]))
        except KeyError as error:
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(error))

    def _handle_non_tool_method(self, msg_id: object, method: str, params: object) -> dict[str, object]:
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
            return _jsonrpc_result(msg_id, self._list_resources())
        if method == "resources/read":
            return self._handle_resource_read(msg_id, params)
        if method == "prompts/list" and self._list_prompts is not None:
            return _jsonrpc_result(msg_id, self._list_prompts())
        if method == "prompts/get":
            return self._handle_prompt_get(msg_id, params)
        return _jsonrpc_error(msg_id, _JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method}")

    def _route_message(
        self, raw: Mapping[str, object]
    ) -> tuple[object, str, dict[str, object]] | dict[str, object] | None:
        validated = self._validate_envelope(raw)
        if not isinstance(validated, tuple):
            return validated
        msg_id, method = validated
        if method != "tools/call":
            return self._handle_non_tool_method(msg_id, method, raw.get("params"))
        parsed = _parse_call_params(msg_id, raw.get("params"), "tools/call")
        if not isinstance(parsed, tuple):
            return parsed
        return msg_id, parsed[0], parsed[1]

    def handle_message(self, raw: Mapping[str, object]) -> dict[str, object] | None:
        """Process one decoded JSON-RPC 2.0 message synchronously; return ``None`` for notifications."""
        return async_to_sync(self.handle_message_async)(raw)

    async def handle_message_async(self, raw: Mapping[str, object]) -> dict[str, object] | None:
        """Process one decoded JSON-RPC 2.0 message asynchronously; return ``None`` for notifications."""
        routed = self._route_message(raw)
        if not isinstance(routed, tuple):
            return routed
        msg_id, name, arguments = routed
        try:
            envelope = await self._dispatcher.invoke_async(name, context=self._build_context(name), arguments=arguments)
        except (KeyError, ValidationError) as error:
            return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(error))
        return _format_tool_result(msg_id, envelope)

    def _is_authorized_sync(self, session_key: str | None, auth_header: str | None) -> bool:
        if self._auth_verifier is not None:
            return self._auth_verifier(session_key, auth_header)
        return is_mcp_request_authorized_sync(session_key, auth_header)

    async def _is_authorized_async(self, session_key: str | None, auth_header: str | None) -> bool:
        if self._auth_verifier is not None:
            return await sync_to_async(self._auth_verifier, thread_sensitive=True)(session_key, auth_header)
        return await is_mcp_request_authorized(session_key, auth_header)

    def serve_stdio(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        """Serve newline-delimited JSON-RPC 2.0 messages over stdio."""
        for line in stdin:
            stripped = line.strip()
            if not stripped:
                continue
            parsed, err = _decode_jsonrpc_body(stripped.encode("utf-8"))
            response = err if err is not None else self.handle_message(parsed) if parsed is not None else None
            if response is not None:
                _ = stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                stdout.flush()

    def make_http_server(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        *,
        require_auth: bool = True,
        mount_path: str = "/mcp",
    ) -> ThreadingHTTPServer:
        """Build a threaded Streamable HTTP server exposing ``GET /health`` and ``POST <mount_path>``."""
        mcp_server = self

        class _Handler(BaseHTTPRequestHandler):
            @override
            def log_message(self, format: str, *args: object) -> None:
                return

            def _send_json(self, status: int, payload: Mapping[str, object]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                _ = self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path.split("?", 1)[0] == "/health":
                    self._send_json(200, mcp_server._health_payload())
                    return
                self._send_json(404, {"ok": False, "error": "Not found"})

            def do_POST(self) -> None:
                if self.path.split("?", 1)[0] != mount_path:
                    self._send_json(404, {"ok": False, "error": "Not found"})
                    return
                if require_auth:
                    session_key = extract_cookie_value(self.headers.get("Cookie"), session_cookie_name())
                    if not mcp_server._is_authorized_sync(session_key, self.headers.get("Authorization")):
                        self._send_json(401, _UNAUTHORIZED)
                        return
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send_json(400, _jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, "Invalid Content-Length."))
                    return
                parsed, err = _decode_jsonrpc_body(self.rfile.read(max(content_length, 0)))
                if err is not None or parsed is None:
                    self._send_json(400, err or _jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, "Invalid request."))
                    return
                response = mcp_server.handle_message(parsed)
                if response is None:
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._send_json(200, response)

        return ThreadingHTTPServer((host, port), _Handler)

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
            if require_auth:
                session_key = extract_cookie_value(_asgi_header(scope, b"cookie"), session_cookie_name())
                if not await mcp_server._is_authorized_async(session_key, _asgi_header(scope, b"authorization")):
                    await _send_asgi_json(send, 401, _UNAUTHORIZED)
                    return
            parsed, err = _decode_jsonrpc_body(await _read_asgi_body(receive))
            if err is not None or parsed is None:
                await _send_asgi_json(
                    send, 400, err or _jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, "Invalid request.")
                )
                return
            response = await mcp_server.handle_message_async(parsed)
            await _send_asgi_json(send, 202 if response is None else 200, response)

        return _app


__all__ = ["MCP_PROTOCOL_VERSION", "McpJsonRpcServer"]
