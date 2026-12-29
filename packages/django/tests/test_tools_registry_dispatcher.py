"""Seam tests for contextunity.django.tools ToolRegistry and ToolDispatcher."""

from __future__ import annotations

from typing import Literal

import pytest
from contextunity.core.narrowing import object_attr
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.sdk.tools import ToolRegistry as GlobalBiDiToolRegistry
from contextunity.core.types import is_object_dict
from contextunity.django.tools import ToolDispatcher, ToolRegistry, ToolSpec, bind_input
from django.conf import settings as django_settings
from django.test import override_settings
from pydantic import BaseModel, ConfigDict, Field, ValidationError

if not django_settings.configured:
    django_settings.configure()


class _OrderLookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    order_id: str = Field(min_length=1)
    include_items: bool = False


class _P308PrimaryToolkit(FederatedToolkit):
    @tool("p308_order_lookup")
    @bind_input(_OrderLookupInput)
    def order_lookup(
        self,
        *,
        order_id: str,
        include_items: bool = False,
        ctx: FederatedToolCallContext | None = None,
    ) -> dict[str, object]:
        """Look up one order.

        Returns a structured envelope for the caller tenant.
        """
        return {
            "ok": True,
            "order_id": order_id,
            "include_items": include_items,
            "tenant": self.ctx.caller_tenant if self.ctx is not None else "",
        }

    @tool("p308_search_items")
    async def search_items(
        self,
        query: str,
        mode: Literal["exact", "fuzzy"] = "exact",
        limit: int = 10,
        tags: list[str] | None = None,
        filters: dict[str, int] | None = None,
        *,
        ctx: FederatedToolCallContext | None = None,
    ) -> dict[str, object]:
        """Search catalog items asynchronously."""
        return {
            "ok": True,
            "query": query,
            "mode": mode,
            "limit": limit,
            "tags": tags or [],
            "filters": filters or {},
            "request_id": self.ctx.request_id if isinstance(self.ctx, FederatedToolCallContext) else "",
        }


class _P308SecondaryToolkit(FederatedToolkit):
    @tool("p308_bad_return")
    def bad_return(self, *, ctx: FederatedToolCallContext | None = None) -> object:
        """Return a non-dict payload to verify fail-closed dispatch."""
        _ = ctx
        return "not-a-dict"


class _P308DuplicateToolkit(FederatedToolkit):
    @tool("p308_order_lookup")
    def duplicate_lookup(self) -> dict[str, object]:
        return {"ok": False}


def _ctx(tool_name: str = "p308_order_lookup") -> FederatedToolCallContext:
    return FederatedToolCallContext(
        project_id="proj-p308",
        tool_name=tool_name,
        request_id="req-1",
        caller_tenant="tenant-a",
        user_id="user-1",
    )


def _registry() -> ToolRegistry:
    return ToolRegistry([_P308PrimaryToolkit, _P308SecondaryToolkit])


def _global_tools_snapshot() -> dict[str, object]:
    raw = object_attr(GlobalBiDiToolRegistry, "_tools")
    assert is_object_dict(raw)
    return dict(raw)


def test_list_specs_derives_pydantic_and_signature_schemas() -> None:
    before_global = _global_tools_snapshot()
    registry = _registry()
    assert _global_tools_snapshot() == before_global

    specs = registry.list_specs()
    assert [spec.name for spec in specs] == ["p308_bad_return", "p308_order_lookup", "p308_search_items"]
    assert all(isinstance(spec, ToolSpec) for spec in specs)

    order_spec = registry.get_spec("p308_order_lookup")
    assert order_spec.toolkit == "_P308PrimaryToolkit"
    assert order_spec.summary == "Look up one order."
    assert "structured envelope" in order_spec.description
    assert order_spec.parameters == ("order_id", "include_items")
    assert order_spec.input_schema["type"] == "object"
    assert order_spec.input_schema["required"] == ["order_id"]

    search_spec = registry.get_spec("p308_search_items")
    assert search_spec.toolkit == "_P308PrimaryToolkit"
    assert search_spec.summary == "Search catalog items asynchronously."
    assert search_spec.parameters == ("query", "mode", "limit", "tags", "filters")
    props = search_spec.input_schema["properties"]
    assert isinstance(props, dict)
    assert props["query"] == {"type": "string"}
    assert props["mode"] == {"enum": ["exact", "fuzzy"]}
    assert props["limit"] == {"type": "integer"}
    assert props["tags"] == {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}]}
    assert props["filters"] == {
        "anyOf": [{"type": "object", "additionalProperties": {"type": "integer"}}, {"type": "null"}]
    }
    assert search_spec.input_schema["required"] == ["query"]
    assert len(registry.list_specs(toolkit="_p308secondarytoolkit")) == 1
    assert "p308_order_lookup" in registry
    assert len(registry) == 3


