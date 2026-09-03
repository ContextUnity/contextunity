from __future__ import annotations

import time
from collections.abc import Awaitable, Generator
from contextlib import contextmanager
from typing import Protocol

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken
from langchain_core.tools import BaseTool
from langchain_core.tools.base import ArgsSchema
from pydantic import BaseModel

from contextunity.router.core.context import (
    get_accumulated_provenance,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.modules.tools import deregister_tool, get_tool, register_tool
from contextunity.router.modules.tools.secure import SecureTool


def _token(
    permissions: tuple[str, ...],
    allowed_tenants: tuple[str, ...] = ("tenant-a",),
) -> ContextToken:
    return ContextToken(
        token_id="test-token",
        user_id="test-user",
        permissions=permissions,
        allowed_tenants=allowed_tenants,
        exp_unix=time.time() + 300,
    )


@contextmanager
def _access(token: ContextToken) -> Generator[None]:
    reference = set_current_access_token(token)
    try:
        yield
    finally:
        reset_current_access_token(reference)


class EchoInput(BaseModel):
    query: str = ""
    tenant_id: str = ""
    user_id: str = ""


class EchoTool(BaseTool):
    name: str = "raw_dummy"
    description: str = "Typed public-wrapper test tool"
    args_schema: ArgsSchema | None = EchoInput

    def _run(self, query: str = "", tenant_id: str = "", user_id: str = "") -> str:
        return f"{query}|{tenant_id}|{user_id}"

    async def _arun(self, query: str = "", tenant_id: str = "", user_id: str = "") -> str:
        return f"{query}|{tenant_id}|{user_id}"


class PublicTool(Protocol):
    def invoke(self, input: dict[str, str]) -> str: ...

    def ainvoke(self, input: dict[str, str]) -> Awaitable[str]: ...


def _invoke(tool: PublicTool, input: dict[str, str]) -> str:
    return tool.invoke(input)


async def _ainvoke(tool: PublicTool, input: dict[str, str]) -> str:
    return await tool.ainvoke(input)


def _secure(
    *, tenant: str = "", tags: list[str] | None = None, permission: str = "tool:raw_dummy"
) -> SecureTool:
    tool = EchoTool(tags=tags)
    return SecureTool.wrap(tool, permission=permission, tenant=tenant)


def test_wrap_defaults_are_fail_closed() -> None:
    secure = SecureTool.wrap(EchoTool())

    assert secure.required_permission == "tool:raw_dummy"
    assert secure.required_scope == "read"
    assert secure.skip_auth is False
    assert secure.effect_policy == "effectful"


def test_wrap_preserves_description() -> None:
    assert SecureTool.wrap(EchoTool()).description == "Typed public-wrapper test tool"


def test_wrap_preserves_explicit_security_binding() -> None:
    secure = SecureTool.wrap(
        EchoTool(),
        permission="tool:custom",
        tenant="tenant-a",
        allowed_tenants=("tenant-a", "tenant-b"),
    )

    assert secure.required_permission == "tool:custom"
    assert secure.bound_tenant == "tenant-a"
    assert secure.bound_allowed_tenants == ("tenant-a", "tenant-b")


def test_wrap_is_idempotent() -> None:
    secure = _secure()

    assert SecureTool.wrap(secure) is secure


@pytest.mark.parametrize(
    "permissions",
    [
        ("tool:raw_dummy",),
        ("tool:*",),
        ("admin:all",),
    ],
    ids=("exact", "wildcard", "admin"),
)
def test_invoke_authorizes_matching_permissions(permissions: tuple[str, ...]) -> None:
    with _access(_token(permissions)):
        assert _invoke(_secure(), {"query": "allowed"}) == "allowed|tenant-a|test-user"


def test_invoke_denies_wrong_permission_without_execution() -> None:
    with _access(_token(("tool:other",))):
        with pytest.raises(SecurityError, match="Permission denied"):
            _invoke(_secure(), {"query": "denied"})


def test_invoke_fails_closed_without_token() -> None:
    with pytest.raises(SecurityError, match="No access token"):
        _invoke(_secure(), {"query": "missing"})


@pytest.mark.asyncio
async def test_ainvoke_preserves_async_authorization() -> None:
    with _access(_token(("tool:raw_dummy",))):
        assert await _ainvoke(_secure(), {"query": "async"}) == "async|tenant-a|test-user"


@pytest.mark.asyncio
async def test_ainvoke_fails_closed_without_token() -> None:
    with pytest.raises(SecurityError, match="No access token"):
        await _ainvoke(_secure(), {"query": "missing"})


@pytest.mark.asyncio
async def test_ainvoke_denies_foreign_tenant() -> None:
    with _access(_token(("tool:raw_dummy",), ("tenant-b",))):
        with pytest.raises(SecurityError, match="Tenant isolation"):
            await _ainvoke(_secure(tenant="tenant-a"), {"query": "foreign"})


@pytest.mark.parametrize(
    ("allowed_tenants", "expected"),
    [
        (("tenant-a",), "same"),
        (("tenant-x", "tenant-a"), "intersection"),
    ],
    ids=("same-tenant", "intersecting-scope"),
)
def test_invoke_allows_bound_tenant_intersection(
    allowed_tenants: tuple[str, ...], expected: str
) -> None:
    with _access(_token(("tool:raw_dummy",), allowed_tenants)):
        payload = {"query": expected}
        if len(allowed_tenants) > 1:
            payload["tenant_id"] = "tenant-a"
        assert _invoke(_secure(tenant="tenant-a"), payload) == f"{expected}|tenant-a|test-user"


def test_invoke_denies_foreign_tenant() -> None:
    with _access(_token(("tool:raw_dummy",), ("tenant-b",))):
        with pytest.raises(SecurityError, match="Tenant isolation"):
            _invoke(_secure(tenant="tenant-a"), {"query": "foreign"})


def test_unbound_tool_does_not_attenuate_tenant() -> None:
    with _access(_token(("tool:raw_dummy",), ("another-project",))):
        assert _invoke(_secure(), {"query": "global"}) == "global|another-project|test-user"


def test_admin_overrides_foreign_tenant_binding() -> None:
    with _access(_token(("admin:all",), ("tenant-b",))):
        assert _invoke(_secure(tenant="tenant-a"), {"query": "admin"}) == "admin|tenant-b|test-user"


def test_mark_infra_bypasses_invalid_token_authorization() -> None:
    infra = SecureTool.mark_infra(_secure(tenant="tenant-a"))

    with _access(_token(("tool:other",), ("tenant-b",))):
        assert _invoke(infra, {"query": "infra"}) == "infra||"


def test_infra_named_tool_is_not_implicitly_exempt() -> None:
    named_infra = EchoTool(name="log_execution_trace")
    secure = SecureTool.wrap(named_infra)

    with _access(_token(("tool:other",))):
        with pytest.raises(SecurityError, match="Permission denied"):
            _invoke(secure, {"query": "spoof"})


def test_invoke_rejects_spoofed_tenant_argument() -> None:
    with _access(_token(("tool:raw_dummy",), ("tenant-a",))):
        with pytest.raises(SecurityError, match="outside token scope"):
            _invoke(_secure(), {"query": "spoof", "tenant_id": "tenant-b"})


def test_invoke_rejects_ambiguous_implicit_tenant() -> None:
    with _access(_token(("tool:raw_dummy",), ("tenant-a", "tenant-b"))):
        with pytest.raises(SecurityError, match="multiple allowed_tenants"):
            _invoke(_secure(), {"query": "ambiguous"})


def test_invoke_overwrites_user_from_token() -> None:
    with _access(_token(("tool:raw_dummy",))):
        assert (
            _invoke(_secure(), {"query": "identity", "user_id": "spoofed"})
            == "identity|tenant-a|test-user"
        )


@pytest.mark.parametrize(
    ("tags", "permission", "expected"),
    [
        (None, "tool:raw_dummy:read", "tool:raw_dummy:read"),
        (["federated"], "tool:raw_dummy:execute", "federated_tool:raw_dummy:execute"),
    ],
    ids=("standard", "federated"),
)
def test_invoke_records_provenance(tags: list[str] | None, permission: str, expected: str) -> None:
    accumulator = init_provenance_accumulator()
    try:
        with _access(_token(("tool:raw_dummy", permission))):
            _invoke(_secure(tags=tags), {"query": "provenance"})
        assert expected in get_accumulated_provenance()
    finally:
        reset_provenance_accumulator(accumulator)


@pytest.mark.parametrize(
    ("permission", "expected"),
    [
        ("shield:scan", "shield_tool:raw_dummy:read"),
    ],
    ids=("shield",),
)
def test_invoke_records_security_provenance_prefix(permission: str, expected: str) -> None:
    accumulator = init_provenance_accumulator()
    try:
        with _access(_token((permission, f"{permission}:read"))):
            _invoke(_secure(permission=permission), {"query": "provenance"})
        assert expected in get_accumulated_provenance()
    finally:
        reset_provenance_accumulator(accumulator)


def test_public_registry_lifecycle_wraps_and_deregisters() -> None:
    name = "router_security_lifecycle"
    raw = EchoTool(name=name)
    try:
        register_tool(raw, permission=f"tool:{name}")
        registered = get_tool(name)
        assert isinstance(registered, SecureTool)
        assert registered.required_permission == f"tool:{name}"
        assert registered.skip_auth is False
    finally:
        deregister_tool(name)


def test_public_registry_preserves_secure_instance() -> None:
    name = "router_security_secure"
    secure = SecureTool.wrap(EchoTool(name=name), permission=f"tool:{name}")
    try:
        register_tool(secure)
        assert get_tool(name) is secure
    finally:
        deregister_tool(name)


pytestmark = pytest.mark.ordinary
