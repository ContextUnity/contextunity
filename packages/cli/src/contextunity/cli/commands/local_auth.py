"""contextunity local auth — operator login for the local stack."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated

import typer
from contextunity.cli.auth import (
    CredentialProfile,
    _now_iso,
    clear_profile,
    list_profiles,
    load_profile,
    mint_local_operator_token,
    resolve_credentials_path,
    save_profile,
    verify_stored_token,
)
from contextunity.cli.config import get_cli_config
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.operator_auth import LOCAL_PLATFORM_ADMIN_TTL_S, LOCAL_SCOPED_TTL_S
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    KIND_LOCAL_SCOPED,
    TARGET_LOCAL,
    brain_url_is_local,
    credential_is_expired,
    normalize_service_url,
)
from rich.console import Console

local_auth_app = typer.Typer(
    name="auth",
    help="Local operator credentials (CU_CONFIG_DIR/credentials.json).",
    no_args_is_help=True,
)

console = Console()

DEFAULT_LOCAL_PROFILE = "local"


def _format_expires(exp_unix: float) -> str:
    return datetime.fromtimestamp(exp_unix, tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def run_local_auth_login(
    *,
    tenants: tuple[str, ...] = (),
    profile: str = DEFAULT_LOCAL_PROFILE,
) -> CredentialProfile:
    """Mint and persist a local operator credential profile."""
    cli_cfg = get_cli_config()
    platform_secret = cli_cfg.security.platform_secret
    brain_url = normalize_service_url(cli_cfg.brain_url or "localhost:50051")
    if not brain_url_is_local(brain_url):
        raise ConfigurationError("Local operator mint requires a loopback Brain target")

    bearer, token, exp_unix = mint_local_operator_token(
        platform_secret=platform_secret,
        allowed_tenants=tenants if tenants else None,
    )
    kind = KIND_LOCAL_SCOPED if tenants else KIND_LOCAL_PLATFORM_ADMIN
    entry: CredentialProfile = {
        "token": bearer,
        "kind": kind,
        "binding": "platform",
        "target": TARGET_LOCAL,
        "brain_url": brain_url,
        "exp_unix": exp_unix,
        "minted_at": _now_iso(),
    }
    if tenants:
        entry["allowed_tenants"] = list(tenants)
    save_profile(profile, entry)
    _ = token
    return entry


@local_auth_app.command("login")
def local_auth_login(
    tenant: Annotated[
        list[str],
        typer.Option(
            "--tenant",
            "-t",
            help="Project-dev scope: admin:read + allowed_tenants. Omit for local platform admin:all.",
        ),
    ] = [],
    profile: Annotated[
        str,
        typer.Option("--profile", help="Credentials profile name (default: local)."),
    ] = DEFAULT_LOCAL_PROFILE,
) -> None:
    """Mint local HMAC operator token and store in credentials.json."""
    tenants = tuple(dict.fromkeys(t.strip() for t in tenant if t.strip()))
    ttl_hint = LOCAL_SCOPED_TTL_S if tenants else LOCAL_PLATFORM_ADMIN_TTL_S

    try:
        entry = run_local_auth_login(tenants=tenants, profile=profile)
        cred_path = resolve_credentials_path()
        scope = f"tenants={','.join(tenants)}" if tenants else "platform (admin:all)"
        console.print(
            f"[green]✓ Local operator logged in[/green] profile={profile!r} kind={entry['kind']} scope={scope}"
        )
        console.print(f"[dim]TTL ~{int(ttl_hint // 3600)}h · stored in {cred_path}[/dim]")
        if not tenants:
            console.print("[dim]Cross-tenant Brain admin RPCs enabled on the local stack only.[/dim]")
    except (ConfigurationError, Exception) as exc:
        console.print(f"[red]Login failed:[/red] {exc}")
        raise typer.Exit(1) from exc


@local_auth_app.command("profiles")
def local_auth_profiles(
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List stored credential profile names."""
    names = list_profiles()
    cred_path = resolve_credentials_path()
    if as_json:
        console.print(json.dumps({"path": str(cred_path), "profiles": list(names)}, indent=2), soft_wrap=True)
        return
    console.print(f"[bold]Credentials file:[/bold] {cred_path}")
    if not names:
        console.print("[yellow]No profiles stored.[/yellow]")
        raise typer.Exit(1)
    for name in names:
        console.print(f"  • {name}")


@local_auth_app.command("status")
def local_auth_status(
    profile: Annotated[str, typer.Option("--profile")] = DEFAULT_LOCAL_PROFILE,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show stored local operator credential status."""
    from contextunity.cli.local.activation import activate_local_core_config

    activate_local_core_config()
    cred_path = resolve_credentials_path()
    entry = load_profile(profile)
    if entry is None:
        console.print(f"[yellow]No credentials for profile '{profile}'.[/yellow]")
        console.print(f"[dim]Checked: {cred_path}[/dim]")
        console.print("Run [bold]contextunity local auth login[/bold] first.")
        raise typer.Exit(1)

    payload: dict[str, object] = {
        "profile": profile,
        "posture": "local HMAC seam — not production security",
        "path": str(cred_path),
        "kind": entry["kind"],
        "target": entry.get("target", TARGET_LOCAL),
        "binding": entry.get("binding", "legacy-project"),
        "brain_url": entry.get("brain_url", ""),
        "expires": _format_expires(entry["exp_unix"]),
        "exp_unix": entry["exp_unix"],
        "expired": credential_is_expired(entry),
        "minted_at": entry["minted_at"],
    }
    stored_tenants = entry.get("allowed_tenants")
    if stored_tenants:
        payload["tenants"] = stored_tenants

    verified = None
    try:
        verified = verify_stored_token(entry["token"])
        payload["permissions"] = list(verified.permissions)
        payload["allowed_tenants"] = list(verified.allowed_tenants)
    except ConfigurationError:
        payload["verify"] = "failed — configure CU_PLATFORM_SECRET"
    except SecurityError:
        payload["verify"] = "failed — token expired or signature invalid"

    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return

    console.print(f"[dim]{payload['posture']}[/dim]")
    console.print(f"[bold]Profile:[/bold] {profile}")
    console.print(f"[bold]Kind:[/bold] {payload['kind']}")
    console.print(f"[bold]Target:[/bold] {payload['target']}")
    console.print(f"[bold]Binding:[/bold] {payload['binding']}")
    if payload.get("brain_url"):
        console.print(f"[bold]Brain URL:[/bold] {payload['brain_url']}")
    if payload.get("tenants"):
        console.print(f"[bold]Tenants:[/bold] {payload['tenants']}")
    if verified is not None:
        console.print(f"[bold]Permissions:[/bold] {', '.join(verified.permissions)}")
        if verified.allowed_tenants:
            console.print(f"[bold]Allowed tenants:[/bold] {list(verified.allowed_tenants)}")
    console.print(f"[bold]Expires:[/bold] {payload['expires']}")
    if payload["expired"]:
        console.print("[yellow]Credential is expired — re-run local auth login.[/yellow]")


@local_auth_app.command("logout")
def local_auth_logout(
    profile: Annotated[str, typer.Option("--profile")] = DEFAULT_LOCAL_PROFILE,
) -> None:
    """Remove stored local operator credentials."""
    if clear_profile(profile):
        console.print(f"[green]✓ Removed profile '{profile}'[/green]")
    else:
        console.print(f"[yellow]No credentials for profile '{profile}'.[/yellow]")
        raise typer.Exit(1)
