"""Security and JSON-RPC 2.0 request-id contract matrices for the MCP HTTP and ASGI transports."""

from __future__ import annotations

import asyncio
import io
import json
import threading
from collections.abc import Callable
from http.client import HTTPConnection
from types import SimpleNamespace

import pytest
from asgiref.typing import ASGIReceiveEvent, ASGISendEvent, HTTPScope
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.types import is_object_dict
from contextunity.django.management.commands.cu_tools import Command
from contextunity.django.tools.auth import McpHttpRejection as _R
from contextunity.django.tools.mcp_server import McpJsonRpcServer
from contextunity.django.tools.registry import ToolRegistry
from django.conf import settings as django_settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import HttpRequest
from django.test import override_settings

if not django_settings.configured:
    django_settings.configure(SECRET_KEY="test-secret-key", INSTALLED_APPS=["contextunity.django"])

_CSRF_SECRET = "a" * 32  # "b" * 64 is a masked form of it
_STAFF = {"cookie": f"sessionid=staffsession; csrftoken={_CSRF_SECRET}", "x-csrftoken": _CSRF_SECRET}
_STATUSES = {"HOST": 403, "ORIGIN": 403, "CSRF": 403, "CONTENT_TYPE": 415, "UNAUTHORIZED": 401}
_BEARER = {"authorization": "Bearer mcp-secret"}
_SETTINGS: dict[str, object] = {"SECRET_KEY": "django-key", "CU_DJANGO_MCP_BEARER": "mcp-secret", "ALLOWED_HOSTS": []}
_NO_BEARER_SETTING = {"CU_DJANGO_MCP_BEARER": "", "CU_PROJECT_SECRET": "other"}
_HTTPS = {"SECURE_PROXY_SSL_HEADER": ("HTTP_X_FORWARDED_PROTO", "https")}
_BROKEN_STAFF = {**_STAFF, "cookie": "sessionid=brokensession"}
_SESSIONS = {"CSRF_USE_SESSIONS": True}
_CUSTOM_CSRF = {**_SESSIONS, "CSRF_HEADER_NAME": "HTTP_X_CUSTOM_CSRF"}
_HTTPS_STAFF = {**_STAFF, "x-forwarded-proto": "https"}
_TLS_SITE = {**_HTTPS, "ALLOWED_HOSTS": [".example.com"]}
_DOMAIN = {**_TLS_SITE, "CSRF_COOKIE_DOMAIN": ".example.com"}
_SESSION_DOMAIN = {**_TLS_SITE, "SESSION_COOKIE_DOMAIN": ".example.com", "CSRF_USE_SESSIONS": True}
_DOMAIN_STAFF = {**_HTTPS_STAFF, "host": "mcp.example.com"}
_FORWARDED_PORT = {**_DOMAIN, "USE_X_FORWARDED_PORT": True}
_PROXIED = {"ALLOWED_HOSTS": ["mcp.example"], "USE_X_FORWARDED_HOST": True}
_LATIN_FORM = {"content-type": "application/x-www-form-urlencoded; charset=latin-1"}
# The last port is what Django makes of a repeated X-Forwarded-Port
_REFERER, _REFERER_8443, _REFERER_JOINED = (f"https://app.example.com{p}/" for p in ("", ":8443", ":8443,443"))
_LOCAL_ORIGIN = {"origin": "http://127.0.0.1"}
_JSON = "application/json; charset=utf-8"
_TEXT_TWICE, _FORM_TWICE = ({"content-type": f"{_JSON}\n{extra}"} for extra in ("text/plain", "multipart/form-data"))
_WILDCARD = {"CSRF_TRUSTED_ORIGINS": ["https://*.ok.example"]}
_CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "record_call"}}
_BODY = json.dumps(_CALL).encode()
type _Address = tuple[str, int | None] | None
_calls: list[str] = []  # executed tools and failed session store loads


class _FalseyVerifier(list[tuple[str | None, str | None]]):  # an empty list, so falsy until the first call
    def __call__(self, session_key: str | None, auth_header: str | None) -> bool:
        self.append((session_key, auth_header))
        return True


class _RecordingToolkit(FederatedToolkit):
    @tool("record_call")
    def record_call(self) -> dict[str, object]:
        """Record that a tool was executed."""
        _calls.append("record_call")
        return {"ok": True}


