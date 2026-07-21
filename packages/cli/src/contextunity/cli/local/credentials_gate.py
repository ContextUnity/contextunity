"""Idempotent local platform credential readiness."""

from __future__ import annotations

from contextunity.core.config import get_env
from contextunity.core.config.paths import resolve_operator_profile
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_credentials import (
    TARGET_LOCAL,
    brain_url_is_local,
    credential_is_expired,
    credential_target,
    is_local_credential_kind,
    load_profile,
)
from contextunity.core.tokens import PlatformBound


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
    if (
        entry is not None
        and is_local_credential_kind(entry["kind"])
        and credential_target(entry) == TARGET_LOCAL
        and not credential_is_expired(entry)
    ):
        try:
            from contextunity.cli.auth import verify_stored_token

            verified = verify_stored_token(entry["token"])
            if isinstance(verified.project_binding, PlatformBound):
                return
        except (ConfigurationError, SecurityError):
            pass

    from contextunity.cli.commands.local_auth import run_local_auth_login

    renewed = run_local_auth_login(profile=active_profile)
    if renewed.get("binding") != "platform":
        raise SecurityError("Local credential renewal did not produce PlatformBound authority")


__all__ = ["ensure_local_auth_ready"]
