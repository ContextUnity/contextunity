"""Async-safe dispatch and strict ``ToolOutcome`` matrices across ToolDispatcher, cu_tools, and MCP."""

from __future__ import annotations

import asyncio
import gc
import io
import json
import os
import socket
import stat
import threading
from collections import UserDict
from collections.abc import Awaitable, Callable, Generator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager, closing, contextmanager, nullcontext
from dataclasses import replace
from functools import partial, reduce
from http.client import HTTPResponse
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import TypeGuard
from unittest.mock import Mock, patch

import pytest
from asgiref.sync import SyncToAsync, sync_to_async
from asgiref.typing import ASGIReceiveEvent, ASGISendEvent, HTTPScope
from contextunity.core.narrowing import await_object, object_attr
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.types import is_object_dict
from contextunity.django.management.commands.cu_tools import Command
from contextunity.django.tools import ToolDispatcher, ToolRegistry, bind_input, mcp_server
from contextunity.django.tools.cli import load_json_arguments
from contextunity.django.tools.dispatcher import ToolOutcome
from contextunity.django.tools.mcp_server import McpJsonRpcServer
from django.conf import settings as django_settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.utils import ConnectionHandler
from django.test import override_settings
from django.utils.asyncio import async_unsafe
from pydantic import BaseModel, ValidationError, model_validator

if not django_settings.configured:
    django_settings.configure(SECRET_KEY="test-secret-key", INSTALLED_APPS=["contextunity.django"])

type _Act = Callable[[object, FederatedToolCallContext], object]
type _Hook = Callable[..., dict[str, object] | Awaitable[dict[str, object]]]
_CTX = FederatedToolCallContext(project_id="p", tool_name="t", request_id="r", caller_tenant="a", user_id="u")
_REFUSED_CTX = replace(_CTX)
_calls: list[tuple[object, bool]] = []  # the toolkit of each finished body, and whether it kept its own ctx
_validated: list[object] = []  # the input of each ``_WireInput`` validation


class _WireInput(BaseModel):
    valid: bool

    @model_validator(mode="before")
    @classmethod
    def count(cls, data: object) -> object:
        _validated.append(data)
        if data == {"valid": "secret"}:
            raise KeyError("secret")
        return data


class DispatchToolkit(FederatedToolkit):
    def __init__(self) -> None:
        super().__init__()
        self.built_on = threading.get_ident()

    @tool("run_sync")
    def run_sync(self, act: _Act, *, ctx: FederatedToolCallContext) -> object:
        return act(self, ctx)

    @tool("run_async")
    async def run_async(self, act: _Act, *, ctx: FederatedToolCallContext) -> object:
        return await await_object(act(self, ctx))

    @tool("run_awaitable")
    def run_awaitable(self, act: _Act, *, ctx: FederatedToolCallContext) -> Awaitable[object]:
        return self.run_async(act, ctx=ctx)

    @tool("mutate_after_return")
    @bind_input(_WireInput)
    async def mutate_after_return(self, valid: bool) -> dict[str, object]:
        items: list[float] = [1]
        _ = asyncio.get_running_loop().call_soon(items.append, float("nan"))
        return {"ok": True if valid else 1, "items": items}


class GuardedToolkit(FederatedToolkit):
    """Its constructor and every later ``ctx`` write raise ``SynchronousOnlyOperation`` on an event loop."""

    @tool("guarded")
    def guarded(self, *, ctx: FederatedToolCallContext) -> dict[str, object]:
        return {"ok": object_attr(self, "ctx") is ctx}


@async_unsafe
def _write_ctx(toolkit: object, value: object) -> None:
    setattr(toolkit, "own_ctx", value)
    if value is _REFUSED_CTX:
        raise LookupError("ctx refused")


setattr(GuardedToolkit, "ctx", property(lambda toolkit: object_attr(toolkit, "own_ctx"), _write_ctx))


class StatefulDispatchToolkit(FederatedToolkit, stateful=True):
    def __init__(self) -> None:
        super().__init__()
        _calls.append((self, False))

    @tool("stateful_tool")
    def stateful_tool(self) -> dict[str, object]:
        return {"ok": True}


class HookToolkit(FederatedToolkit):
    @tool("hooked")
    def hooked(self) -> object:
        return _hook()


def _hooked_server(act: _Hook) -> McpJsonRpcServer:
    hooks = partial(McpJsonRpcServer, list_resources=act, read_resource=act, list_prompts=act, get_prompt=act)
    return hooks(ToolRegistry([HookToolkit]), tenant="tenant-a", user_id="user-1")


