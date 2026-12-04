"""Shared Typer options for operator commands that call platform services."""

from __future__ import annotations

import sys
from pathlib import Path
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


def _read_token_source(source: str | None) -> str | None:
    """Read an operator token from a file path or ``'-'`` (stdin); never from argv."""
    if source is None:
        return None
    if source == "-":
        token = sys.stdin.read().strip()
        if not token:
            raise ConfigurationError("Token read from stdin is empty.", code="CONFIGURATION_ERROR")
        return token
    token_path = Path(source).expanduser()
    try:
        if not token_path.is_file():
            raise ConfigurationError(f"Token file does not exist: {token_path}", code="CONFIGURATION_ERROR")
        token = token_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ConfigurationError(f"Failed to read token file: {token_path}", code="CONFIGURATION_ERROR") from exc
    if not token:
        raise ConfigurationError(f"Token file is empty: {token_path}", code="CONFIGURATION_ERROR")
    return token


ProfileOption = Annotated[str | None, typer.Option("--profile", callback=_stored_profile, help="Stored profile name.")]
TokenOption = Annotated[
    str | None,
    typer.Option(
        "--token-file",
        callback=_read_token_source,
        help="Path to file containing operator token, or '-' to read from stdin.",
    ),
]

__all__ = ["ProfileOption", "TokenOption"]
