"""Public-seam tests for ``contextunity.core.sdk.tools``.

Covers ``@federated_tool`` registration, ``ToolRegistry`` handler/execute
dispatch, argument filtering, ctx injection, result normalization, custom
``BaseTool`` registration, and fail-closed unknown/duplicate/empty paths.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest
from contextunity.core.exceptions import ConfigurationError, ContextUnityError
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.tools import BaseTool, FunctionTool, ToolRegistry, federated_tool
from contextunity.core.sdk.types import ToolHandler, ToolResult
from contextunity.core.types import ContextUnitPayload

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_registry() -> Iterator[None]:
    ToolRegistry.clear()
    yield
    ToolRegistry.clear()


def _make_ctx(tool_name: str = "test_tool") -> FederatedToolCallContext:
    return FederatedToolCallContext(
        project_id="test-project",
        tool_name=tool_name,
        request_id="req-001",
        caller_tenant="test-tenant",
        user_id="user-1",
    )


def _require_handler() -> ToolHandler:
    handler = ToolRegistry.build_handler()
    assert handler is not None
    return handler


def _empty_tool(*args: object, **kwargs: object) -> object:
    _ = (args, kwargs)
    return {}


class EchoBaseTool(BaseTool):
    """Minimal public ``BaseTool`` used to exercise ``ToolRegistry.register``."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def execute(
        self,
        args: ContextUnitPayload,
        auth_ctx: FederatedToolCallContext,
    ) -> ToolResult:
        _ = auth_ctx
        return {"echo": args.get("value")}


def needed_only_tool(*, needed: str) -> object:
    """Public callable with the real signature used for argument filtering."""

    return {"needed": needed}


async def async_needed_only_tool(*, needed: str) -> object:
    """Async public callable with the real signature used for argument filtering."""

    return {"needed": needed}


class TestFederatedToolDecorator:
    def test_duplicate_name_raises(self) -> None:
        registered = federated_tool("same_name")(_empty_tool)
        assert registered is _empty_tool
        assert ToolRegistry.tool_names() == ["same_name"]
        with pytest.raises(ConfigurationError, match="already registered"):
            federated_tool("same_name")(_empty_tool)
        assert _empty_tool() == {}


