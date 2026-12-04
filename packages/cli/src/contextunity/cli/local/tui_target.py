"""Strict local-only target resolution for the standalone TUI."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NoReturn, Protocol

from contextunity.cli.config import get_cli_config
from contextunity.cli.operator_policy import OperatorDestination, endpoint_from_dotenv, validate_profile_for_use
from contextunity.core.config import get_env, resolve_operator_profile
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    TARGET_LOCAL,
    CredentialProfile,
    credential_is_expired,
    credential_target,
    load_profile,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, PlatformBound


class _CliTargetConfig(Protocol):
    @property
    def router_url(self) -> str | None: ...


@dataclass(frozen=True)
class LocalTuiTarget:
    """One verified local operator credential, its stored signed bearer, and one Router target."""

    profile: str
    router_url: str
    token: ContextToken
    bearer: str


class LocalTuiTargetResolver:
    """Resolve exactly one stored local platform profile before any TUI RPC.

    This deliberately does not delegate to ``CLIClient`` or the local credential
    readiness gate: both are permitted to honor environment/remote overrides or
    mint credentials, which violates the standalone local TUI boundary.
    """

    def __init__(
        self,
        *,
        config_loader: Callable[[], _CliTargetConfig] = get_cli_config,
        profile_loader: Callable[[str], CredentialProfile | None] = load_profile,
        token_verifier: Callable[[str], ContextToken] | None = None,
        dns_resolver: Callable[..., Sequence[tuple[object, ...]]] = socket.getaddrinfo,
    ) -> None:
        if token_verifier is None:
            from contextunity.cli.auth import verify_stored_token

            token_verifier = verify_stored_token
        self._config_loader = config_loader
        self._profile_loader = profile_loader
        self._token_verifier = token_verifier
        self._dns_resolver = dns_resolver

    def resolve(self, *, profile: str | None = None, endpoint: str | None = None) -> LocalTuiTarget:
        """Return the one local target, or fail before any Router client exists."""
        router_url: str | None = None
        if endpoint is not None:
            router_url = self._resolve_loopback_endpoint(endpoint)

        if (get_env("CU_TOKEN") or "").strip():
            raise ConfigurationError(
                "CU_TOKEN is not accepted by `contextunity tui`; use a stored local profile.",
                code="CONFIGURATION_ERROR",
            )

        profile_name = profile or resolve_operator_profile(default="local")
        from contextunity.cli.local.systemd import validate_local_profile_name

        profile_name = validate_local_profile_name(profile_name)

        from_dotenv = False
        if router_url is None:
            configured = self._config_loader().router_url or "localhost:50050"
            from_dotenv = endpoint_from_dotenv(OperatorDestination.ROUTER, configured, explicit_endpoint=False)
            router_url = self._resolve_loopback_endpoint(configured)

        stored = self._profile_loader(profile_name)
        if stored is None:
            self._renewal_required(profile_name, "no stored credential exists")
        assert stored is not None

        self._validate_profile(profile_name, stored, router_url=router_url, from_dotenv=from_dotenv)

        try:
            token = self._token_verifier(stored["token"])
        except SecurityError:
            self._renewal_required(profile_name, "stored credential could not be verified")
        if token.is_expired() or credential_is_expired(stored):
            self._renewal_required(profile_name, "credential is expired")
        if not isinstance(token.project_binding, PlatformBound):
            self._renewal_required(profile_name, "credential is not platform-bound")
        if not token.has_permission(Permissions.ADMIN_ALL):
            self._renewal_required(profile_name, "credential lacks platform administrator visibility")
        if not token.has_permission(Permissions.ROUTER_INTROSPECT):
            self._renewal_required(profile_name, "credential lacks router:introspect")

        return LocalTuiTarget(profile=profile_name, router_url=router_url, token=token, bearer=stored["token"])

    def _validate_profile(
        self, profile_name: str, profile: CredentialProfile, *, router_url: str, from_dotenv: bool
    ) -> None:
        if profile["kind"] != KIND_LOCAL_PLATFORM_ADMIN:
            self._renewal_required(profile_name, "profile is not a local platform-admin credential")
        if credential_target(profile) != TARGET_LOCAL:
            self._renewal_required(profile_name, "profile is not bound to the local target")
        if profile.get("binding") != "platform":
            self._renewal_required(profile_name, "profile is not recorded as platform-bound")
        if profile.get("allowed_tenants"):
            self._renewal_required(profile_name, "profile is tenant-scoped")
        validate_profile_for_use(
            profile, destination=OperatorDestination.ROUTER, endpoint=router_url, from_dotenv=from_dotenv
        )

    def _resolve_loopback_endpoint(self, endpoint: str) -> str:
        raw = endpoint.strip()
        if raw != endpoint or not raw:
            raise ConfigurationError("Router endpoint must be a non-empty host:port.", code="CONFIGURATION_ERROR")
        if raw.startswith("remote:") or "://" in raw or "/" in raw:
            raise ConfigurationError(
                "remote Router endpoints are not accepted by `contextunity tui`.",
                code="CONFIGURATION_ERROR",
            )

        host, port = _parse_host_port(raw)
        try:
            answers = self._dns_resolver(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ConfigurationError(
                f"Router endpoint {raw!r} could not be resolved.", code="CONFIGURATION_ERROR"
            ) from exc
        if not answers:
            raise ConfigurationError(f"Router endpoint {raw!r} resolved to no addresses.", code="CONFIGURATION_ERROR")
        verified_addresses: list[str] = []
        for answer in answers:
            sockaddr = answer[4]
            if not isinstance(sockaddr, tuple) or not sockaddr or not isinstance(sockaddr[0], str):
                raise ConfigurationError("Router DNS returned an invalid address.", code="CONFIGURATION_ERROR")
            try:
                address = ipaddress.ip_address(sockaddr[0])
            except ValueError as exc:
                raise ConfigurationError("Router DNS returned a non-IP address.", code="CONFIGURATION_ERROR") from exc
            if not address.is_loopback:
                raise ConfigurationError(
                    "Every Router DNS answer must be loopback for `contextunity tui`.",
                    code="CONFIGURATION_ERROR",
                )
            verified_addresses.append(str(address))
        resolved = verified_addresses[0]
        return f"[{resolved}]:{port}" if ":" in resolved else f"{resolved}:{port}"

    @staticmethod
    def _renewal_required(profile_name: str, reason: str) -> NoReturn:
        raise ConfigurationError(
            f"Local TUI credential rejected: {reason}. "
            f"Run `contextunity local auth login --profile {profile_name}` to renew it.",
            code="CONFIGURATION_ERROR",
        )


def _parse_host_port(value: str) -> tuple[str, int]:
    if value.startswith("["):
        closing = value.find("]")
        if closing <= 1 or value[closing + 1 : closing + 2] != ":":
            raise ConfigurationError("Router endpoint must be a valid host:port.", code="CONFIGURATION_ERROR")
        host = value[1:closing]
        port_text = value[closing + 2 :]
    else:
        host, separator, port_text = value.rpartition(":")
        if not separator or not host or ":" in host:
            raise ConfigurationError("Router endpoint must be a valid host:port.", code="CONFIGURATION_ERROR")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise ConfigurationError("Router endpoint port must be numeric.", code="CONFIGURATION_ERROR") from exc
    if not 1 <= port <= 65535:
        raise ConfigurationError("Router endpoint port must be between 1 and 65535.", code="CONFIGURATION_ERROR")
    return host, port


__all__ = ["LocalTuiTarget", "LocalTuiTargetResolver"]
