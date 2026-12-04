"""Shared operator credential target policy for CLI bearer egress."""

from __future__ import annotations

from enum import StrEnum
from typing import Final

from contextunity.cli.local.env import redact_endpoint_for_display
from contextunity.core.config.env import dotenv_injected_value
from contextunity.core.exceptions import ConfigurationError, register_error
from contextunity.core.operator_credentials import (
    TARGET_LOCAL,
    CredentialProfile,
    brain_url_is_local,
    credential_target,
    is_local_credential_kind,
    normalize_service_url,
)


class OperatorDestination(StrEnum):
    """Service an operator bearer is sent to."""

    BRAIN = "brain"
    ROUTER = "router"


_ENDPOINT_ENV = {OperatorDestination.BRAIN: "CU_BRAIN_GRPC_URL", OperatorDestination.ROUTER: "CU_ROUTER_GRPC_URL"}


@register_error("CREDENTIAL_TARGET_MISMATCH")
class CredentialTargetMismatchError(ConfigurationError):
    """The operator bearer would leave the CLI for an endpoint it is not bound to."""

    code: str = "CREDENTIAL_TARGET_MISMATCH"


_DOTENV_REASON = "the endpoint comes from a working-directory .env; pass it explicitly or set it in the process env"


def _refuse(destination: OperatorDestination, endpoint: str, reason: str) -> CredentialTargetMismatchError:
    safe_endpoint = redact_endpoint_for_display(normalize_service_url(endpoint))
    return CredentialTargetMismatchError(f"{reason} (refusing {destination.value} endpoint {safe_endpoint!r}).")


_UNSET: Final[object] = object()


def endpoint_from_dotenv(
    destination: OperatorDestination,
    endpoint: str,
    *,
    explicit_endpoint: bool,
    dotenv_value: str | None | object = _UNSET,
) -> bool:
    """Return True when a non-explicit ``endpoint`` equals the value a working-directory ``.env`` injected."""
    if explicit_endpoint:
        return False
    injected = dotenv_injected_value(_ENDPOINT_ENV[destination]) if dotenv_value is _UNSET else dotenv_value
    return isinstance(injected, str) and normalize_service_url(injected) == normalize_service_url(endpoint)


def validate_profile_for_use(
    profile: CredentialProfile,
    *,
    destination: OperatorDestination,
    endpoint: str,
    from_dotenv: bool,
) -> None:
    """Raise ``CredentialTargetMismatchError`` unless ``endpoint`` is the stored profile's target.

    Local credentials accept only loopback endpoints; a recorded ``brain_url`` must equal the
    Brain endpoint; a remote credential refuses a ``.env``-sourced endpoint (``from_dotenv``) unless it
    equals the recorded one (no Router endpoint is recorded).
    """
    resolved = normalize_service_url(endpoint)
    recorded = normalize_service_url(profile.get("brain_url", "")) if destination is OperatorDestination.BRAIN else ""
    is_local = is_local_credential_kind(profile["kind"]) or credential_target(profile) == TARGET_LOCAL
    if is_local and not brain_url_is_local(resolved):
        reason = "Local mint credentials cannot be used against a remote Brain endpoint; run `contextunity auth login --profile remote`"
    elif recorded and recorded != resolved:
        safe_recorded = redact_endpoint_for_display(recorded)
        reason = (
            f"Credential audience mismatch: profile brain_url={safe_recorded!r}; re-run login for the intended target"
        )
    elif from_dotenv and not is_local and recorded != resolved:
        reason = f"Remote credential not bound to this endpoint: {_DOTENV_REASON}"
    else:
        return
    raise _refuse(destination, resolved, reason)


def validate_unbound_bearer_target(destination: OperatorDestination, *, endpoint: str, from_dotenv: bool) -> None:
    """Raise ``CredentialTargetMismatchError`` when a bearer without a recorded target (``CU_TOKEN``,
    explicit override) would go to an endpoint sourced from a working-directory ``.env``."""
    if from_dotenv:
        raise _refuse(destination, endpoint, f"Operator bearer has no recorded target: {_DOTENV_REASON}")


__all__ = [
    "CredentialTargetMismatchError",
    "OperatorDestination",
    "endpoint_from_dotenv",
    "validate_profile_for_use",
    "validate_unbound_bearer_target",
]
