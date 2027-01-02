"""Seam tests for contextunity.django.tools McpJsonRpcServer and auth verifiers."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import TypeGuard
from unittest.mock import Mock, patch

import pytest
from asgiref.typing import ASGI3Application, ASGIReceiveEvent, ASGISendEvent, HTTPScope
from contextunity.core.narrowing import object_attr
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.types import is_object_dict
from contextunity.django.tools import auth as auth_module
from contextunity.django.tools.auth import (
    is_mcp_request_authorized,
    is_mcp_request_authorized_sync,
    is_valid_bearer_token,
)
from contextunity.django.tools.mcp_server import MCP_PROTOCOL_VERSION, McpJsonRpcServer
from contextunity.django.tools.registry import ToolRegistry, bind_input
from django.conf import settings as django_settings
from django.db import OperationalError
from django.http import HttpRequest
from django.test import override_settings
from pydantic import BaseModel, ConfigDict, Field

if not django_settings.configured:
    django_settings.configure(SECRET_KEY="django-secret-never-use-for-mcp")


class _EchoInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1)


class _SampleToolkit(FederatedToolkit):
    @tool("echo_ok")
    @bind_input(_EchoInput)
    def echo_ok(self, *, text: str, ctx: FederatedToolCallContext | None = None) -> dict[str, object]:
        """Echo text back with caller metadata."""
        active = self.ctx if isinstance(self.ctx, FederatedToolCallContext) else ctx
        return {
            "ok": True,
            "text": text,
            "tenant": active.caller_tenant if active is not None else "",
            "user_id": active.user_id if active is not None else "",
        }

    @tool("always_fail")
    def always_fail(self, *, ctx: FederatedToolCallContext | None = None) -> dict[str, object]:
        """Return a structured error envelope."""
        active = self.ctx if isinstance(self.ctx, FederatedToolCallContext) else ctx
        return {"ok": False, "error": "boom", "tenant": active.caller_tenant if active is not None else ""}


def _make_server(
    *,
    with_hooks: bool = False,
    auth_verifier: Callable[[str | None, str | None], bool] | None = None,
) -> McpJsonRpcServer:
    registry = ToolRegistry([_SampleToolkit])
    if with_hooks:
        return McpJsonRpcServer(
            registry,
            tenant="tenant-x",
            user_id="user-1",
            list_resources=lambda: {"resources": [{"uri": "doc://a", "name": "A"}]},
            read_resource=lambda uri: (
                {"contents": [{"uri": uri, "text": "hello"}]} if uri == "doc://a" else _raise_key(uri)
            ),
            list_prompts=lambda: {"prompts": [{"name": "greet"}]},
            get_prompt=lambda name, args: (
                {"messages": [{"role": "user", "content": f"{name}:{args.get('who', '')}"}]}
                if name == "greet"
                else _raise_key(name)
            ),
        )
    return McpJsonRpcServer(registry, tenant="tenant-x", user_id="user-1", auth_verifier=auth_verifier)


def _raise_key(key: str) -> dict[str, object]:
    raise KeyError(f"Unknown: {key}")


@contextmanager
def _running_http(server: McpJsonRpcServer, *, require_auth: bool = True) -> Generator[str]:
    httpd = server.make_http_server("127.0.0.1", 0, require_auth=require_auth)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def _http_post(url: str, body: bytes, headers: Mapping[str, str] | None = None) -> tuple[int, str]:
    sent = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=body, method="POST", headers=sent)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8")


async def _asgi_call(
    app: ASGI3Application,
    *,
    method: str,
    path: str,
    body: bytes = b"",
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int, bytes]:
    scope: HTTPScope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"127.0.0.1"), (b"content-type", b"application/json"), *(headers or [])],
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 80),
        "state": {},
        "extensions": {},
    }
    sent = False
    status_code = 0
    chunks: list[bytes] = []

    async def receive() -> ASGIReceiveEvent:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(event: ASGISendEvent) -> None:
        nonlocal status_code
        if event["type"] == "http.response.start":
            status_code = event["status"]
        elif event["type"] == "http.response.body":
            chunks.append(event.get("body", b""))

    await app(scope, receive, send)
    return status_code, b"".join(chunks)


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _extract_error_code(payload: Mapping[str, object]) -> object:
    err = payload.get("error")
    return err.get("code") if is_object_dict(err) else None


def _extract_result(payload: Mapping[str, object]) -> dict[str, object]:
    res = payload.get("result")
    assert is_object_dict(res)
    return res


def test_stdio_lifecycle_and_tool_call_envelopes() -> None:
    server = _make_server()
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "echo_ok", "arguments": {"text": "hi"}},
            }
        ),
        json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "always_fail"}}),
        "{not-json",
        '{"jsonrpc": "2.0", "id": 1e999, "method": "ping"}',
        "\udcff",
        json.dumps({"jsonrpc": "2.0", "id": 6, "method": "ping"}),
    ]
    stdout = io.StringIO()
    stdin = io.TextIOWrapper(io.BytesIO("\n".join(lines).encode("utf-8", "surrogateescape")), encoding="utf-8")
    server.serve_stdio(stdin, stdout)
    responses = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert [response["id"] for response in responses] == [1, 2, 3, 4, 5, None, None, None, 6]

    init_res = _extract_result(responses[0])
    assert init_res["protocolVersion"] == MCP_PROTOCOL_VERSION
    assert init_res["capabilities"] == {"tools": {"listChanged": False}}
    assert _extract_result(responses[1]) == {}

    tools: object = _extract_result(responses[2])["tools"]
    assert _is_object_list(tools) and len(tools) == 2

    ok_res = _extract_result(responses[3])
    assert ok_res["isError"] is False
    assert ok_res["structuredContent"] == {"ok": True, "text": "hi", "tenant": "tenant-x", "user_id": "user-1"}
    content: object = ok_res["content"]
    assert _is_object_list(content)
    first_item = content[0]
    assert is_object_dict(first_item)
    assert json.loads(str(first_item["text"])) == ok_res["structuredContent"]

    err_res = _extract_result(responses[4])
    assert err_res["isError"] is True
    assert err_res["structuredContent"] == {"ok": False, "error": "boom", "tenant": "tenant-x"}

    assert [_extract_error_code(response) for response in responses[5:8]] == [-32700, -32700, -32700]
    assert responses[8] == {"jsonrpc": "2.0", "id": 6, "result": {}}


@pytest.mark.parametrize(
    ("raw", "expected_code"),
    [
        ({"jsonrpc": "1.0", "id": 1, "method": "ping"}, -32600),
        ({"jsonrpc": "2.0", "id": 1, "method": ""}, -32600),
        ({"jsonrpc": "2.0", "id": float("inf"), "method": "ping"}, -32600),
        ({"jsonrpc": "2.0", "id": 1, "method": "no/such"}, -32601),
        ({"jsonrpc": "2.0", "id": 1, "method": "resources/list"}, -32601),
        ({"jsonrpc": "2.0", "id": 1, "method": "prompts/list"}, -32601),
        ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": "bad"}, -32602),
        ({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "missing"}}, -32602),
        (
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "echo_ok", "arguments": "bad"}},
            -32602,
        ),
        (
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "echo_ok", "arguments": {"text": ""}},
            },
            -32602,
        ),
    ],
)
def test_handle_message_error_codes(raw: dict[str, object], expected_code: int) -> None:
    response = _make_server().handle_message(raw)
    assert response is not None
    assert _extract_error_code(response) == expected_code
    assert response["id"] == (1 if raw["id"] == 1 else None)


def test_optional_resources_and_prompts_hooks() -> None:
    server = _make_server(with_hooks=True)
    init = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init is not None
    caps = _extract_result(init)["capabilities"]
    assert is_object_dict(caps)
    assert "resources" in caps and "prompts" in caps

    res_list = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
    res_read = server.handle_message(
        {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "doc://a"}}
    )
    res_miss = server.handle_message(
        {"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": "doc://b"}}
    )
    prm_get = server.handle_message(
        {"jsonrpc": "2.0", "id": 5, "method": "prompts/get", "params": {"name": "greet", "arguments": {"who": "Ada"}}}
    )
    assert res_list is not None and _extract_result(res_list)["resources"] == [{"uri": "doc://a", "name": "A"}]
    assert res_read is not None and _extract_result(res_read)["contents"] == [{"uri": "doc://a", "text": "hello"}]
    assert res_miss is not None and _extract_error_code(res_miss) == -32602
    assert prm_get is not None and _extract_result(prm_get)["messages"] == [{"role": "user", "content": "greet:Ada"}]


class _StubUser:
    def __init__(self, *, is_authenticated: bool, is_active: bool, is_staff: bool, is_superuser: bool = False) -> None:
        self.is_authenticated = is_authenticated
        self.is_active = is_active
        self.is_staff = is_staff
        self.is_superuser = is_superuser


@pytest.mark.parametrize(
    ("auth_header", "session_key", "expected"),
    [
        (None, None, False),
        ("Bearer wrong-secret", None, False),
        ("Bearer wrong-secret", "staff-active", False),
        ("Bearer \xe9", None, False),
        ("Bearer django-secret-key", None, False),
        ("Token django-secret-key", None, False),
        ("Bearer valid-mcp-secret", None, True),
        ("Token valid-mcp-secret", None, True),
        (None, "staff-active", True),
        (None, "superuser-active", True),
        (None, "staff-inactive", False),
        (None, "regular-active", False),
        (None, "unknown-session", False),
        (None, "broken-session", False),
    ],
)
@pytest.mark.asyncio
async def test_auth_matrix_sync_and_async(
    monkeypatch: pytest.MonkeyPatch,
    auth_header: str | None,
    session_key: str | None,
    expected: bool,
) -> None:
    users: dict[str, _StubUser] = {
        "staff-active": _StubUser(is_authenticated=True, is_active=True, is_staff=True),
        "superuser-active": _StubUser(is_authenticated=True, is_active=True, is_staff=False, is_superuser=True),
        "staff-inactive": _StubUser(is_authenticated=True, is_active=False, is_staff=True),
        "regular-active": _StubUser(is_authenticated=True, is_active=True, is_staff=False),
    }

    import django.contrib.auth as django_auth
    from django.contrib.sessions.backends.db import SessionStore

    loads: list[str | None] = []

    def _fake_load(store: SessionStore) -> dict[str, str | None]:
        loads.append(store.session_key)
        if store.session_key == "broken-session":
            raise OperationalError("session store is unavailable")
        return {"_auth_user_id": store.session_key} if store.session_key in users else {}

    def _fake_get_user(request: HttpRequest) -> _StubUser:
        user_id: object = request.session.get("_auth_user_id")
        anonymous = _StubUser(is_authenticated=False, is_active=False, is_staff=False)
        return users.get(user_id, anonymous) if isinstance(user_id, str) else anonymous

    monkeypatch.setattr(django_auth, "get_user", _fake_get_user)
    monkeypatch.setattr(SessionStore, "load", _fake_load)

    with override_settings(SECRET_KEY="django-secret-key", CU_DJANGO_MCP_BEARER="valid-mcp-secret"):
        decide = Mock(wraps=object_attr(auth_module, "_carries_django_secret_key"))
        with patch.object(auth_module, "_carries_django_secret_key", decide):
            assert is_mcp_request_authorized_sync(session_key, auth_header) is expected
            assert await is_mcp_request_authorized(session_key, auth_header) is expected
        assert decide.call_count == (2 if auth_header else 0)  # once for each helper
    assert loads == ([session_key] * 2 if session_key and auth_header is None else [])


def test_bearer_rejects_secret_key_even_when_mcp_bearer_matches() -> None:
    with override_settings(SECRET_KEY="same-secret", CU_DJANGO_MCP_BEARER="same-secret"):
        assert is_valid_bearer_token("Bearer same-secret") is False


# Each case runs in a fork of a process that has not loaded Django settings yet
_FRESH_PROCESS = """
import asyncio, os, sys
from contextunity.django import is_mcp_request_authorized, is_mcp_request_authorized_sync, is_valid_bearer_token
helpers = (
    is_valid_bearer_token,
    lambda header: is_mcp_request_authorized_sync(None, header),
    lambda header: asyncio.run(is_mcp_request_authorized(None, header)),
)
for module in sys.argv[1:]:
    for helper in helpers:
        if os.fork() == 0:
            os.environ["DJANGO_SETTINGS_MODULE"] = module
            accepted = [token for token in ("env", "django", "setting") if helper(f"Bearer {token}")]
            print(module, *accepted, flush=True)
            os._exit(0)
        assert os.wait()[1] == 0
