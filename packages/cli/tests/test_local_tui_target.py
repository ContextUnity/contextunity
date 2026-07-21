"""TDD contract for the standalone local TUI target boundary."""

from __future__ import annotations

import socket
from types import SimpleNamespace
from typing import Any

import pytest
from contextunity.cli.local.tui_target import LocalTuiTargetResolver
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_credentials import KIND_LOCAL_PLATFORM_ADMIN, TARGET_LOCAL
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, PlatformBound


def _platform_profile() -> dict[str, Any]:
    return {
        "token": "stored-bearer",
        "kind": KIND_LOCAL_PLATFORM_ADMIN,
        "target": TARGET_LOCAL,
        "binding": "platform",
        "exp_unix": 9_999_999_999.0,
        "minted_at": "2026-07-20T00:00:00Z",
        "brain_url": "localhost:50051",
    }


def _platform_token(*, include_introspect: bool = True) -> ContextToken:
    permissions = [Permissions.ADMIN_ALL]
    if include_introspect:
        permissions.append(Permissions.ROUTER_INTROSPECT)
    return ContextToken(
        token_id="local-operator",
        project_binding=PlatformBound(),
        permissions=tuple(permissions),
        exp_unix=9_999_999_999.0,
    )


def _loopback_dns(host: str, port: int, **_kwargs: object) -> list[tuple[object, ...]]:
    return [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", port, 0, 0)),
    ]


def _resolver(
    *,
    profile: dict[str, Any] | None = None,
    token: ContextToken | None = None,
    dns: object = _loopback_dns,
) -> LocalTuiTargetResolver:
    return LocalTuiTargetResolver(
        config_loader=lambda: SimpleNamespace(brain_url="localhost:50051", router_url="localhost:50050"),
        profile_loader=lambda _name: profile if profile is not None else _platform_profile(),
        token_verifier=lambda _bearer: token if token is not None else _platform_token(),
        dns_resolver=dns,
    )


def test_resolves_one_verified_platform_profile_to_loopback_target(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)

    target = _resolver().resolve(profile="local", endpoint="localhost:50050")

    assert target.profile == "local"
    assert target.router_url == "127.0.0.1:50050"
    assert target.token == _platform_token()


def test_rejects_env_bearer_before_reading_or_dialing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_TOKEN", "override-is-forbidden")
    resolver = _resolver()

    with pytest.raises(ConfigurationError, match="CU_TOKEN"):
        resolver.resolve(profile="local", endpoint="localhost:50050")


def test_rejects_malformed_profile_before_loader_or_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    calls: list[str] = []
    resolver = LocalTuiTargetResolver(
        config_loader=lambda: SimpleNamespace(brain_url="localhost:50051", router_url="localhost:50050"),
        profile_loader=lambda name: calls.append(name) or _platform_profile(),
        token_verifier=lambda _bearer: _platform_token(),
        dns_resolver=_loopback_dns,
    )

    with pytest.raises(ConfigurationError, match="profile"):
        resolver.resolve(profile="../not-local", endpoint="localhost:50050")

    assert calls == []


def test_rejects_tampered_stored_token_with_renewal_guidance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    resolver = LocalTuiTargetResolver(
        config_loader=lambda: SimpleNamespace(brain_url="localhost:50051", router_url="localhost:50050"),
        profile_loader=lambda _name: _platform_profile(),
        token_verifier=lambda _bearer: (_ for _ in ()).throw(SecurityError("tampered token")),
        dns_resolver=_loopback_dns,
    )

    with pytest.raises(ConfigurationError, match="local auth login --profile local"):
        resolver.resolve(profile="local", endpoint="localhost:50050")


def test_rejects_scoped_or_legacy_permission_profile_before_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    resolver = _resolver(token=_platform_token(include_introspect=False))

    with pytest.raises(ConfigurationError, match="local auth login --profile local"):
        resolver.resolve(profile="local", endpoint="localhost:50050")


def test_rejects_remote_or_mixed_dns_endpoint_before_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)

    with pytest.raises(ConfigurationError, match="remote"):
        _resolver().resolve(profile="local", endpoint="remote:router.example.com:50050")

    def mixed_dns(host: str, port: int, **_kwargs: object) -> list[tuple[object, ...]]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.51.100.7", port)),
        ]

    with pytest.raises(ConfigurationError, match="loopback"):
        _resolver(dns=mixed_dns).resolve(profile="local", endpoint="localhost:50050")