class TestToolRegistryHandler:
    def test_build_handler_empty_registry(self) -> None:
        assert ToolRegistry.build_handler() is None

    @pytest.mark.parametrize("kind", ("sync", "async"))
    def test_tool_dispatch(self, kind: str) -> None:
        if kind == "sync":

            def add_numbers(*args: object, **kwargs: object) -> object:
                _ = args
                left = kwargs["a"]
                right = kwargs["b"]
                assert isinstance(left, int) and isinstance(right, int)
                return {"sum": left + right}

            federated_tool("add_numbers")(add_numbers)
            result = _require_handler()("add_numbers", {"a": 3, "b": 7}, _make_ctx("add_numbers"))
            assert result == {"sum": 10}
            return

        async def async_greet(*args: object, **kwargs: object) -> object:
            _ = args
            await asyncio.sleep(0)
            name = kwargs["name"]
            assert isinstance(name, str)
            return {"greeting": f"Hello, {name}!"}

        federated_tool("async_greet")(async_greet)
        result = _require_handler()("async_greet", {"name": "World"}, _make_ctx("async_greet"))
        assert result == {"greeting": "Hello, World!"}

    def test_unknown_tool_raises(self) -> None:
        federated_tool("known_tool")(_empty_tool)
        with pytest.raises(ContextUnityError, match="Unknown federated tool.*'unknown_tool'"):
            _require_handler()("unknown_tool", {}, _make_ctx("unknown_tool"))

    def test_ctx_injection(self) -> None:
        def with_ctx(*args: object, ctx: object | None = None, **kwargs: object) -> object:
            _ = args
            data = kwargs["data"]
            assert isinstance(data, str)
            assert isinstance(ctx, FederatedToolCallContext)
            return {"data": data, "tenant": ctx.caller_tenant, "user": ctx.user_id or ""}

        federated_tool("with_ctx")(with_ctx)
        result = _require_handler()("with_ctx", {"data": "test"}, _make_ctx("with_ctx"))
        assert result == {"data": "test", "tenant": "test-tenant", "user": "user-1"}

    def test_extra_args_ignored(self) -> None:
        ToolRegistry.register(FunctionTool("selective", needed_only_tool))
        result = _require_handler()(
            "selective",
            {"needed": "yes", "extra": "ignored"},
            _make_ctx("selective"),
        )
        assert result == {"needed": "yes"}

    def test_async_extra_args_ignored(self) -> None:
        ToolRegistry.register(FunctionTool("async_selective", async_needed_only_tool))
        result = _require_handler()(
            "async_selective",
            {"needed": "yes", "extra": "ignored"},
            _make_ctx("async_selective"),
        )
        assert result == {"needed": "yes"}

    def test_kwargs_tool_receives_all(self) -> None:
        def with_kwargs(*args: object, **kwargs: object) -> object:
            _ = args
            return {"received": sorted(str(key) for key in kwargs)}

        federated_tool("with_kwargs")(with_kwargs)
        result = _require_handler()("with_kwargs", {"a": 1, "b": 2, "c": 3}, _make_ctx("with_kwargs"))
        assert result == {"received": ["a", "b", "c"]}

    def test_multiple_tools_dispatch(self) -> None:
        def tool_a(*args: object, **kwargs: object) -> object:
            _ = (args, kwargs)
            return {"tool": "a"}

        def tool_b(*args: object, **kwargs: object) -> object:
            _ = (args, kwargs)
            return {"tool": "b"}

        federated_tool("tool_a")(tool_a)
        federated_tool("tool_b")(tool_b)
        handler = _require_handler()
        assert handler("tool_a", {}, _make_ctx("tool_a")) == {"tool": "a"}
        assert handler("tool_b", {}, _make_ctx("tool_b")) == {"tool": "b"}

    def test_handler_normalizes_non_dict_result(self) -> None:
        def raw_list(*args: object, **kwargs: object) -> object:
            _ = (args, kwargs)
            return ["alpha", "beta"]

        federated_tool("raw_list")(raw_list)
        result = _require_handler()("raw_list", {}, _make_ctx("raw_list"))
        assert result == {"result": ["alpha", "beta"]}


class TestToolRegistryExecute:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ("sync", "async"))
    async def test_executes_tool_inside_event_loop(self, kind: str) -> None:
        if kind == "sync":

            def sync_tool(*args: object, ctx: object | None = None, **kwargs: object) -> object:
                _ = args
                value = kwargs["value"]
                assert isinstance(value, int)
                assert isinstance(ctx, FederatedToolCallContext)
                return {"value": value, "tenant": ctx.caller_tenant}

            federated_tool("sync_tool")(sync_tool)
            result = await ToolRegistry.execute("sync_tool", {"value": 3}, _make_ctx("sync_tool"))
            assert result == {"value": 3, "tenant": "test-tenant"}
            return

        async def async_tool(*args: object, **kwargs: object) -> object:
            _ = args
            await asyncio.sleep(0)
            value = kwargs["value"]
            assert isinstance(value, int)
            return {"value": value}

        federated_tool("async_tool")(async_tool)
        result = await ToolRegistry.execute("async_tool", {"value": 5}, _make_ctx("async_tool"))
        assert result == {"value": 5}

    @pytest.mark.asyncio
    async def test_execute_unknown_tool_raises(self) -> None:
        with pytest.raises(ContextUnityError, match="Unknown federated tool.*'missing_tool'"):
            await ToolRegistry.execute("missing_tool", {}, _make_ctx("missing_tool"))


class TestToolRegistryRegister:
    def test_registered_base_tool_dispatches_on_handler(self) -> None:
        ToolRegistry.register(EchoBaseTool("echo_base"))
        args: ContextUnitPayload = {"value": "ok"}
        ctx = _make_ctx("echo_base")
        assert _require_handler()("echo_base", args, ctx) == {"echo": "ok"}


class TestToolRegistryMeta:
    def test_clear(self) -> None:
        federated_tool("temp")(_empty_tool)
        assert ToolRegistry.has_tools()
        assert ToolRegistry.tool_names() == ["temp"]
        ToolRegistry.clear()
        assert not ToolRegistry.has_tools()
        assert ToolRegistry.tool_names() == []
        assert ToolRegistry.build_handler() is None