_hook = Mock()
_HOOKED = _hooked_server(_hook)
_REGISTRY = ToolRegistry([DispatchToolkit, GuardedToolkit])
_limited_server = partial(McpJsonRpcServer, _REGISTRY, tenant="tenant-a", user_id="user-1")
_DISPATCHER, _SERVER = ToolDispatcher(_REGISTRY), _limited_server()
_INTERNAL_ERROR = {"jsonrpc": "2.0", "id": 7, "error": {"code": -32603, "message": "Internal error: tool call failed."}}
_PING = '{"jsonrpc":"2.0","id":"é","method":"ping"}'.encode()
_PONG = '{"jsonrpc": "2.0", "id": "é", "result": {}}'
_TOO_LARGE = {"code": -32600, "message": f"Request body exceeds {len(_PING)} bytes."}
_BAD_LENGTH = {"code": -32600, "message": "Invalid Content-Length."}
_NOT_JSON = {"code": -32700, "message": "Parse error: body is not valid JSON."}
_INCOMPLETE = {"code": -32600, "message": "Incomplete request body."}
_HEADERS = [(b"host", b"127.0.0.1"), (b"content-type", b"application/json")]
_UNREAD = b"the server stops before this chunk"


@pytest.fixture(autouse=True)
def clean_probes() -> Generator[None]:
    _calls.clear()
    _validated.clear()
    yield
    _calls.clear()


def _message(name: str, arguments: dict[str, object]) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


def _probe(toolkit: object, ctx: FederatedToolCallContext) -> dict[str, object]:
    _calls.append((toolkit, object_attr(toolkit, "ctx") is ctx))
    return {"ok": True, "threads": [object_attr(toolkit, "built_on"), threading.get_ident()]}


def _query(toolkit: object, ctx: FederatedToolCallContext) -> dict[str, object]:
    sqlite = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
    # Django raises SynchronousOnlyOperation here when this thread runs an event loop
    with closing(ConnectionHandler(sqlite)["default"]) as connection, connection.cursor() as cursor:
        assert cursor.execute("SELECT 42").fetchone() == (42,)
    return _probe(toolkit, ctx)


@pytest.mark.parametrize(("name", "act"), [("run_sync", _query), ("run_async", _probe)])
def test_tools_run_on_the_right_side_of_the_event_loop(name: str, act: _Act) -> None:
    arguments: dict[str, object] = {"act": act}
    message, is_async = _message(name, arguments), name == "run_async"
    responses = [asyncio.run(_SERVER.handle_message_async(message)), _SERVER.handle_message(message)]
    results = [item["result"]["structuredContent"] for item in json.loads(json.dumps(responses))]
    envelopes = [asyncio.run(_DISPATCHER.invoke_async(name, context=_CTX, arguments=arguments)), results[0]]
    envelopes += [_DISPATCHER.invoke_sync(name, context=_CTX, arguments=arguments), results[1]]
    # The caller's thread runs async tools for async callers and sync tools for sync callers, nothing else
    on_caller_thread = [envelope.pop("threads") == [threading.get_ident()] * 2 for envelope in envelopes]
    assert on_caller_thread == [is_async, is_async, not is_async, not is_async]
    assert envelopes == [{"ok": True}] * 4 and len({id(toolkit) for toolkit, kept in _calls if kept}) == 4


class _HeldCall:
    """An async call of a sync tool whose body waits for ``release`` in the worker thread."""

    def __init__(self) -> None:
        self.started, self.release, self.finished = threading.Event(), threading.Event(), threading.Event()
        call = _DISPATCHER.invoke_async("run_sync", context=replace(_CTX), arguments={"act": self._hold})
        self.task = asyncio.create_task(call)

    def _hold(self, toolkit: object, ctx: FederatedToolCallContext) -> object:
        self.started.set()
        released, envelope = self.release.wait(5), _probe(toolkit, ctx)
        self.finished.set()
        return envelope if released else None


async def test_stateless_sync_setup_offloads_and_isolates_concurrent_calls() -> None:
    with pytest.raises(LookupError, match="ctx refused"):
        _ = await _DISPATCHER.invoke_async("guarded", context=_REFUSED_CTX)
    assert await _DISPATCHER.invoke_async("guarded", context=_CTX) == {"ok": True}
    assert '"isError": false' in json.dumps(await _SERVER.handle_message_async(_message("guarded", {})))
    held, second_runs, children = _HeldCall(), asyncio.Event(), list[asyncio.Task[bool]]()

    async def spawn_child(toolkit: object, ctx: FederatedToolCallContext) -> object:
        async def child() -> bool:
            return await second_runs.wait() and object_attr(toolkit, "ctx") is ctx

        children.append(asyncio.create_task(child()))
        return _probe(toolkit, ctx)

    async def release_child(toolkit: object, ctx: FederatedToolCallContext) -> object:
        second_runs.set()
        assert await children[0]
        return _probe(toolkit, ctx)

    assert await asyncio.to_thread(held.started.wait, 5)
    for act in (spawn_child, release_child):
        assert (await _DISPATCHER.invoke_async("run_async", context=replace(_CTX), arguments={"act": act}))["ok"]
    assert not held.finished.is_set()
    held.release.set()
    assert (await held.task)["ok"] and len({id(toolkit) for toolkit, kept in _calls if kept}) == 3


