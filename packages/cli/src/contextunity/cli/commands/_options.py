"""Shared Typer options for operator commands that call platform services."""

from __future__ import annotations

from typing import Annotated

import typer
from contextunity.core.config import resolve_operator_profile
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_credentials import list_profiles


def _stored_profile(profile: str | None) -> str:
    """Return ``profile`` (``resolve_operator_profile()`` when unset) or raise ``ConfigurationError`` if not stored."""
    name = resolve_operator_profile() if profile is None else profile
    known = list_profiles()
    if name not in known:
        raise ConfigurationError(f"Unknown operator profile '{name}'. Known profiles: {', '.join(known) or 'none'}.")
    return name


ProfileOption = Annotated[str | None, typer.Option("--profile", callback=_stored_profile, help="Stored profile name.")]

__all__ = ["ProfileOption"]
