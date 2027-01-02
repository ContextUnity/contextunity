"""Async-safe dispatch and strict ``ToolOutcome`` matrices across ToolDispatcher, cu_tools, and MCP."""

from __future__ import annotations

import asyncio
import io
import json
import threading
from collections import UserDict
from collections.abc import Awaitable, Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from functools import reduce
from types import MappingProxyType
from typing import TypeGuard
from unittest.mock import Mock, patch

import httpx
import pytest
from asgiref.typing import ASGIReceiveEvent, ASGISendEvent, HTTPScope
from contextunity.core.narrowing import await_object, object_attr
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.types import is_object_dict
from contextunity.django.management.commands.cu_tools import Command
from contextunity.django.tools import ToolDispatcher, ToolRegistry, bind_input
from contextunity.django.tools.dispatcher import ToolOutcome
from contextunity.django.tools.mcp_server import McpJsonRpcServer
from django.conf import settings as django_settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.utils import ConnectionHandler
from django.test import override_settings
from django.utils.asyncio import async_unsafe
from pydantic import BaseModel, ValidationError

if not django_settings.configured:
    django_settings.configure(SECRET_KEY="test-secret-key", INSTALLED_APPS=["contextunity.django"])

type _Act = Callable[[object, FederatedToolCallContext], object]
_CTX = FederatedToolCallContext(project_id="p", tool_name="t", request_id="r", caller_tenant="a", user_id="u")
_REFUSED_CTX = replace(_CTX)
_calls: list[tuple[object, bool]] = []  # the toolkit of each finished body, and whether it kept its own ctx


class _WireInput(BaseModel):
    valid: bool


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


_REGISTRY = ToolRegistry([DispatchToolkit, GuardedToolkit])
_DISPATCHER, _SERVER = ToolDispatcher(_REGISTRY), McpJsonRpcServer(_REGISTRY, tenant="tenant-a", user_id="user-1")
_INTERNAL_ERROR = {"jsonrpc": "2.0", "id": 7, "error": {"code": -32603, "message": "Internal error: tool call failed."}}


@pytest.fixture(autouse=True)
def clean_probes() -> Generator[None]:
    _calls.clear()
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
_MALFORMED: list[object] = [
    *({"ok": value} for value in ("false", 1, 0, None)),
    *({"ok": True, "v": value} for value in ({1, 2}, (1, 2), float("nan"), float("inf"), {1: "a"}, "\ud800")),
    *(
        {"ok": True, "v": value}
        for value in (MappingProxyType({"a": 1}), _EvilFloat("nan"), _LyingList([float("nan")]))
    ),
    {"ok": True, "nested": _NestedHiddenBadKeyDict({1: "x"})},
    {"ok": True, "deep": reduce(lambda inner, _: [inner], range(256), list[object]())},
    *({"ok": False, key: True} for key in (b"ok", _SubStr("ok"), 1)),
    *({key: True} for key in ("rows", _EqSubStr("ok"))),
    _lying(dict, get=Mock(return_value=True))(ok="false"),
    _TopLyingLookupDict({"ok": "false"}),
]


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
        return raw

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


def _is_http_scope(scope: object) -> TypeGuard[HTTPScope]:
    return is_object_dict(scope) and scope["type"] == "http"


@pytest.mark.parametrize("valid", [True, False])
async def test_transports_send_identical_strict_json(valid: bool) -> None:
    headers = [(b"host", b"127.0.0.1"), (b"content-type", b"application/json")]
    scope: object = {"type": "http", "method": "POST", "path": "/mcp", "headers": headers, "client": ("127.0.0.1", 1)}
    assert _is_http_scope(scope)
    content = [{"type": "text", "text": '{"ok": true, "items": [1]}'}]
    result = {"content": content, "structuredContent": {"ok": True, "items": [1]}, "isError": False}
    wire = json.dumps({"jsonrpc": "2.0", "id": 7, "result": result} if valid else _INTERNAL_ERROR)
    message, stdout = _message("mutate_after_return", {"valid": valid}), io.StringIO()
    await asyncio.to_thread(_SERVER.serve_stdio, io.StringIO(json.dumps(message)), stdout)
    httpd = _SERVER.make_http_server(port=0, require_auth=False)
    received, sent = asyncio.Queue[ASGIReceiveEvent](), asyncio.Queue[ASGISendEvent]()
    received.put_nowait({"type": "http.request", "body": json.dumps(message).encode(), "more_body": False})
    with override_settings(ALLOWED_HOSTS=[]), httpd, ThreadPoolExecutor(1) as pool:
        _ = pool.submit(httpd.handle_request)
        url = f"http://127.0.0.1:{httpd.server_port}/mcp"
        posted = await asyncio.to_thread(httpx.post, url, json=message, trust_env=False)
        await _SERVER.as_asgi_app(require_auth=False)(scope, received.get, sent.put)
    start, end = sent.get_nowait(), sent.get_nowait()
    assert start["type"] == "http.response.start" and end["type"] == "http.response.body"
    assert (start["status"], end["body"].decode()) == (posted.status_code, posted.text) == (200, wire)
    assert stdout.getvalue() == wire + "\n"


@pytest.mark.parametrize(
    ("name", "arguments", "error", "code"),
    [
        ("mutate_after_return", {}, ValidationError, -32602),
        ("absent_tool", {}, KeyError, -32602),
        ("run_sync", {"act": _probe, "ctx": {"caller_tenant": "tenant-b"}}, TypeError, -32603),
    ],
)
def test_rejected_calls(name: str, arguments: dict[str, object], error: type[Exception], code: int) -> None:
    with pytest.raises(error):
        _ = _DISPATCHER.invoke_sync(name, context=_CTX, arguments=arguments)
    printed, command_error = _run_cu_tools("call", name, arguments=arguments)
    assert f'"id": 7, "error": {{"code": {code}, ' in json.dumps(_SERVER.handle_message(_message(name, arguments)))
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
        with pytest.raises(ValidationError):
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