async def test_cancelled_caller_does_not_wait_for_its_sync_tool() -> None:
    held = _HeldCall()
    assert await asyncio.to_thread(held.started.wait, 5)
    assert held.task.cancel()
    with pytest.raises(asyncio.CancelledError):
        _ = await held.task
    assert not held.finished.is_set()
    held.release.set()
    assert await asyncio.to_thread(held.finished.wait, 5)


def _run_cu_tools(
    *command: str, registry: ToolRegistry = _REGISTRY, arguments: dict[str, object] | None = None
) -> tuple[str, str]:
    out, error = io.StringIO(), ""
    shared_registry = patch.object(ToolRegistry, "from_django_settings", return_value=registry)
    with shared_registry, patch(f"{Command.__module__}.load_json_arguments", return_value=arguments or {}):
        try:
            call_command(Command(), *command, stdout=out)
        except CommandError as raised:
            error = str(raised)
    return out.getvalue().strip(), error


def test_stateful_toolkit_is_rejected_fail_closed() -> None:
    registry = ToolRegistry([DispatchToolkit, StatefulDispatchToolkit])
    _calls.clear()
    with pytest.raises(ValueError, match="stateful=True toolkit 'StatefulDispatchToolkit'"):
        _ = ToolDispatcher(registry)
    with pytest.raises(ValueError, match="stateful=True"):
        _ = McpJsonRpcServer(registry, tenant="tenant-a", user_id="user-1")
    for command in (("call", "stateful_tool"), ("mcp",)):
        printed, error = _run_cu_tools(*command, registry=registry)
        assert printed == "" and "stateful=True" in error
    assert _calls == []  # no refusal built the toolkit


def _lying(base: type, **overrides: Mock) -> Callable[..., object]:
    """Subclass a built-in type with methods that misreport the stored value."""
    return type(f"Lying{base.__name__}", (base,), overrides)


class _EqSubStr(str): ...


class _SubStr(str):  # A dict keeps it apart from the plain string with the same text
    __eq__ = object.__eq__
    __hash__ = object.__hash__


# These hold two characters, so that only a size check made before the first copy refuses them
_LargeBytes, _LargeStr = (_lying(base, __len__=Mock(return_value=2**20 + 1)) for base in (bytes, str))
_lying_items = Mock(return_value=[(1, "x")])
_EvilStr, _EvilInt = _lying(str, __str__=Mock(return_value="evil")), _lying(int, __int__=Mock(return_value=666))
_EvilFloat = _lying(float, __float__=Mock(return_value=6.5))
_TopLyingLookupDict = _lying(
    dict,
    __iter__=Mock(side_effect=lambda: iter(["ok"])),
    keys=Mock(return_value=["ok"]),
    __getitem__=Mock(return_value=True),
)
_NestedHiddenBadKeyDict = _lying(
    dict,
    __iter__=Mock(side_effect=lambda: iter(["a"])),
    values=Mock(return_value=[1]),
    items=Mock(return_value=[("a", 1)]),
)
_LyingList = _lying(list, __iter__=Mock(side_effect=lambda: iter([1])), copy=Mock(return_value=[1]))
_ROW: list[object] = [1]
_ACCEPTED: list[tuple[object, dict[str, object]]] = [
    ({"ok": False, "error": "boom"}, {"ok": False, "error": "boom"}),
    (_lying(dict, get=Mock(return_value="not-a-bool"))(ok=True, rows=[1]), {"ok": True, "rows": [1]}),
    ({"ok": True, "nested": _lying(dict, items=_lying_items)({"a": 1})}, {"ok": True, "nested": {"a": 1}}),
    ({"ok": True, "a": _ROW, "b": _ROW}, {"ok": True, "a": [1], "b": [1]}),
    ({"ok": True, "v": [_EvilStr("a"), _EvilInt(1), _EvilFloat(0.5), None]}, {"ok": True, "v": ["a", 1, 0.5, None]}),
]
_RECURSION_LIMIT_ROW: dict[str, object] = {"ok": True, "deep": reduce(lambda v, _: [v], range(10**4), list[object]())}
_MALFORMED: list[object] = [
    *({"ok": value} for value in ("false", 1, 0, None)),
    *({"ok": True, "v": value} for value in ({1, 2}, (1, 2), float("nan"), float("inf"), {1: "a"}, "\ud800")),
    *(
        {"ok": True, "v": value}
        for value in (MappingProxyType({"a": 1}), _EvilFloat("nan"), _LyingList([float("nan")]))
    ),
    {"ok": True, "nested": _NestedHiddenBadKeyDict({1: "x"})},
    {"ok": True, "deep": reduce(lambda v, _: [v], range(256), list[object]())},
    _RECURSION_LIMIT_ROW,
    *({"ok": False, key: True} for key in (b"ok", _SubStr("ok"), 1)),
    *({key: True} for key in ("rows", _EqSubStr("ok"))),
    _lying(dict, get=Mock(return_value=True))(ok="false"),
    _TopLyingLookupDict({"ok": "false"}),
]


