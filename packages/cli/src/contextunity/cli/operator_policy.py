"""Shared operator credential validation for CLI token resolution."""

from __future__ import annotations

from contextunity.cli.local.env import redact_endpoint_for_display
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_credentials import (
    TARGET_LOCAL,
    CredentialProfile,
    brain_url_is_local,
    credential_target,
    is_local_credential_kind,
    normalize_service_url,
)


def validate_profile_for_use(profile: CredentialProfile, *, brain_url: str) -> None:
    """Ensure a stored profile matches the Brain endpoint the CLI will call."""
    resolved = normalize_service_url(brain_url)
    use_local_brain = brain_url_is_local(resolved)
    target = credential_target(profile)
    stored_brain = profile.get("brain_url", "")

    if is_local_credential_kind(profile["kind"]) or target == TARGET_LOCAL:
        if not use_local_brain:
            raise ConfigurationError(
                "Local mint credentials cannot be used against a remote Brain endpoint. "
                "Run `contextunity auth login --profile remote` for production paths.",
                code="CONFIGURATION_ERROR",
            )

    if stored_brain and normalize_service_url(stored_brain) != resolved:
        raise ConfigurationError(
            "Credential audience mismatch: profile brain_url="
            f"{redact_endpoint_for_display(stored_brain)!r} but CLI resolves Brain URL "
            f"{redact_endpoint_for_display(resolved)!r}. "
            "Re-run login for the intended target or set CU_OPERATOR_PROFILE.",
            code="CONFIGURATION_ERROR",
        )


__all__ = ["validate_profile_for_use"]
