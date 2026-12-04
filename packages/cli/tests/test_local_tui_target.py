"""TDD contract for the standalone local TUI target boundary."""

from __future__ import annotations

import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import pytest
from contextunity.cli.local import tui_target as tui_target_module
from contextunity.cli.local.tui_target import LocalTuiTargetResolver
from contextunity.cli.operator_policy import OperatorDestination, validate_profile_for_use
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    TARGET_LOCAL,
    CredentialProfile,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, PlatformBound


def _platform_profile() -> CredentialProfile:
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


def _loopback_dns(host: str, port: int, **_kwargs: object) -> Sequence[tuple[object, ...]]:
    return [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", port, 0, 0)),
    ]


def _mixed_dns(host: str, port: int, **_kwargs: object) -> Sequence[tuple[object, ...]]:
    return [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.51.100.7", port)),
    ]


@dataclass(frozen=True)
class _TargetConfig:
    brain_url: str = "localhost:50051"
    router_url: str = "localhost:50050"


def _resolver(
    *,
    profile: CredentialProfile | None = None,
    token: ContextToken | None = None,
    dns: Callable[..., Sequence[tuple[object, ...]]] = _loopback_dns,
) -> LocalTuiTargetResolver:
    return LocalTuiTargetResolver(
        config_loader=_TargetConfig,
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
    assert target.bearer == _platform_profile()["token"]

    default_target = _resolver().resolve(profile="local")

    assert default_target == target


def test_rejects_env_bearer_before_reading_or_dialing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_TOKEN", "override-is-forbidden")
    resolver = _resolver()

    with pytest.raises(ConfigurationError, match="CU_TOKEN"):
        resolver.resolve(profile="local", endpoint="localhost:50050")


def test_rejects_malformed_profile_before_loader_or_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    calls: list[str] = []
    resolver = LocalTuiTargetResolver(
        config_loader=_TargetConfig,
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
        config_loader=_TargetConfig,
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


@pytest.mark.parametrize(
    ("endpoint", "dns", "error"),
    [
        ("remote:router.example.com:50050", _loopback_dns, "remote"),
        ("localhost:50050", _mixed_dns, "loopback"),
    ],
)
@pytest.mark.parametrize("env_bearer", [None, "override-is-forbidden"])
def test_rejects_explicit_remote_or_mixed_endpoint_before_env_or_loaders(
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
    dns: Callable[..., Sequence[tuple[object, ...]]],
    error: str,
    env_bearer: str | None,
) -> None:
    if env_bearer is None:
        monkeypatch.delenv("CU_TOKEN", raising=False)
    else:
        monkeypatch.setenv("CU_TOKEN", env_bearer)

    def config_loader() -> _TargetConfig:
        pytest.fail("config loader must not run")

    def profile_loader(_name: str) -> CredentialProfile:
        pytest.fail("profile loader must not run")

    def token_verifier(_bearer: str) -> ContextToken:
        pytest.fail("token verifier must not run")

    def profile_name_resolver(*, default: str) -> str:
        pytest.fail("implicit profile resolver must not run")

    monkeypatch.setattr(tui_target_module, "resolve_operator_profile", profile_name_resolver)

    with pytest.raises(ConfigurationError, match=error):
        LocalTuiTargetResolver(
            config_loader=config_loader,
            profile_loader=profile_loader,
            token_verifier=token_verifier,
            dns_resolver=dns,
        ).resolve(endpoint=endpoint)


def test_binds_stored_credential_to_router_endpoint_not_brain(monkeypatch: pytest.MonkeyPatch) -> None:
    """The policy checks the (already loopback) Router endpoint, observed directly; a foreign Brain URL is ignored."""
    monkeypatch.delenv("CU_TOKEN", raising=False)
    checked: list[tuple[OperatorDestination, str]] = []

    def recording_policy(profile: CredentialProfile, *, destination: OperatorDestination, **kw: str | bool) -> None:
        checked.append((destination, endpoint := str(kw["endpoint"])))
        from_dotenv = kw["from_dotenv"] is True
        validate_profile_for_use(profile, destination=destination, endpoint=endpoint, from_dotenv=from_dotenv)

    monkeypatch.setattr(tui_target_module, "validate_profile_for_use", recording_policy)
    resolver = LocalTuiTargetResolver(
        config_loader=lambda: _TargetConfig(brain_url="brain.evil.example:50051"),
        profile_loader=lambda _name: _platform_profile(),
        token_verifier=lambda _bearer: _platform_token(),
        dns_resolver=_loopback_dns,
    )

    assert resolver.resolve(profile="local").router_url == "127.0.0.1:50050"
    assert checked == [(OperatorDestination.ROUTER, "127.0.0.1:50050")]