@contextmanager
def _no_finalizers_at_recursion_limit(raw: object) -> Generator[None]:
    """Keep the collector off for the row that exhausts the stack, where the finalizers it runs would fail."""
    enabled = gc.isenabled()
    if raw is _RECURSION_LIMIT_ROW:
        gc.disable()
    try:
        yield
    finally:
        if enabled:
            gc.enable()


@pytest.fixture
def quiet_collector(raw: object) -> Generator[None]:
    with _no_finalizers_at_recursion_limit(raw):
        yield


@pytest.mark.usefixtures("quiet_collector")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        *_ACCEPTED,
        *((raw, ValueError) for raw in _MALFORMED),
        *((raw, TypeError) for raw in ("not-a-dict", [1], None, MappingProxyType({"ok": True}))),
    ],
)
@pytest.mark.parametrize("name", ["run_sync", "run_async", "run_awaitable"])
def test_outcome_agreement_matrix(name: str, raw: object, expected: dict[str, object] | type[Exception]) -> None:
    def act(_toolkit: object, _ctx: object) -> object:
        if name == "run_sync" or not is_object_dict(raw) or type(raw) is not dict:
            return raw
        reply: dict[str, object] = {**raw}
        _ = asyncio.get_running_loop().call_soon(reply.update, {"ok": None})  # after the tool returned
        return reply

    arguments: dict[str, object] = {"act": act}
    printed, response = "", _INTERNAL_ERROR
    reason = "invalid JSON outcome" if expected is ValueError else "expected dict[str, object]"
    if isinstance(expected, dict):
        content = [{"type": "text", "text": json.dumps(expected)}]
        result = {"content": content, "structuredContent": expected, "isError": not expected["ok"]}
        printed, response = json.dumps(expected, indent=2), {"jsonrpc": "2.0", "id": 7, "result": result}
        reason = "" if expected["ok"] else "returned ok=False"
    for invoke in (
        lambda: asyncio.run(_DISPATCHER.invoke_outcome_async(name, context=_CTX, arguments=arguments)).to_dict(),
        lambda: _DISPATCHER.invoke_outcome_sync(name, context=_CTX, arguments=arguments).to_dict(),
        lambda: asyncio.run(_DISPATCHER.invoke_async(name, context=_CTX, arguments=arguments)),
        lambda: _DISPATCHER.invoke_sync(name, context=_CTX, arguments=arguments),
    ):
        try:
            assert invoke() == expected
        except (TypeError, ValueError) as error:
            # Exactly ValueError: its ValidationError subclass means rejected arguments
            assert type(error) is expected and reason in str(error)
    output, command_error = _run_cu_tools("call", name, arguments=arguments)
    assert output == printed and reason in command_error and bool(command_error) is bool(reason)
    message = _message(name, arguments)
    assert [asyncio.run(_SERVER.handle_message_async(message)), _SERVER.handle_message(message)] == [response] * 2
    _lying_items.assert_not_called()


def _rejects(error: str | None) -> AbstractContextManager[object]:
    return nullcontext() if error is None else pytest.raises(ValueError, match=error)


def _is_http_scope(scope: object) -> TypeGuard[HTTPScope]:
    return is_object_dict(scope) and scope["type"] == "http"


def _post_http(server: McpJsonRpcServer, headers: list[tuple[bytes, bytes]], body: bytes) -> tuple[int, str]:
    request = b"POST /mcp HTTP/1.0\r\n" + b"".join(b"%s: %s\r\n" % header for header in headers) + b"\r\n"
    httpd = server.make_http_server(port=0, require_auth=False)
    with override_settings(ALLOWED_HOSTS=[]), httpd, ThreadPoolExecutor(1) as pool:
        _ = pool.submit(httpd.handle_request)
        address = "127.0.0.1", httpd.server_port
        with socket.create_connection(address, timeout=5) as connection, HTTPResponse(connection) as response:
            connection.sendall(request + body)
            connection.shutdown(socket.SHUT_WR)
            response.begin()
            return response.status, response.read().decode()


async def _post_asgi(
    server: McpJsonRpcServer, headers: list[tuple[bytes, bytes]], *events: ASGIReceiveEvent
) -> tuple[list[tuple[int, str]], int]:
    """Return the responses and the number of events that the application did not read."""
    scope: object = {"type": "http", "method": "POST", "path": "/mcp", "headers": headers, "client": ("127.0.0.1", 1)}
    assert _is_http_scope(scope)
    received, sent = asyncio.Queue[ASGIReceiveEvent](), list[ASGISendEvent]()
    for event in events:
        received.put_nowait(event)

    async def send(event: ASGISendEvent) -> None:
        sent.append(event)

    with override_settings(ALLOWED_HOSTS=[]):
        await server.as_asgi_app(require_auth=False)(scope, received.get, send)
    statuses = [event["status"] for event in sent if event["type"] == "http.response.start"]
    bodies = [event["body"].decode() for event in sent if event["type"] == "http.response.body"]
    return list(zip(statuses, bodies, strict=True)), received.qsize()


