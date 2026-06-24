"""Tests for TUI project introspection helpers."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from contextunity.cli.tui import projects
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

if TYPE_CHECKING:
    from collections.abc import Iterable


def test_tui_introspection_uses_admin_visibility_scope(monkeypatch) -> None:
    calls: dict[str, object] = {}

    def fake_get_core_config() -> SimpleNamespace:
        return SimpleNamespace(router_url="localhost:50050")

    def fake_mint_service_token(
        token_id: str,
        *,
        permissions: Iterable[str],
        allowed_tenants: Iterable[str],
        ttl_s: float,
    ) -> ContextToken:
        calls["token_id"] = token_id
        calls["permissions"] = tuple(permissions)
        calls["allowed_tenants"] = tuple(allowed_tenants)
        calls["ttl_s"] = ttl_s
        return ContextToken(
            token_id=token_id,
            permissions=tuple(permissions),
            allowed_tenants=tuple(allowed_tenants),
            exp_unix=9999999999,
        )

    def fake_fetch_introspection_registrations(
        *,
        router_url: str,
        token: ContextToken,
        timeout_s: float,
    ) -> list[projects.IntrospectionProjectWire]:
        calls["router_url"] = router_url
        calls["token_permissions"] = token.permissions
        calls["timeout_s"] = timeout_s
        return [{"project_id": "demo"}]

    monkeypatch.setattr(projects, "get_core_config", fake_get_core_config)
    monkeypatch.setattr(projects, "mint_service_token", fake_mint_service_token)
    monkeypatch.setattr(
        projects,
        "fetch_introspection_registrations",
        fake_fetch_introspection_registrations,
    )

    registrations = projects.introspect_registrations()

    assert registrations == [{"project_id": "demo"}]
    assert calls["permissions"] == (Permissions.ROUTER_INTROSPECT, Permissions.ADMIN_ALL)
    assert calls["token_permissions"] == (Permissions.ROUTER_INTROSPECT, Permissions.ADMIN_ALL)
    assert calls["allowed_tenants"] == ("*",)