@pytest.fixture(autouse=True)
def session_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset recorded calls and stub the database-backed user and session lookups."""
    from django.contrib import auth
    from django.contrib.sessions.backends.db import SessionStore

    def fake_get_user(request: HttpRequest) -> SimpleNamespace:
        staff = request.session.session_key == "staffsession"
        return SimpleNamespace(is_authenticated=staff, is_active=staff, is_staff=staff, is_superuser=False)

    def fake_load(store: SessionStore) -> dict[str, str]:
        if store.session_key == "brokensession":
            _calls.append("store_error")
            raise OSError("session store is unavailable")
        return {"_csrftoken": _CSRF_SECRET} if store.session_key == "staffsession" else {}

    _calls.clear()
    monkeypatch.setattr(auth, "get_user", fake_get_user)
    monkeypatch.setattr(SessionStore, "load", fake_load)
    monkeypatch.setenv("CU_DJANGO_MCP_BEARER", "env-secret")
    monkeypatch.setenv("CU_PROJECT_SECRET", "project-secret")


def _server(auth_verifier: Callable[[str | None, str | None], bool] | None = None) -> McpJsonRpcServer:
    return McpJsonRpcServer(ToolRegistry([_RecordingToolkit]), tenant="t", user_id="u", auth_verifier=auth_verifier)


def _fields(headers: dict[str, str]) -> list[tuple[str, str]]:
    """Return wire fields; a newline in a value separates repeated fields."""
    return [(name, field) for name, value in headers.items() for field in value.split("\n")]


def _post_http(server: McpJsonRpcServer, headers: dict[str, str], body: bytes, require_auth: bool) -> tuple[int, bytes]:
    with server.make_http_server("127.0.0.1", 0, require_auth=require_auth) as httpd:
        worker = threading.Thread(target=httpd.handle_request, daemon=True)
        worker.start()
        connection = HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
        connection.putrequest("POST", "/mcp", skip_host=True)
        for name, value in [*_fields(headers), ("content-length", str(len(body)))]:
            connection.putheader(name, value)
        connection.endheaders(body)
        response = connection.getresponse()
        result = response.status, response.read()
        worker.join(timeout=5)
    return result


async def _post_asgi(
    server: McpJsonRpcServer,
    headers: dict[str, str],
    body: bytes,
    require_auth: bool,
    client: tuple[str, int] | None = ("127.0.0.1", 1),
    scheme: str = "http",
    server_address: _Address = None,
) -> tuple[int, bytes]:
    scope: HTTPScope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": scheme,
        "path": "/mcp",
        "raw_path": b"/mcp",
        "root_path": "",
        "query_string": b"",
        "headers": [(name.encode(), value.encode("latin-1")) for name, value in _fields(headers)],
        "client": client,
        "server": server_address,
        "extensions": {},
    }
    sent: list[ASGISendEvent] = []

    async def receive() -> ASGIReceiveEvent:
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(event: ASGISendEvent) -> None:
        sent.append(event)

    await server.as_asgi_app(require_auth=require_auth)(scope, receive, send)
    status = sum(event["status"] for event in sent if event["type"] == "http.response.start")
    return status, b"".join(event["body"] for event in sent if event["type"] == "http.response.body")


@pytest.mark.parametrize(
    ("headers", "config", "expected"),
    [
        (_BEARER, {}, None),
        ({}, {}, _R.UNAUTHORIZED),
        ({"authorization": "Bearer env-secret"}, _NO_BEARER_SETTING, None),
        ({"authorization": "Bearer project-secret"}, _NO_BEARER_SETTING, _R.UNAUTHORIZED),
        ({"authorization": "Bearer other"}, _NO_BEARER_SETTING, _R.UNAUTHORIZED),
        ({"authorization": "Bearer same"}, {"CU_DJANGO_MCP_BEARER": "same", "SECRET_KEY": "same"}, _R.UNAUTHORIZED),
        # Cookie sessions need CSRF, and a supplied Authorization header never falls back to them
        (_STAFF, {}, None),
        ({**_STAFF, "x-csrftoken": "b" * 64}, {}, None),
        ({**_STAFF, **_LOCAL_ORIGIN, "sec-fetch-site": "same-origin"}, {}, None),
        ({**_STAFF, "cookie": "sessionid=staffsession"}, _SESSIONS, None),
        ({**_STAFF, **_LOCAL_ORIGIN}, _SESSIONS, None),
        ({**_STAFF, "origin": "null", "content-type": "multipart/form-data"}, _SESSIONS, _R.ORIGIN),
        ({**_STAFF, "x-csrftoken": "b" * 32}, _SESSIONS, _R.CSRF),
        (_BROKEN_STAFF, _SESSIONS, _R.UNAUTHORIZED),
        ({"cookie": "sessionid=staffsession"}, {}, _R.CSRF),
        ({"cookie": _STAFF["cookie"]}, {}, _R.CSRF),
        ({**_STAFF, "x-csrftoken": "b" * 32, **_LOCAL_ORIGIN}, {"CSRF_FAILURE_VIEW": "missing"}, _R.CSRF),
        ({**_STAFF, "x-csrftoken": "short"}, {}, _R.CSRF),
        ({**_STAFF, "cookie": _STAFF["cookie"].replace("staff", "other")}, {}, _R.UNAUTHORIZED),
        ({**_STAFF, "authorization": "Bearer wrong"}, {}, _R.UNAUTHORIZED),
        ({**_STAFF, "authorization": ""}, {}, _R.UNAUTHORIZED),
        # HTTPS sessions need Origin or a Referer on the client-facing port; bearer requests need neither
        (_HTTPS_STAFF, _HTTPS, _R.CSRF),
        ({**_HTTPS_STAFF, "origin": "https://127.0.0.1"}, _HTTPS, None),
        ({**_HTTPS_STAFF, "referer": "https://127.0.0.1/app"}, _HTTPS, None),
        ({**_BEARER, "x-forwarded-proto": "https"}, _HTTPS, None),
        ({**_DOMAIN_STAFF, "referer": _REFERER}, _DOMAIN, None),
        ({**_DOMAIN_STAFF, "referer": _REFERER}, _SESSION_DOMAIN, None),
        ({**_DOMAIN_STAFF, "referer": _REFERER_8443}, _DOMAIN, _R.CSRF),
        ({**_DOMAIN_STAFF, "referer": "https://evil.example/"}, _DOMAIN, _R.CSRF),
        ({**_DOMAIN_STAFF, "host": "mcp.example.com:8443", "referer": _REFERER_8443}, _DOMAIN, None),
        ({**_DOMAIN_STAFF, "x-forwarded-port": "8443", "referer": _REFERER_8443}, _FORWARDED_PORT, None),
        # Content-Type is checked after Origin, before credentials, and without parsing a form
        ({"content-type": "text/plain"}, {}, _R.CONTENT_TYPE),
        ({**_BEARER, "content-type": f"{_JSON}; x*=bogus''%41"}, {}, None),
        ({**_STAFF, **_LOCAL_ORIGIN, "content-type": "multipart/form-data"}, {}, _R.CONTENT_TYPE),
        ({"cookie": _STAFF["cookie"], **_LOCAL_ORIGIN, **_LATIN_FORM}, {}, _R.CONTENT_TYPE),
        ({**_BEARER, "content-type": ""}, {}, _R.CONTENT_TYPE),
        ({**_BEARER, "host": "[::1]:8765"}, {}, None),
        ({**_BEARER, "host": "mcp.example"}, {"ALLOWED_HOSTS": ["mcp.example"]}, None),
        ({**_BEARER, "host": "evil.example", "x-forwarded-host": "mcp.example"}, _PROXIED, _R.HOST),
        ({**_BEARER, "host": "bad host", "x-forwarded-host": "mcp.example"}, _PROXIED, _R.HOST),
        ({**_BEARER, "host": "", "content-type": ""}, {"ALLOWED_HOSTS": ["*"]}, _R.HOST),
        ({**_BEARER, "origin": "http://evil.example"}, {}, _R.ORIGIN),
        ({**_BEARER, "origin": "http://[bad"}, {}, _R.ORIGIN),
        ({**_BEARER, "sec-fetch-site": "cross-site"}, {}, _R.ORIGIN),
        ({**_BEARER, "origin": "https://ok.example"}, {"CSRF_TRUSTED_ORIGINS": ["https://ok.example"]}, None),
        ({**_BEARER, "origin": "https://a.ok.example"}, _WILDCARD, None),
        ({**_BEARER, "origin": "http://a.ok.example"}, _WILDCARD, _R.ORIGIN),
        # A repeated field fails the guard that reads it, in guard order and before the session store is read
        ({**_BEARER, "host": "127.0.0.1\n127.0.0.1"}, {"ALLOWED_HOSTS": ["*"]}, _R.HOST),
        ({**_BEARER, "sec-fetch-site": "same-origin\nsame-origin"}, {}, _R.ORIGIN),
        ({**_BEARER, "origin": "https://evil.example\n@a.ok.example"}, _WILDCARD, _R.ORIGIN),
        ({**_BEARER, "origin": "https://a.ok.example/x\nhttps://evil.example", **_TEXT_TWICE}, _WILDCARD, _R.ORIGIN),
        ({**_BEARER, **_LOCAL_ORIGIN, "x-forwarded-proto": "http\nhttps"}, _HTTPS, _R.ORIGIN),
        ({**_BEARER, "origin": "http://evil.example", **_TEXT_TWICE}, {}, _R.ORIGIN),
        ({**_BEARER, **_TEXT_TWICE}, {}, _R.CONTENT_TYPE),
        ({**_STAFF, **_LOCAL_ORIGIN, **_FORM_TWICE}, {}, _R.CONTENT_TYPE),
        ({**_BEARER, "content_type": "text/plain"}, {}, None),
        ({**_STAFF, "authorization": "Bearer mcp-secret\nBearer mcp-secret"}, {}, _R.UNAUTHORIZED),
        ({**_STAFF, "x-csrftoken": f"{_CSRF_SECRET}\n{_CSRF_SECRET}"}, {}, _R.CSRF),
        ({**_STAFF, "x-forwarded-proto": "http\nhttps"}, _HTTPS, _R.CSRF),
        ({**_BROKEN_STAFF, "x-custom-csrf": f"{_CSRF_SECRET}\n{_CSRF_SECRET}"}, _CUSTOM_CSRF, _R.CSRF),
        ({**_BROKEN_STAFF, "x-forwarded-proto": "http\nhttps"}, {**_HTTPS, **_SESSIONS}, _R.CSRF),
        ({**_HTTPS_STAFF, "referer": "https://127.0.0.1/app\nhttps://evil.example/"}, _HTTPS, _R.CSRF),
        ({**_DOMAIN_STAFF, "x-forwarded-port": "8443\n443", "referer": _REFERER_JOINED}, _FORWARDED_PORT, _R.CSRF),
    ],
)
@pytest.mark.asyncio
async def test_post_guard_matrix(headers: dict[str, str], config: dict[str, object], expected: _R | None) -> None:
    sent = {"host": "127.0.0.1", "content-type": "application/json", **headers}
    with override_settings(**{**_SETTINGS, **config}):
        responses = [await _post_asgi(_server(), sent, _BODY, True), _post_http(_server(), sent, _BODY, True)]
    store_failed = expected is _R.UNAUTHORIZED and "brokensession" in sent.get("cookie", "")
    assert _calls == (["store_error"] * 2 if store_failed else ["record_call"] * (0 if expected else 2))
    for status, raw in responses:
        assert status == (_STATUSES[expected.name] if expected else 200)
        body_fields = {"error": expected.value[1], "detail": expected.value[2]} if expected else None
        assert (json.loads(raw) if expected else None) == body_fields


@pytest.mark.parametrize(
    ("client", "host", "expected"),
    [
        (("127.0.0.1", 1), "localhost", 200),
        (("10.0.0.5", 1), "localhost", 403),
        (None, "localhost", 403),
        (("127.0.0.1", 1), "evil.example", 403),
        (("127.0.0.1", 1), None, 403),
    ],
)
@pytest.mark.asyncio
async def test_no_auth_is_loopback_only(client: tuple[str, int] | None, host: str | None, expected: int) -> None:
    headers = {"content-type": "application/json"} | ({"host": host} if host else {})
    with override_settings(ALLOWED_HOSTS=[]):
        assert (await _post_asgi(_server(), headers, _BODY, False, client))[0] == expected
        if client == ("127.0.0.1", 1):
            assert _post_http(_server(), headers, _BODY, False)[0] == expected
    assert bool(_calls) is (expected == 200)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "", "192.0.2.1"])
def test_no_auth_rejects_non_loopback_bind(host: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        _ = _server().make_http_server(host, 0, require_auth=False)
    with override_settings(CONTEXTUNITY_TOOLKITS=[]), pytest.raises(CommandError, match="--no-auth"):
        call_command(Command(), "mcp", "--transport", "http", "--host", host, "--no-auth")


@pytest.mark.asyncio
async def test_falsey_custom_verifier_stays_authoritative() -> None:
    asgi_verifier, http_verifier = _FalseyVerifier(), _FalseyVerifier()
    headers = {**_STAFF, "host": "localhost", "Content-Type": "application/json"}
    with override_settings(ALLOWED_HOSTS=[]):
        for credential, status in (("Bearer signed", 200), ("", 200), ("Bearer signed\nBearer signed", 401)):
            headers["authorization"] = credential
            assert (await _post_asgi(_server(asgi_verifier), headers, _BODY, True))[0] == status
            assert _post_http(_server(http_verifier), headers, _BODY, True)[0] == status
    assert asgi_verifier == http_verifier == [(None, "Bearer signed"), (None, "")]


@pytest.mark.parametrize(
    ("scheme", "address", "headers", "expected"),
    [
        ("https", ("127.0.0.1", 8443), {"referer": _REFERER_8443}, 200),
        ("https", ("127.0.0.1", 8443), {"referer": _REFERER}, 403),
        ("https", ("/run/mcp.sock", None), {"referer": _REFERER}, 200),
        ("https", None, {"origin": "https://mcp.example.com"}, 200),
        ("https", None, {"origin": "http://mcp.example.com"}, 403),
        ("", None, {"origin": "http://mcp.example.com"}, 200),
    ],
)
@pytest.mark.asyncio
async def test_asgi_server_metadata(scheme: str, address: _Address, headers: dict[str, str], expected: int) -> None:
    sent = {**_STAFF, "host": "mcp.example.com", "content-type": "application/json", **headers}
    with override_settings(ALLOWED_HOSTS=[".example.com"], CSRF_COOKIE_DOMAIN=".example.com"):
        assert (await _post_asgi(_server(), sent, b"{}", True, None, scheme, address))[0] == expected


@pytest.mark.parametrize(
    ("body", "status", "code", "echoed_id"),
    [
        *[(json.dumps({**_CALL, "id": value}), 200, None, value) for value in (None, "abc", "", 0, 7, 1.5)],
        *[(json.dumps({**_CALL, "id": value}), 200, -32600, None) for value in (True, False, {}, {"a": [1]}, [], [1])],
        ("[]", 400, -32600, None),
        ('{"jsonrpc": "1.0", "id": [], "method": 5}', 200, -32600, None),
        ('{"jsonrpc": "1.0", "id": 9, "method": "ping"}', 200, -32600, 9),
        ('{"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "record_call"}}', 202, None, None),
        ('{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": [NaN]}}', 400, -32700, None),
        ('{"jsonrpc": "2.0", "id": Infinity, "method": "ping"}', 400, -32700, None),
        ('{"jsonrpc": "2.0", "id": 1e999, "method": "ping"}', 400, -32700, None),
        ('{"jsonrpc": "2.0", "id": "\xff", "method": "ping"}', 400, -32700, None),
    ],
)
@pytest.mark.asyncio
async def test_jsonrpc_request_id_matrix(body: str, status: int, code: int | None, echoed_id: object) -> None:
    headers = {"host": "localhost", "content-type": "application/json"}
    with override_settings(ALLOWED_HOSTS=[]):
        actual_status, raw = await _post_asgi(_server(), headers, body.encode("latin-1"), False)
        assert _post_http(_server(), headers, body.encode("latin-1"), False) == (actual_status, raw)
    stdout = io.StringIO()
    stdin = io.TextIOWrapper(io.BytesIO(body.encode("latin-1")), encoding="utf-8")
    await asyncio.to_thread(_server().serve_stdio, stdin, stdout)
    assert stdout.getvalue().encode() == (raw + b"\n" if raw else b"")
    assert (actual_status, bool(raw)) == (status, status != 202)
    assert bool(_calls) is (status == 200 and code is None)
    payload: object = json.loads(raw or b'{"id": null}')
    assert is_object_dict(payload)
    error = payload.get("error")
    assert (error["code"] if is_object_dict(error) else None) == code
    assert payload["id"] == echoed_id and type(payload["id"]) is type(echoed_id)
