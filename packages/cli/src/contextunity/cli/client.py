"""Thin CLI client — token resolution and SDK BrainClient factory."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.config import get_core_config, get_env, resolve_operator_profile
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

    def _resolve_token_string(self) -> str:
        if self._token_override:
            return self._token_override.strip()

        env_token = (get_env("CU_TOKEN") or "").strip()
        if env_token:
            return env_token

        from contextunity.cli.auth import load_profile_token
        from contextunity.cli.operator_policy import validate_profile_for_use
        from contextunity.core.operator_credentials import load_profile

        stored_profile = load_profile(self.profile)
        stored = load_profile_token(self.profile)
        if stored and stored_profile is not None:
            validate_profile_for_use(stored_profile, brain_url=self.resolve_brain_url())
            return stored

        raise ConfigurationError(
            "No operator token found. Run `contextunity local auth login` or "
            "`contextunity auth login`, or set CU_TOKEN.",
            code="CONFIGURATION_ERROR",
        )

    def _resolve_token(self) -> ContextToken:
        from contextunity.cli.auth import verify_stored_token

        return verify_stored_token(self._resolve_token_string())

    def resolve_token(self) -> ContextToken:
        """Return the verified, decoded operator ``ContextToken``.

        Public counterpart to ``brain()`` for callers that need the token
        itself — e.g. to ``TokenBuilder().attenuate()`` it down to a
        narrower scope before making a Brain call, rather than using the
        (often platform-admin) operator token directly.
        """
        return self._resolve_token()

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

        return BrainClient(
            host=self.resolve_brain_url(),
            token=lambda: self._resolve_token_string(),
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

        return RouterClient(
            host=self.resolve_router_url(),
            token=lambda: self._resolve_token_string(),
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
