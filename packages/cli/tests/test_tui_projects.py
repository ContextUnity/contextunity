"""Tests for read-only TUI project introspection helpers."""

from __future__ import annotations

import pytest
from contextunity.cli.local.tui_target import LocalTuiTarget
from contextunity.cli.tui import projects
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, PlatformBound


def _target() -> LocalTuiTarget:
    return LocalTuiTarget(
        profile="local",
        router_url="localhost:50050",
        bearer="stored.local.bearer",
        token=ContextToken(
            token_id="stored-local-operator",
            project_binding=PlatformBound(),
            permissions=(Permissions.ADMIN_ALL, Permissions.ROUTER_INTROSPECT),
            exp_unix=9_999_999_999.0,
        ),
    )


def test_tui_introspection_uses_resolved_profile_target(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: dict[str, object] = {}

    def fake_fetch_introspection_registrations(
        *,
        router_url: str,
        token: str,
        timeout_s: float,
    ) -> list[projects.IntrospectionProjectWire]:
        calls["router_url"] = router_url
        calls["token"] = token
        calls["timeout_s"] = timeout_s
        return [{"project_id": "demo"}]

    monkeypatch.setattr(
        projects,
        "fetch_introspection_registrations",
        fake_fetch_introspection_registrations,
    )

    target = _target()
    registrations = projects.introspect_registrations(target)

    assert registrations == [{"project_id": "demo"}]
    assert calls == {
        "router_url": "localhost:50050",
        "token": "stored.local.bearer",
        "timeout_s": 3,
    }
