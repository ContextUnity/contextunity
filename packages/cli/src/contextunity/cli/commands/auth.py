"""contextunity auth — remote Shield operator login."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Annotated

import typer
from contextunity.cli.auth import (
    CredentialProfile,
    _now_iso,
    clear_profile,
    load_profile,
    mint_shield_session_token,
    resolve_credentials_path,
    save_profile,
    verify_stored_token,
)
from contextunity.cli.config import get_cli_config
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_credentials import (
    KIND_SHIELD_SESSION,
    TARGET_REMOTE,
    credential_is_expired,
    normalize_service_url,
)
from rich.console import Console

auth_app = typer.Typer(
    name="auth",
    help="Remote operator authentication (Shield session).",
    no_args_is_help=True,
)

console = Console()

DEFAULT_REMOTE_PROFILE = "remote"


def _format_expires(exp_unix: float) -> str:
    return datetime.fromtimestamp(exp_unix, tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


@auth_app.command("login")
def auth_login(
    profile: Annotated[
        str,
        typer.Option("--profile", help="Credentials profile name (default: remote)."),
    ] = DEFAULT_REMOTE_PROFILE,
    url: Annotated[
        str | None,
        typer.Option("--url", help="Shield gRPC URL override."),
    ] = None,
) -> None:
    """Login via Shield IssueSessionToken and store credentials."""
    cli_cfg = get_cli_config()
    project_id = cli_cfg.project_id
    project_secret = cli_cfg.security.project_secret

    try:
        shield_url = (url or cli_cfg.shield.url or cli_cfg.shield_url).strip()
        brain_url = normalize_service_url(cli_cfg.brain_url or "")
        bearer, exp_unix = asyncio.run(
            mint_shield_session_token(
                project_id=project_id,
                project_secret=project_secret,
                shield_url=shield_url,
            )
        )
        entry: CredentialProfile = {
            "token": bearer,
            "kind": KIND_SHIELD_SESSION,
            "project_id": project_id,
            "target": TARGET_REMOTE,
            "brain_url": brain_url,
            "exp_unix": exp_unix,
            "minted_at": _now_iso(),
        }
        save_profile(profile, entry)
        console.print(f"[green]✓ Logged in as profile '{profile}' ({KIND_SHIELD_SESSION})[/green]")
        console.print(f"[dim]Stored in {resolve_credentials_path()}[/dim]")
    except (ConfigurationError, Exception) as exc:
        console.print(f"[red]Login failed:[/red] {exc}")
        raise typer.Exit(1) from exc


@auth_app.command("status")
def auth_status(
    profile: Annotated[str, typer.Option("--profile")] = DEFAULT_REMOTE_PROFILE,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show stored operator credential status."""
    entry = load_profile(profile)
    if entry is None:
        console.print(f"[yellow]No credentials for profile '{profile}'.[/yellow]")
        raise typer.Exit(1)

    payload: dict[str, object] = {
        "profile": profile,
        "path": str(resolve_credentials_path()),
        "kind": entry["kind"],
        "target": entry.get("target", TARGET_REMOTE),
        "project_id": entry.get("project_id", ""),
        "brain_url": entry.get("brain_url", ""),
        "expires": _format_expires(entry["exp_unix"]),
        "exp_unix": entry["exp_unix"],
        "expired": credential_is_expired(entry),
        "minted_at": entry["minted_at"],
    }
    verified = None
    try:
        verified = verify_stored_token(entry["token"])
        payload["permissions"] = list(verified.permissions)
        payload["allowed_tenants"] = list(verified.allowed_tenants)
    except ConfigurationError:
        payload["verify"] = "failed — configure Shield URL or project secret"
    except SecurityError:
        payload["verify"] = "failed — token expired or signature invalid"

    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return

    console.print(f"[bold]Profile:[/bold] {profile}")
    console.print(f"[bold]Kind:[/bold] {payload['kind']}")
    console.print(f"[bold]Target:[/bold] {payload['target']}")
    console.print(f"[bold]Project:[/bold] {payload['project_id']}")
    if payload.get("brain_url"):
        console.print(f"[bold]Brain URL:[/bold] {payload['brain_url']}")
    if verified is not None:
        console.print(f"[bold]Permissions:[/bold] {', '.join(verified.permissions)}")
        if verified.allowed_tenants:
            console.print(f"[bold]Allowed tenants:[/bold] {list(verified.allowed_tenants)}")
    console.print(f"[bold]Expires:[/bold] {payload['expires']}")


@auth_app.command("logout")
def auth_logout(
    profile: Annotated[str, typer.Option("--profile")] = DEFAULT_REMOTE_PROFILE,
) -> None:
    """Remove stored operator credentials."""
    if clear_profile(profile):
        console.print(f"[green]✓ Removed profile '{profile}'[/green]")
    else:
        console.print(f"[yellow]No credentials for profile '{profile}'.[/yellow]")
        raise typer.Exit(1)
