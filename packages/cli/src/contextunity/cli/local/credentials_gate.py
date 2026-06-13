"""Fail-closed gate for local platform startup when operator credentials are missing."""

from __future__ import annotations

import typer
from contextunity.core.config import get_env
from contextunity.core.config.paths import resolve_operator_profile
from contextunity.core.operator_credentials import has_active_local_operator_credentials
from rich.console import Console

LOCAL_CREDENTIALS_MISSING_MESSAGE = """Local operator credentials not found.

Run:
  contextunity local auth login"""

console = Console()


def ensure_local_operator_credentials(*, profile: str | None = None) -> None:
    """Exit non-zero when no active local operator profile is available."""
    if (get_env("CU_TOKEN") or "").strip():
        return
    if (get_env("CU_FORGE_BOOTSTRAP_BEARER") or "").strip():
        return

    active_profile = profile or resolve_operator_profile(default="local")
    if has_active_local_operator_credentials(active_profile):
        return

    console.print(f"[red]{LOCAL_CREDENTIALS_MISSING_MESSAGE}[/red]")
    raise typer.Exit(1)


__all__ = ["LOCAL_CREDENTIALS_MISSING_MESSAGE", "ensure_local_operator_credentials"]