"""


def test_standalone_helpers_load_declared_settings_before_the_environment(tmp_path: Path) -> None:
    cases = {
        "setting_wins": ("SECRET_KEY = 'django'; CU_DJANGO_MCP_BEARER = 'setting'", " setting"),
        "no_bearer_setting": ("SECRET_KEY = 'django'", " env"),
        "key_in_environment": ("SECRET_KEY = 'env'", ""),
        "no_key": ("CU_DJANGO_MCP_BEARER = 'setting'", " setting"),
        "broken_import": ("import absent_module", ""),
        "broken_value": ("from django.core.exceptions import ImproperlyConfigured as E; raise E", ""),
        "broken_attribute": ("raise AttributeError", ""),
        "": ("", " env"),  # no Django settings are declared
    }
    for module, (source, _) in cases.items():
        _ = (tmp_path / f"{module}.py").write_text(source)
    paths = os.pathsep.join([str(tmp_path), *sys.path])
    env = {**os.environ, "PYTHONPATH": paths, "CU_DJANGO_MCP_BEARER": "env"}
    command = [sys.executable, "-c", _FRESH_PROCESS, *cases]
    printed = subprocess.run(command, env=env, capture_output=True, text=True, check=True).stdout
    assert printed.splitlines() == [f"{module}{accepted}" for module, (_, accepted) in cases.items() for _ in range(3)]


@pytest.mark.asyncio
async def test_http_and_asgi_transports_auth_and_status_codes() -> None:
    server = _make_server()
    ping_body = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}).encode("utf-8")
    notify_body = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8")

    with override_settings(SECRET_KEY="django-secret-key", CU_DJANGO_MCP_BEARER="valid-mcp-secret"):
        with _running_http(server, require_auth=True) as base_url:
            with urllib.request.urlopen(f"{base_url}/health", timeout=5) as health_resp:
                assert health_resp.status == 200
            with pytest.raises(urllib.error.HTTPError, match="405"):
                urllib.request.urlopen(f"{base_url}/mcp", timeout=5)
            status_401, _ = _http_post(f"{base_url}/mcp", ping_body)
            assert status_401 == 401
            status_secret, _ = _http_post(f"{base_url}/mcp", ping_body, {"Authorization": "Bearer django-secret-key"})
            assert status_secret == 401
            status_200, body_200 = _http_post(
                f"{base_url}/mcp", ping_body, {"Authorization": "Bearer valid-mcp-secret"}
            )
            assert status_200 == 200 and json.loads(body_200)["result"] == {}
            status_202, _ = _http_post(f"{base_url}/mcp", notify_body, {"Authorization": "Token valid-mcp-secret"})
            assert status_202 == 202
            status_400, body_400 = _http_post(f"{base_url}/mcp", b"{bad", {"Authorization": "Bearer valid-mcp-secret"})
            assert status_400 == 400 and _extract_error_code(json.loads(body_400)) == -32700

        app = server.as_asgi_app(require_auth=True)
        assert (await _asgi_call(app, method="GET", path="/health"))[0] == 200
        assert (await _asgi_call(app, method="POST", path="/unknown"))[0] == 404
        assert (await _asgi_call(app, method="GET", path="/mcp"))[0] == 405
        assert (await _asgi_call(app, method="POST", path="/mcp", body=ping_body))[0] == 401
        ok_status, ok_body = await _asgi_call(
            app,
            method="POST",
            path="/mcp",
            body=ping_body,
            headers=[(b"authorization", b"Bearer valid-mcp-secret")],
        )
        assert ok_status == 200 and json.loads(ok_body.decode("utf-8"))["result"] == {}
        notify_status, _ = await _asgi_call(
            app,
            method="POST",
            path="/mcp",
            body=notify_body,
            headers=[(b"authorization", b"Token valid-mcp-secret")],
        )
        assert notify_status == 202
