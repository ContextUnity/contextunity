"""Thin CLI client — token resolution and SDK BrainClient factory."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.cli.operator_policy import (
    OperatorDestination,
    endpoint_from_dotenv,
    validate_profile_for_use,
    validate_unbound_bearer_target,
)
from contextunity.core.config import get_core_config, get_env, resolve_operator_profile
from contextunity.core.config.factory import get_core_config_dotenv_value
from contextunity.core.exceptions import ConfigurationError

if TYPE_CHECKING:
    from contextunity.core.sdk import BrainClient, RouterClient
    from contextunity.core.tokens import ContextToken


class CLIClient:
    """Operator-side client for umbrella CLI commands (remote-capable)."""

    def __init__(
        self,
        *,
        profile: str | None = None,
        tenant: str | None = None,
        url: str | None = None,
        router_url: str | None = None,
        token: str | None = None,
    ) -> None:
        self.profile = profile if profile is not None else resolve_operator_profile(default="local")
        self.tenant = tenant
        self.url = url
        self.router_url = router_url
        self._token_override = token

    def _bound_endpoint(self, destination: OperatorDestination) -> tuple[str, bool]:
        """Resolve ``destination``'s endpoint once, with whether it came from a working-directory ``.env``."""
        if destination is OperatorDestination.BRAIN:
            explicit = bool(self.url)
            endpoint = self.resolve_brain_url()
            env_key = "CU_BRAIN_GRPC_URL"
        else:
            explicit = bool(self.router_url)
            endpoint = self.resolve_router_url()
            env_key = "CU_ROUTER_GRPC_URL"
        dotenv_value = None if explicit else get_core_config_dotenv_value(env_key)
        return endpoint, endpoint_from_dotenv(
            destination,
            endpoint,
            explicit_endpoint=explicit,
            dotenv_value=dotenv_value,
        )

    def _bearer_for(self, destination: OperatorDestination, endpoint: str, from_dotenv: bool) -> str:
        """Return the operator bearer (override, ``CU_TOKEN`` or stored profile) once bound to ``endpoint``."""
        unbound = (self._token_override or "").strip() or (get_env("CU_TOKEN") or "").strip()
        if unbound:
            validate_unbound_bearer_target(destination, endpoint=endpoint, from_dotenv=from_dotenv)
            return unbound

        from contextunity.core.operator_credentials import load_profile

        stored = load_profile(self.profile)
        if stored is not None and stored["token"]:
            validate_profile_for_use(stored, destination=destination, endpoint=endpoint, from_dotenv=from_dotenv)
            return stored["token"]

        raise ConfigurationError(
            "No operator token found. Run `contextunity local auth login` or "
            "`contextunity auth login`, or set CU_TOKEN.",
            code="CONFIGURATION_ERROR",
        )

    def resolve_token(self, destination: OperatorDestination) -> tuple[str, ContextToken]:
        """Return ``(endpoint, token)``: the verified operator token bound to the resolved ``destination`` endpoint.

        Callers that attenuate the token must send it only to the returned endpoint.
        """
        from contextunity.cli.auth import verify_stored_token

        endpoint, from_dotenv = self._bound_endpoint(destination)
        return endpoint, verify_stored_token(self._bearer_for(destination, endpoint, from_dotenv))

    def resolve_brain_url(self) -> str:
        if self.url:
            raw = self.url.strip()
            if raw.startswith("remote:"):
                return raw.removeprefix("remote:")
            return raw
        config = get_core_config()
        return config.brain_url or "localhost:50051"

    def brain(self) -> BrainClient:
        """Return a BrainClient forwarding the resolved operator bearer."""
        from contextunity.core.sdk import BrainClient

        endpoint, from_dotenv = self._bound_endpoint(OperatorDestination.BRAIN)
        return BrainClient(
            host=endpoint, token=lambda: self._bearer_for(OperatorDestination.BRAIN, endpoint, from_dotenv)
        )

    def resolve_router_url(self) -> str:
        if self.router_url:
            raw = self.router_url.strip()
            if raw.startswith("remote:"):
                return raw.removeprefix("remote:")
            return raw
        config = get_core_config()
        return config.router_url or "localhost:50050"

    def router(self) -> RouterClient:
        """Return a RouterClient forwarding the resolved operator bearer."""
        from contextunity.core.sdk import RouterClient

        endpoint, from_dotenv = self._bound_endpoint(OperatorDestination.ROUTER)
        return RouterClient(
            host=endpoint, token=lambda: self._bearer_for(OperatorDestination.ROUTER, endpoint, from_dotenv)
        )

    def worker(self) -> None:
        raise NotImplementedError("CLIClient.worker() is not implemented yet.")

    def shield(self) -> None:
        raise NotImplementedError("CLIClient.shield() is not implemented yet.")

    def forge(self) -> None:
        raise NotImplementedError("CLIClient.forge() is not implemented yet — use `brain()` for admin RPCs.")


def create_cli_client(
    *,
    profile: str | None = None,
    tenant: str | None = None,
    url: str | None = None,
    router_url: str | None = None,
    token: str | None = None,
) -> CLIClient:
    """Construct the public CLI client at a command composition boundary."""
    return CLIClient(
        profile=profile,
        tenant=tenant,
        url=url,
        router_url=router_url,
        token=token,
    )


__all__ = ["CLIClient", "create_cli_client"]
