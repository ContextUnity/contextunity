"""Idempotent local platform credential readiness."""

from __future__ import annotations

from contextunity.core.config import get_env
from contextunity.core.config.paths import resolve_operator_profile
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_credentials import brain_url_is_local, load_profile


def ensure_local_auth_ready(*, profile: str | None = None) -> None:
    """Reuse a valid platform profile or transparently mint its replacement."""
    if (get_env("CU_TOKEN") or "").strip():
        return
    if (get_env("CU_FORGE_BOOTSTRAP_BEARER") or "").strip():
        return

    active_profile = profile or resolve_operator_profile(default="local")
    from contextunity.cli.local.activation import activate_local_core_config

    activate_local_core_config()
    from contextunity.cli.config import get_cli_config

    config = get_cli_config()
    if not brain_url_is_local(config.brain_url):
        raise ConfigurationError("Local credential auto-mint requires a loopback Brain target")
    if not config.security.platform_secret.strip():
        raise ConfigurationError("CU_PLATFORM_SECRET is missing; run `contextunity local init`")

    entry = load_profile(active_profile)
    if entry is not None:
        from contextunity.cli.auth import verified_local_platform_token

        try:
            _ = verified_local_platform_token(entry)
            return
        except (ConfigurationError, SecurityError):
            pass

    from contextunity.cli.commands.local_auth import run_local_auth_login

    renewed = run_local_auth_login(profile=active_profile)
    if renewed.get("binding") != "platform":
        raise SecurityError("Local credential renewal did not produce PlatformBound authority")


__all__ = ["ensure_local_auth_ready"]