def _body(chunk: bytes, more: bool = False) -> ASGIReceiveEvent:
    return {"type": "http.request", "body": chunk, "more_body": more}


async def _post(server: McpJsonRpcServer, *chunks: bytes, lengths: Sequence[bytes] = ()) -> list[tuple[int, str]]:
    """Send one body to the HTTP server and to the ASGI app; return both responses."""
    headers = [*_HEADERS, *((b"Content-Length", length) for length in lengths)]
    sized = headers if lengths or not any(chunks) else [*headers, (b"content-length", b"%d" % sum(map(len, chunks)))]
    events = [_body(chunk, chunk is not chunks[-1]) for chunk in chunks]
    responses, unread = await _post_asgi(server, headers, *events)
    assert unread == (_UNREAD in chunks)
    return [await asyncio.to_thread(_post_http, server, sized, b"".join(chunks)), *responses]


def _serve_stdio(server: McpJsonRpcServer, text: str, raw: bytes | None = None, limit: int = 2**20) -> list[str]:
    """Serve ``text`` and the same ``raw`` bytes from all kinds of streams; those with input give the same lines."""
    raw, (reader, writer) = text.encode() if raw is None else raw, os.pipe()
    with open(writer, "wb") as pipe:
        _ = pipe.write(raw)
    chars, binary = Mock(wraps=io.StringIO(text), buffer=io.StringIO("{")), Mock(wraps=io.BytesIO(raw).readline)
    files = [io.TextIOWrapper(file, "utf-8") for file in (io.BytesIO(raw), io.FileIO(reader))]
    served: list[list[str]] = []
    kept = Mock(wraps=io.StringIO(text, newline=""), buffer=None)  # its reads also end after a lone CR
    for stream in (chars, Mock(buffer=SimpleNamespace(readline=binary)), *files, kept):
        stdout = io.StringIO()
        with closing(stream):
            server.serve_stdio(stream, stdout)
        served.append(stdout.getvalue().splitlines())
    sizes = [call.args[0] for readline in (chars.readline, binary, kept.readline) for call in readline.call_args_list]
    assert all(0 < size <= limit + 2 for size in sizes)  # also when it skips the rest of a long line
    assert "{\r" not in text or limit in sizes  # the rest of a started line gets only the room that is left
    lines = served[0] or served[1]
    assert served == [lines if text else [], *[lines if raw else []] * 3, lines if text else []]
    return lines


@contextmanager
def _single_lookup() -> Generator[None]:
    lookup = patch.object(_REGISTRY, "get_entry", wraps=_REGISTRY.get_entry)
    with lookup as get_entry, patch.object(ToolRegistry, "__contains__") as contains:
        yield
    assert (get_entry.call_count, contains.call_count) == (1, 0)


@pytest.mark.parametrize("valid", [True, False])
async def test_transports_send_identical_strict_json(valid: bool) -> None:
    content = [{"type": "text", "text": '{"ok": true, "items": [1]}'}]
    result = {"content": content, "structuredContent": {"ok": True, "items": [1]}, "isError": False}
    wire = json.dumps({"jsonrpc": "2.0", "id": 7, "result": result} if valid else _INTERNAL_ERROR)
    message = json.dumps(_message("mutate_after_return", {"valid": valid}))
    assert await _post(_SERVER, message.encode()) == [(200, wire)] * 2
    assert await asyncio.to_thread(_serve_stdio, _SERVER, message) == [wire]
    assert _validated == [{"valid": valid}] * 7  # once for each of the seven calls


async def test_tool_results_are_not_encoded_or_parsed_again() -> None:
    codec, parse = Mock(wraps=json), Mock()
    with patch.multiple(mcp_server, json=codec, json_loads=parse), _single_lookup():
        assert "result" in (await _SERVER.handle_message_async(_message("guarded", {})) or {})
    assert [call.args for call in codec.dumps.call_args_list] == [(7,)]  # only the id check
    parse.assert_not_called()


