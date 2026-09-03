"""Shared public-route fixtures for SecureTool execution wrapper tests."""

from __future__ import annotations

from collections.abc import Awaitable
from contextlib import contextmanager
from typing import Protocol

from contextunity.core.tokens import ContextToken
from contextunity.core.types import is_object_list
from pydantic import BaseModel

from contextunity.router.core.context import (
    get_current_access_token,
    reset_current_access_token,
    set_current_access_token,
)


class ExecutionInput(BaseModel):
    tenant_id: str = ""
    user_id: str = ""
    token_id: str = ""
    permissions: list[str] = []


class PublicTool(Protocol):
    def invoke(self, input: dict[str, object]) -> object: ...

    def ainvoke(self, input: dict[str, object]) -> Awaitable[object]: ...

    def run(self, tool_input: dict[str, object]) -> object: ...

    def arun(self, tool_input: dict[str, object]) -> Awaitable[object]: ...


def token(*, permissions: tuple[str, ...]) -> ContextToken:
    return ContextToken(
        token_id="parent-token",
        user_id="authoritative-user",
        permissions=permissions,
        allowed_tenants=("tenant-a", "tenant-b"),
    )


@contextmanager
def access(token_value: ContextToken):
    token_ref = set_current_access_token(token_value)
    try:
        yield
    finally:
        reset_current_access_token(token_ref)


def sync_invoke(tool: PublicTool, input: dict[str, object]) -> str:
    result = tool.invoke(input)
    if not isinstance(result, str):
        raise TypeError(f"Expected a string tool result, got {type(result).__name__}")
    return result


async def async_invoke(tool: PublicTool, input: dict[str, object]) -> str:
    result = await tool.ainvoke(input)
    if not isinstance(result, str):
        raise TypeError(f"Expected a string tool result, got {type(result).__name__}")
    return result


def sync_run(tool: PublicTool, input: dict[str, object]) -> str:
    result = tool.run(input)
    if not isinstance(result, str):
        raise TypeError(f"Expected a string tool result, got {type(result).__name__}")
    return result


async def async_run(tool: PublicTool, input: dict[str, object]) -> str:
    result = await tool.arun(input)
    if not isinstance(result, str):
        raise TypeError(f"Expected a string tool result, got {type(result).__name__}")
    return result


def observe_execution(
    *, tenant_id: str, user_id: str, token_id: str, permissions: list[str]
) -> str:
    token = get_current_access_token()
    if token is None:
        raise AssertionError("SecureTool implementation ran without an access token")
    return "|".join(
        (
            tenant_id,
            user_id,
            token_id,
            ",".join(permissions),
            ",".join(token.allowed_tenants),
            token.agent_id or "",
        )
    )


def string_argument(kwargs: dict[str, object], name: str) -> str:
    value = kwargs.get(name)
    return value if isinstance(value, str) else ""


def string_list_argument(kwargs: dict[str, object], name: str) -> list[str]:
    value = kwargs.get(name)
    if not is_object_list(value):
        return []
    return [item for item in value if isinstance(item, str)]


def execution_input() -> dict[str, object]:
    return {
        "tenant_id": "tenant-a",
        "user_id": "attacker",
        "token_id": "attacker-token",
        "permissions": ["attacker:all"],
    }


def assert_prepared_execution(result: str, tool_name: str) -> None:
    fields = result.split("|")
    assert fields[:4] == ["tenant-a", "authoritative-user", "parent-token", f"tool:{tool_name}"]
    assert fields[4:] == ["tenant-a", f"tool:{tool_name}:read"]