def test_duplicate_tool_name_fails_closed() -> None:
    with pytest.raises(ValueError, match="Duplicate tool name 'p308_order_lookup'"):
        ToolRegistry([_P308PrimaryToolkit, _P308DuplicateToolkit])


@pytest.mark.parametrize(
    ("toolkits", "excluded", "expected_names"),
    [
        (
            [f"{__name__}._P308PrimaryToolkit", f"{__name__}._P308SecondaryToolkit"],
            [],
            ["p308_bad_return", "p308_order_lookup", "p308_search_items"],
        ),
        (
            [f"{__name__}._P308PrimaryToolkit", f"{__name__}._P308SecondaryToolkit"],
            ["_P308SecondaryToolkit"],
            ["p308_order_lookup", "p308_search_items"],
        ),
        (
            [f"{__name__}._P308PrimaryToolkit", f"{__name__}._P308SecondaryToolkit"],
            [f"{__name__}._P308PrimaryToolkit"],
            ["p308_bad_return"],
        ),
    ],
)
def test_from_django_settings_respects_exclusions(
    toolkits: list[str],
    excluded: list[str],
    expected_names: list[str],
) -> None:
    with override_settings(CONTEXTUNITY_TOOLKITS=toolkits, CONTEXTUNITY_EXCLUDED_TOOLKITS=excluded):
        registry = ToolRegistry.from_django_settings()
    assert [spec.name for spec in registry.list_specs()] == expected_names


@pytest.mark.parametrize(
    "toolkits",
    [
        ["not_a_dotted_path"],
        ["no_such_module_p308.FakeToolkit"],
        [f"{__name__}.MissingToolkit"],
        [f"{__name__}._OrderLookupInput"],
        "not-a-list",
    ],
)
def test_from_django_settings_invalid_paths_fail_closed(toolkits: object) -> None:
    with override_settings(CONTEXTUNITY_TOOLKITS=toolkits, CONTEXTUNITY_EXCLUDED_TOOLKITS=()):
        with pytest.raises(ValueError):
            ToolRegistry.from_django_settings()


def test_dispatcher_sync_and_errors() -> None:
    dispatcher = ToolDispatcher(_registry())

    sync_res = dispatcher.invoke_sync(
        "p308_order_lookup",
        context=_ctx("p308_order_lookup"),
        arguments={"order_id": "ORD-1", "include_items": True},
    )
    assert sync_res == {"ok": True, "order_id": "ORD-1", "include_items": True, "tenant": "tenant-a"}

    sync_async_tool = dispatcher.invoke_sync(
        "p308_search_items",
        context=_ctx("p308_search_items"),
        arguments={"query": "boots"},
    )
    assert sync_async_tool["ok"] is True
    assert sync_async_tool["query"] == "boots"

    with pytest.raises(KeyError, match="Unknown tool"):
        dispatcher.invoke_sync("missing_tool", context=_ctx("missing_tool"))
    with pytest.raises(TypeError, match="expected dict\\[str, object\\]"):
        dispatcher.invoke_sync("p308_bad_return", context=_ctx("p308_bad_return"))


@pytest.mark.asyncio
async def test_dispatcher_async_and_validation_error() -> None:
    dispatcher = ToolDispatcher(_registry())

    async_res = await dispatcher.invoke_async(
        "p308_search_items",
        context=_ctx("p308_search_items"),
        arguments={"query": "jacket", "mode": "fuzzy", "limit": 5},
    )
    assert async_res == {
        "ok": True,
        "query": "jacket",
        "mode": "fuzzy",
        "limit": 5,
        "tags": [],
        "filters": {},
        "request_id": "req-1",
    }

    async_sync_tool = await dispatcher.invoke_async(
        "p308_order_lookup",
        context=_ctx("p308_order_lookup"),
        arguments={"order_id": "ORD-2"},
    )
    assert async_sync_tool == {"ok": True, "order_id": "ORD-2", "include_items": False, "tenant": "tenant-a"}

    with pytest.raises(ValidationError):
        await dispatcher.invoke_async(
            "p308_order_lookup",
            context=_ctx("p308_order_lookup"),
            arguments={"order_id": ""},
        )