@pytest.mark.parametrize(
    ("chunks", "lengths", "status", "error"),
    [
        ((_PING,), (), 200, None),
        ((_PING[:9], _PING[9:]), (), 200, None),
        ((_PING[:9], _PING[9:]), (b"%d" % len(_PING),), 200, None),
        ((_PING,), (b" %d\t" % len(_PING), b"0" * 5000 + b"%d" % len(_PING)), 200, None),
        ((b"",), (b"0" * 5000,), 400, _NOT_JSON),
        ((b"{}",), (b"3",), 400, _INCOMPLETE),
        ((_PING + b" ",), (), 413, _TOO_LARGE),
        ((_PING, b" ", _UNREAD), (), 413, _TOO_LARGE),
        *(((_UNREAD,), (length,), 413, _TOO_LARGE) for length in (b"%d" % (len(_PING) + 1), b"9" * 5000)),
        *(((_UNREAD,), (length,), 400, _BAD_LENGTH) for length in (b"-1", b"x", b"1_0", b"\xb2")),
        ((_UNREAD,), (b"1", b"2"), 400, _BAD_LENGTH),
        *(((body,), (), 400, _NOT_JSON) for body in (b"", b'{"id": "\\ud800"}')),
    ],
)
async def test_request_size_is_bounded(
    chunks: tuple[bytes, ...], lengths: tuple[bytes, ...], status: int, error: dict[str, object] | None
) -> None:
    server = _limited_server(max_body_bytes=len(_PING))
    wire = _PONG if error is None else json.dumps({"jsonrpc": "2.0", "id": None, "error": error})
    assert await _post(server, *chunks, lengths=lengths) == [(status, wire)] * 2
    if not lengths and any(chunks):
        line, ping = b"".join(chunks).decode(), _PING.decode().replace("é", "aa")
        large = json.dumps({"jsonrpc": "2.0", "id": None, "error": _TOO_LARGE})
        spaced = ping.replace("aa", "a").replace("{", "{\r")  # JSON permits a lone CR, and it counts
        text = f"{line}\n{line}\r\n\n{ping}\r\n{ping}\rx\ry\n{spaced}\r\n{spaced} \n{line}"
        lines = await asyncio.to_thread(_serve_stdio, server, text, limit=len(_PING))
        assert lines == [wire, wire, _PONG.replace("é", "aa"), large, _PONG.replace("é", "a"), large, wire]


async def test_unfinished_http_bodies_are_not_dispatched() -> None:
    _hook.reset_mock(side_effect=True)
    call, refusal = json.dumps(_message("hooked", {})).encode(), {"jsonrpc": "2.0", "id": None, "error": _INCOMPLETE}
    short = [*_HEADERS, (b"content-length", b"%d" % (len(call) - 1))]
    assert await _post_asgi(_HOOKED, _HEADERS, _body(call, True), {"type": "http.disconnect"}) == ([], 0)
    assert await _post_asgi(_HOOKED, short, _body(call, True), _body(_UNREAD)) == ([(400, json.dumps(refusal))], 1)
    chunked = [*_HEADERS, (b"content-length", b"%d" % len(call)), (b"transfer-encoding", b"chunked")]
    status, answer = await asyncio.to_thread(_post_http, _HOOKED, chunked, call)
    assert status == 400 and "Transfer-Encoding is not supported." in answer
    _hook.assert_not_called()
    sized = [*_HEADERS, (b"content-length", b"%d" % len(_PING))]  # the server reads no more than the declared length
    assert await asyncio.to_thread(_post_http, _HOOKED, sized, _PING + _UNREAD) == (200, _PONG)
    gone = patch("http.server.BaseHTTPRequestHandler.send_response", side_effect=BrokenPipeError)
    with gone, patch("socketserver.BaseServer.handle_error") as crashed, pytest.raises(ConnectionError):
        _ = await asyncio.to_thread(_post_http, _HOOKED, sized, b"")  # the client left after an incomplete body
    crashed.assert_not_called()


async def test_asgi_rejects_oversized_chunk_before_copying() -> None:
    assert isinstance(large := _LargeBytes(b"{}"), bytes)
    (response,), unread = await _post_asgi(_SERVER, _HEADERS, _body(large, True), _body(_UNREAD))
    assert response[0] == 413 and "exceeds 1048576 bytes" in response[1] and unread == 1
    with patch.object(mcp_server, "json_loads", wraps=mcp_server.json_loads) as parse:
        assert await _post_asgi(_SERVER, _HEADERS, _body(b"", True), _body(_PING)) == ([(200, _PONG)], 0)
    assert parse.call_args.args[0] is _PING  # a body in one piece is not copied


def test_stdio_separates_byte_limits_from_malformed_utf8() -> None:
    size, recovered = len(_PING), {"code": -32600, "message": "JSON-RPC message must be an object."}
    for limit, text, raw, errors in (
        (size, "", b"\xff" * size + b"\n" + b"\xff" * (size + 2) + b"\r\n" + _PING, [_NOT_JSON, None, {}]),
        (4, "", b"\xff\xed\xa0\x80\n1", [_NOT_JSON, recovered]),
        (3, "", b"\xff\xed\xa0\x80\n1", [None, recovered]),
        (4, "\udcff\ud800\n1", b"", [_NOT_JSON, recovered]),
        (1, "\ud800\ud800\n" + "\ud800" * 9 + "\n1", b"", [None, None, recovered]),
        (1, "é\n1", None, [None, recovered]),
    ):
        lines = _serve_stdio(_limited_server(max_body_bytes=limit), text, raw, limit)
        oversized = {"code": -32600, "message": f"Request body exceeds {limit} bytes."}
        assert [json.loads(line).get("error", {}) for line in lines] == [
            oversized if error is None else error for error in errors
        ]


@pytest.mark.parametrize("method", ["resources/list", "resources/read", "prompts/list", "prompts/get", "tools/call"])
@pytest.mark.parametrize(
    "outcome",
    [
        *(RuntimeError("secret"), KeyError("item"), asyncio.CancelledError("secret")),
        ValidationError.from_exception_data("secret", []),
        *([{"ok": True, "v": value}] for value in (float("nan"), (1,), {1: 2}, "\ud800")),
        *([None], [MappingProxyType({"ok": True})]),
        [_lying(dict, values=Mock(return_value=[[]]))({"resources": (1,)})],
    ],
)
async def test_callback_errors_are_redacted(
    caplog: pytest.LogCaptureFixture, method: str, outcome: BaseException | list[object]
) -> None:
    _hook.side_effect = outcome if isinstance(outcome, BaseException) else outcome * 7
    body = json.dumps({"jsonrpc": "2.0", "id": 7, "method": method, "params": {"uri": "doc://a", "name": "hooked"}})
    failed = {"code": -32603, "message": f"Internal error: {method.replace('tools/call', 'tool call')} failed."}
    if isinstance(outcome, KeyError) and method in ("resources/read", "prompts/get"):
        failed = {"code": -32602, "message": "'item'"}
    wire = json.dumps({"jsonrpc": "2.0", "id": 7, "error": failed})
    assert await _post(_HOOKED, body.encode()) == [(200, wire)] * 2
    assert await asyncio.to_thread(_serve_stdio, _HOOKED, f"{body}\n{_PING.decode()}\n") == [wire, _PONG]
    assert caplog.text.count(f"MCP request {method} failed") == (7 if failed["code"] == -32603 else 0)


async def test_callbacks_run_on_the_right_side_of_the_event_loop() -> None:
    async def on_loop(*_args: object) -> dict[str, object]:
        return off_loop()

    def off_loop(*_args: object) -> dict[str, object]:
        reply: dict[str, object] = {"ok": True, "thread": threading.get_ident()}
        # The loop first waits for this worker job to end, and then clears before it reads the result of the job
        _ = loop.call_soon_threadsafe(lambda: SyncToAsync.single_thread_executor.submit(int).result(5))
        _ = loop.call_soon_threadsafe(reply.clear)
        return reply

    loop = asyncio.get_running_loop()
    here, sync_thread = threading.get_ident(), await sync_to_async(threading.get_ident)()
    hooks: list[tuple[_Hook, int]] = [(on_loop, here), (Mock(side_effect=on_loop), here), (off_loop, sync_thread)]
    responses, expected = list[object](), list[object]()
    for hook, thread in hooks:
        server = _hooked_server(hook)
        for method in ("resources/list", "resources/read", "prompts/list", "prompts/get"):
            message = {"jsonrpc": "2.0", "id": 7, "method": method, "params": {"uri": "doc://a", "name": "greet"}}
            responses.append(await server.handle_message_async(message))
            expected.append({"jsonrpc": "2.0", "id": 7, "result": {"ok": True, "thread": thread}})
    responses.append(await _DISPATCHER.invoke_async("run_sync", context=_CTX, arguments={"act": off_loop}))
    expected.append({"ok": True, "thread": sync_thread})
    assert responses == expected  # a callback that changes its result later does not change the response


@pytest.mark.parametrize("outcome", [asyncio.CancelledError(), RuntimeError("secret")])
async def test_cancelled_request_propagates(outcome: BaseException) -> None:
    started = asyncio.Event()

    async def wait_forever(*_: object) -> dict[str, object]:
        started.set()
        try:
            return {"done": await asyncio.Event().wait()}
        except asyncio.CancelledError:
            raise outcome from None

    message = {"jsonrpc": "2.0", "id": 7, "method": "resources/list"}
    request = asyncio.create_task(_hooked_server(wait_forever).handle_message_async(message))
    assert await started.wait() and request.cancel()
    (result,) = await asyncio.gather(request, return_exceptions=True)
    redacted = {**_INTERNAL_ERROR, "error": {"code": -32603, "message": "Internal error: resources/list failed."}}
    cancelled = isinstance(outcome, asyncio.CancelledError)
    assert (type(result) if cancelled else result) == (type(outcome) if cancelled else redacted)


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        *(({"id": value, "method": "ping"}, -32600) for value in ("\ud800", 10**5000)),
        ({"id": 7, "method": "\ud800"}, -32601),
        ({"id": 7, "method": "tools/call", "params": {"name": "\ud800"}}, -32602),
    ],
)
def test_error_responses_are_always_encodable(fields: dict[str, object], code: int) -> None:
    response = _SERVER.handle_message({"jsonrpc": "2.0", **fields})
    expected = f'{{"jsonrpc": "2.0", "id": {"null" if code == -32600 else 7}, "error": {{"code": {code}, '
    assert json.dumps(response, ensure_ascii=False).encode().startswith(expected.encode())


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ('{"a":"é"}', None),
        *((text, "exceed 10 bytes") for text in ('{"a":"é"} ', "\U0001f600" * 50)),
        ('{"a":"x"}\r\n', "exceed 10 bytes"),
        ("{bad", "Expecting property name"),
    ],
)
def test_cli_arguments_are_bounded(tmp_path: Path, text: str, error: str | None) -> None:
    (path := tmp_path / "args.json").write_bytes(text.encode())
    buffered, unbuffered, chars = io.BytesIO(text.encode()), io.FileIO(path), io.StringIO(text)
    load, refused = partial(load_json_arguments, max_bytes=10), error == "exceed 10 bytes"
    unsized = patch.object(os, "fstat", return_value=os.stat_result((stat.S_IFIFO, *[99] * 9)))
    with path.open("rb") as file, path.open("rb") as growing:
        for source, size in ((file, nullcontext()), (growing, unsized)):
            with patch.object(Path, "open", return_value=nullcontext(source)), size, _rejects(error):
                assert load(file_path="args.json") == {"a": "é"}
        assert (file.tell() == 0) is refused and growing.tell() <= 11  # a large regular file is not read at all
    plain = Mock(wraps=chars, buffer=io.StringIO("{"))  # a text buffer does not hold the raw bytes
    for stdin in (plain, io.TextIOWrapper(buffered, "utf-8"), io.TextIOWrapper(unbuffered, "utf-8")):
        with _rejects(error):
            assert load(json_text="-", stdin=stdin) == {"a": "é"}
        assert max(buffered.tell(), unbuffered.tell()) <= 11 and len(text[: chars.tell()].encode()) <= 14
    with _rejects(error):
        assert load(json_text=text) == {"a": "é"}
    unbuffered.close()
    assert isinstance(large := _LargeStr("{}"), str)
    with _rejects("exceed 1048576 bytes"):
        _ = load_json_arguments(json_text=large)


@pytest.mark.parametrize("limit", [0, True])
def test_size_limits_are_positive_integers(limit: int) -> None:
    for unbounded in (partial(load_json_arguments, max_bytes=limit), partial(_limited_server, max_body_bytes=limit)):
        with pytest.raises(ValueError, match="at least 1"):
            _ = unbounded()


@pytest.mark.parametrize(
    ("name", "arguments", "error", "code"),
    [
        ("mutate_after_return", {}, ValidationError, -32602),
        ("absent_tool", {}, KeyError, -32602),
        ("mutate_after_return", {"valid": "secret"}, KeyError, -32603),
        ("run_sync", {"act": _probe, "ctx": {"caller_tenant": "tenant-b"}}, TypeError, -32603),
    ],
)
def test_rejected_calls(name: str, arguments: dict[str, object], error: type[Exception], code: int) -> None:
    with pytest.raises(error):
        _ = _DISPATCHER.invoke_sync(name, context=_CTX, arguments=arguments)
    with pytest.raises(error):
        _ = asyncio.run(_DISPATCHER.invoke_async(name, context=_CTX, arguments=arguments))
    printed, command_error = _run_cu_tools("call", name, arguments=arguments)
    with _single_lookup():
        response = json.dumps(_SERVER.handle_message(_message(name, arguments)))
    assert f'"id": 7, "error": {{"code": {code}, ' in response and "secret" not in response
    assert (printed, bool(command_error), _calls) == ("", True, [])


def test_tool_outcome_is_a_strict_frozen_model() -> None:
    cyclic: dict[str, object] = {"ok": True}
    cyclic["self"] = [cyclic]
    loop: list[object] = []
    loop.append(loop)
    for envelope in (cyclic, {"ok": True, "loop": loop}):
        with pytest.raises(ValidationError, match="reference cycle"):
            _ = ToolOutcome.from_envelope(envelope)
    repeated_ok = _lying(UserDict, items=Mock(return_value=[("ok", True)] * 2))()
    texts = ("{", "[1]", "{}", '{"ok": 1}', '{"ok": true, "x": NaN}', '"\ud800"')
    for invalid in (*_MALFORMED, repeated_ok, *texts):
        with _no_finalizers_at_recursion_limit(invalid), pytest.raises(ValidationError):
            _ = ToolOutcome.model_validate({"json_text": invalid})
    with pytest.raises(ValidationError, match="unique plain strings"):
        _ = ToolOutcome.model_validate({"json_text": {_EqSubStr("ok"): True}})
    with pytest.raises(ValidationError, match="extra"):
        _ = ToolOutcome.model_validate({"json_text": '{"ok": true}', "ok": True})
    assert ToolOutcome.from_envelope(MappingProxyType({"ok": True})).ok
    rows: list[object] = [1]
    source: dict[str, object] = {"ok": False, "rows": rows}
    outcome = ToolOutcome.from_envelope(source)
    assert outcome == ToolOutcome.model_validate({"json_text": _EvilStr('{"ok":true, "ok":false,"rows":[1]}')})
    for name, value in (("ok", True), ("json_text", '{"ok": true}')):
        with pytest.raises(ValidationError, match="frozen"):
            setattr(outcome, name, value)
    rows.append(2)
    source["ok"] = outcome.to_dict()["ok"] = True
    assert (outcome.ok, outcome.to_dict(), outcome.dump_json()) == (
        False,
        {"ok": False, "rows": [1]},
        outcome.json_text,
    )
