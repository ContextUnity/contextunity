"""contextshield — CLI for contextunity.shield security management.

Key generation, token minting, revocation and key rotation operations.

Usage:
    contextshield project-create my-project
    contextshield project-list
    contextshield project-rotate my-project
    contextshield project-policy my-project --ttl 3600 --set brain:read,tools:write
    contextshield project-delete my-project
"""

from __future__ import annotations

import sys
from typing import Annotated, TypedDict

import typer
from contextunity.core import get_contextunit_logger
from contextunity.core.types import is_object_list
from contextunity.shield.exceptions import ContextshieldError

logger = get_contextunit_logger(__name__)

app = typer.Typer(
    name="contextshield",
    help="contextunity.shield security management CLI",
    add_completion=False,
)


# ── Project PKI Management (ShieldDB) ────────────────────────────


def _get_shield_db():
    """Load ShieldDB, auto-sourcing .env from cwd if present.

    This means running `uv run contextshield ...` from /opt/contextunity/shield/
    automatically picks up SHIELD_MASTER_KEY from the service .env — no manual
    `source .env` required.
    """
    from pathlib import Path

    # Auto-load .env from working directory (where the service .env lives)
    env_file = Path.cwd() / ".env"
    if env_file.is_file():
        import os

        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip("'\"")
                # Don't overwrite already-set env vars (explicit env takes priority)
                if key not in os.environ:
                    os.environ[key] = value

    from contextunity.shield.config import load_shield_config
    from contextunity.shield.db import ShieldDB

    config = load_shield_config()
    db_path = config.shield_db_path or "/opt/contextunity.shield/data/shield.db"
    master_key = config.shield_master_key

    return ShieldDB(db_path, master_key=master_key, dev_mode=config.dev_mode)


class _PolicyUpdateKwargs(TypedDict, total=False):
    max_ttl_seconds: int
    only_permissions: list[str]
    add_allow: list[str]
    remove_allow: list[str]
    only_tenants: list[str]


@app.command("project-create")
def project_create(
    project_id: str,
    services: Annotated[
        str | None, typer.Option(help="Comma-separated list of services (brain,router,worker,shield...)")
    ] = None,
    hmac_secret: Annotated[str | None, typer.Option(help="Exact HMAC secret to use")] = None,
):
    """Create project and generate PKI keys"""
    db = _get_shield_db()

    from contextunity.core.cli.mint import generate_hmac_secret
    from contextunity.core.permissions import service_session_permissions

    SERVICE_PERMISSIONS_MAP: dict[str, list[str]] = {
        service: list(service_session_permissions(service)) for service in ("brain", "router", "worker", "shield")
    }

    if hmac_secret:
        print("🛡️  Using provided HMAC secret.")
    else:
        hmac_secret = generate_hmac_secret(urlsafe=True)

    permissions: set[str] = set()
    if services:
        for s in services.split(","):
            if s.strip() in SERVICE_PERMISSIONS_MAP:
                permissions.update(SERVICE_PERMISSIONS_MAP[s.strip()])
            else:
                print(f"⚠️  Unknown service '{s}'. Skipping.")
    else:
        print(f"🛡️  Project Creation: Select services to grant access to for '{project_id}'")
        for service, perms in SERVICE_PERMISSIONS_MAP.items():
            if input(f"  \u27a4 Grant access to {service.upper()}? (y/N): ").strip().lower() == "y":
                permissions.update(perms)

    final_permissions = list(permissions)

    try:
        record = db.create_project(project_id, hmac_secret=hmac_secret, permissions=final_permissions)
        policy = db.get_policy(project_id)

        print(f"\n✅ Project '{project_id}' created successfully.")
        print(f"   Key ID (kid):    {record.kid}")
        print(f"   Algorithm:       {record.algorithm}")
        print(f"   Public Key:      {record.public_key_b64}")
        print(f"   Permissions:     {', '.join(final_permissions) or '(none)'}")
        print(f"   Default TTL:     {policy.max_ttl_seconds if policy else 'unknown'}s")
        if record.hmac_secret:
            print(f"   HMAC Secret:     {record.hmac_secret}  <-- ADD TO PROJECT .env AS CU_PROJECT_SECRET")
        if record.admin_token:
            print(f"   Admin Token:     {record.admin_token}  <-- ADD TO PROJECT ANSIBLE VAULT")

    except ValueError as e:
        print(f"❌ Error: {e}")
        raise typer.Exit(1)


@app.command("project-rotate")
def project_rotate(project_id: str):
    """Rotate project's PKI keys"""
    db = _get_shield_db()

    try:
        record = db.rotate_key(project_id)
        print(f"✅ Key rotated for '{project_id}'.")
        print(f"   New Key ID:      {record.kid}")
        print(f"   Rotation Count:  {record.rotation_count}")
        print(f"   New Public Key:  {record.public_key_b64}")
    except ValueError as e:
        print(f"❌ Error: {e}")
        raise typer.Exit(1)


@app.command("project-reset-hmac")
def project_reset_hmac(
    project_id: str,
    hmac_secret: Annotated[str | None, typer.Option(help="Optional specific HMAC secret to set")] = None,
    admin_token: Annotated[str | None, typer.Option(help="Use remote RPC authenticated with admin token")] = None,
):
    """Reset (regenerate) the HMAC secret for a project.

    If `--admin-token` is provided, connects via gRPC to the Shield daemon and
    resets remotely without requiring local `SHIELD_MASTER_KEY` — this is the
    counterpart to `project-policy --revoke-token`/`--revoke-all` for the
    "revoke the minter too" step of incident response (see
    docs/runbooks/shield-policy-sync.md).
    """
    if admin_token:
        from contextunity.shield.admin import AdminClient

        try:
            client = AdminClient(admin_token=admin_token)
            result = client.manage_policy(project_id, action="reset_hmac", hmac_secret=hmac_secret)
            print(f"✅ HMAC secret reset remotely for '{project_id}'.")
            new_hmac = result.get("new_hmac_secret")
            if new_hmac:
                print(f"   New HMAC Secret: {new_hmac}  <-- ADD TO PROJECT .env AS CU_PROJECT_SECRET")
        except Exception as e:
            print(f"❌ Error interacting with remote Shield: {e}")
            raise typer.Exit(1)
        return

    db = _get_shield_db()

    try:
        new_hmac = db.reset_hmac(project_id, hmac_secret=hmac_secret)
        print(f"✅ HMAC secret reset for '{project_id}'.")
        if new_hmac:
            print(f"   New HMAC Secret: {new_hmac}  <-- ADD TO PROJECT .env AS CU_PROJECT_SECRET")
    except ValueError as e:
        print(f"❌ Error: {e}")
        raise typer.Exit(1)


@app.command("project-delete")
def project_delete(project_id: str):
    """Delete a project from Shield"""
    db = _get_shield_db()

    deleted = db.delete_project(project_id)
    if deleted:
        print(f"🗑️ Project '{project_id}' deleted successfully.")
    else:
        print(f"❌ Project '{project_id}' not found.")
        raise typer.Exit(1)


@app.command("project-policy")
def project_policy(
    project_id: str,
    ttl: Annotated[int | None, typer.Option(help="Set max TTL in seconds")] = None,
    set_permissions: Annotated[
        str | None, typer.Option("--set", help="Comma-separated list of allowed permissions")
    ] = None,
    allow: Annotated[str | None, typer.Option(help="Permissions to add")] = None,
    deny: Annotated[str | None, typer.Option(help="Permissions to remove")] = None,
    tenants: Annotated[
        str | None,
        typer.Option(
            "--tenants",
            help="Comma-separated cross-tenant session ceiling (widening requires local platform-operator mode)",
        ),
    ] = None,
    admin_token: Annotated[
        str | None,
        typer.Option(help="Use remote RPC with the project admin token (may only narrow --set/--tenants)"),
    ] = None,
    revoke_token: Annotated[
        str | None,
        typer.Option(
            "--revoke-token", help="Denylist a single session token by its revocation_id (requires --admin-token)"
        ),
    ] = None,
    revoke_token_ttl: Annotated[
        int | None, typer.Option(help="TTL in seconds for the denylist entry (default: server-side default)")
    ] = None,
    revoke_all: Annotated[
        bool,
        typer.Option(
            "--revoke-all",
            help="Bump the project's revoke-all epoch: invalidates ALL outstanding session tokens (requires --admin-token)",
        ),
    ] = False,
):
    """Manage project's token policy.

    Without `--admin-token`, runs directly against the local DB (auto-loads .env)
    as the platform operator: the only path that may widen a project's
    permission or tenant ceiling.

    With `--admin-token`, connects via gRPC to the Shield daemon using the
    project-held admin token, without local `SHIELD_MASTER_KEY`. That token is
    attenuation-only: `--set` and `--tenants` may preserve or narrow the stored
    ceiling, and any added entry is refused.

    `--revoke-token`/`--revoke-all` require Redis (the revocation store) and are
    therefore only available remotely via `--admin-token`. On revocation, also
    consider `project-reset-hmac` — revoking tokens does not stop a leaked HMAC
    bootstrap secret from minting new ones (see docs/runbooks/shield-policy-sync.md).
    """

    if revoke_token or revoke_all:
        if not admin_token:
            print(
                "❌ Error: --revoke-token/--revoke-all require --admin-token (revocation is Redis-backed, remote-only)."
            )
            raise typer.Exit(1)
        if revoke_token and revoke_all:
            print("❌ Error: pass either --revoke-token or --revoke-all, not both.")
            raise typer.Exit(1)

        from contextunity.shield.admin import AdminClient

        try:
            client = AdminClient(admin_token=admin_token)
            if revoke_token:
                result = client.manage_policy(
                    project_id,
                    action="revoke_token",
                    revocation_id=revoke_token,
                    ttl_seconds=revoke_token_ttl,
                )
                print(f"✅ Revoked token '{result.get('revoked')}' for '{project_id}'.")
            else:
                result = client.manage_policy(project_id, action="revoke_all")
                print(f"✅ Revoke-all epoch bumped for '{project_id}': epoch={result.get('epoch')}.")
                print("   All session tokens issued before this moment are now invalid.")
        except Exception as e:
            print(f"❌ Error interacting with remote Shield: {e}")
            raise typer.Exit(1)
        return

    kwargs: _PolicyUpdateKwargs = {}
    if ttl is not None:
        kwargs["max_ttl_seconds"] = ttl
    if set_permissions is not None:
        kwargs["only_permissions"] = set_permissions.split(",") if set_permissions else []
    if allow is not None:
        kwargs["add_allow"] = allow.split(",") if allow else []
    if deny is not None:
        kwargs["remove_allow"] = deny.split(",") if deny else []
    if tenants is not None:
        kwargs["only_tenants"] = tenants.split(",") if tenants else []

    if admin_token:
        # Remote management via admin Client
        from contextunity.shield.admin import AdminClient

        try:
            client = AdminClient(admin_token=admin_token)

            if not kwargs:
                remote_policy = client.manage_policy(project_id, action="view_policy")
                print(f"📋 Current policy for '{project_id}' (remote):")
            else:
                remote_policy: dict[str, object] = {}
                if "only_permissions" in kwargs:
                    remote_policy = client.manage_policy(
                        project_id, action="set_permissions", permissions=kwargs["only_permissions"]
                    )
                if "only_tenants" in kwargs:
                    tenant_policy = client.manage_policy(
                        project_id,
                        action="set_tenants",
                        allowed_tenants=kwargs["only_tenants"],
                    )
                    remote_policy.update(tenant_policy)
                unsupported = set(kwargs) - {"only_permissions", "only_tenants"}
                if unsupported:
                    print(
                        "❌ Error: Remote management supports --set and --tenants; "
                        f"unsupported updates: {sorted(unsupported)}."
                    )
                    raise typer.Exit(1)
                print(f"✅ Policy updated remotely for '{project_id}':")

            print(f"   Max TTL:         {remote_policy.get('max_ttl_seconds', 'unknown')} seconds")
            allowed_permissions = remote_policy.get("allowed_permissions", [])
            allowed_display = ""
            if is_object_list(allowed_permissions):
                allowed_display = ", ".join(str(item) for item in allowed_permissions if isinstance(item, str))
            print(f"   Allowed:         {allowed_display or '(none)'}")
            allowed_tenants = remote_policy.get("allowed_tenants", [])
            tenant_display = ""
            if is_object_list(allowed_tenants):
                tenant_display = ", ".join(str(item) for item in allowed_tenants if isinstance(item, str))
            print(f"   Tenants:         {tenant_display or '(project only)'}")

        except Exception as e:
            print(f"❌ Error interacting with remote Shield: {e}")
            raise typer.Exit(1)

        return

    # Local DB Management
    db = _get_shield_db()

    try:
        if not kwargs:
            local_policy = db.get_policy(project_id)
            if not local_policy:
                print(f"❌ Project '{project_id}' not found.")
                raise typer.Exit(1)
            print(f"📋 Current policy for '{project_id}':")
        else:
            local_policy = db.update_policy(project_id, **kwargs)
            print(f"✅ Policy updated locally for '{project_id}':")

        print(f"   Max TTL:         {local_policy.max_ttl_seconds} seconds")
        print(f"   Allowed:         {', '.join(local_policy.allowed_permissions) or '(none)'}")
        print(f"   Tenants:         {', '.join(local_policy.allowed_tenants) or '(project only)'}")
    except (ValueError, ContextshieldError) as e:
        print(f"❌ Error: {e}")
        raise typer.Exit(1)


@app.command("admin-create")
def admin_create(project_id: str):
    """Generate a new admin token for an existing project (replaces old one)."""
    db = _get_shield_db()

    try:
        token = db.set_admin_token(project_id)
        print(f"🔑 New admin token for '{project_id}':")
        print(f"   {token}  <-- ADD TO ANSIBLE VAULT")
        print("⚠️  Previous admin token is now INVALID.")
    except ValueError as e:
        print(f"❌ Error: {e}")
        raise typer.Exit(1)


@app.command("admin-delete")
def admin_delete(project_id: str):
    """Revoke the admin token for a project."""
    db = _get_shield_db()

    deleted = db.delete_admin_token(project_id)
    if deleted:
        print(f"🗑️  Admin token revoked for '{project_id}'. Remote policy management disabled.")
    else:
        print(f"❌ Project '{project_id}' not found.")
        raise typer.Exit(1)


@app.command("create-forge")
def create_forge(
    hmac_secret: Annotated[str | None, typer.Option(help="Exact HMAC secret to use")] = None,
):
    """Create the 'contextforge' project in Shield with Forge + Lab permissions."""
    from contextunity.shield.forge_provisioning import FORGE_DEFAULT_PERMISSIONS, FORGE_PROJECT_ID

    db = _get_shield_db()

    from contextunity.core.cli.mint import generate_hmac_secret

    if hmac_secret:
        print(f"🛡️  Using provided HMAC secret for {FORGE_PROJECT_ID}.")
    else:
        hmac_secret = generate_hmac_secret(urlsafe=True)

    permissions = list(FORGE_DEFAULT_PERMISSIONS)

    try:
        record = db.create_project(FORGE_PROJECT_ID, hmac_secret=hmac_secret, permissions=permissions)

        print(f"\n✅ {FORGE_PROJECT_ID} project created successfully in Shield.")
        print(f"   Key ID (kid):    {record.kid}")
        print(f"   Permissions:     {', '.join(permissions)}")
        if record.hmac_secret:
            print(f"   HMAC Secret:     {record.hmac_secret}  <-- ADD TO forge.yaml / .env AS CU_PROJECT_SECRET")
        if record.admin_token:
            print(f"   Admin Token:     {record.admin_token}  <-- ADD TO ANSIBLE VAULT (policy RPC)")
        print("   Set CU_SHIELD_GRPC_URL when running Forge against Enterprise Shield.")

    except ValueError as e:
        print(f"❌ Error: {e}")
        raise typer.Exit(1)


@app.command("project-list")
def project_list():
    """List all registered projects and their keys."""
    db = _get_shield_db()

    projects = db.list_projects()
    if not projects:
        print("No projects registered.")
        return

    print(f"Registered projects ({len(projects)}):")
    print("-" * 60)
    for p in projects:
        policy = db.get_policy(p.project_id)
        ttl = policy.max_ttl_seconds if policy else "-"
        print(f"  {p.project_id:20} | {p.kid:20} | TTL: {ttl}s | Rotated: {p.rotation_count} times")
    print("-" * 60)


@app.command("rotate-master-key")
def rotate_master_key():
    """Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY."""
    from contextunity.shield.admin import MasterKeyRotationError, rotate_master_key_db

    try:
        rotate_master_key_db()
    except MasterKeyRotationError:
        typer.echo("Error: master key rotation failed.", err=True)
        raise typer.Exit(1)


@app.command("serve")
def serve(
    port: Annotated[
        int | None, typer.Option(help="Port to bind the gRPC service (default: from config or 50054)")
    ] = None,
):
    """Start the contextunity.shield gRPC service"""
    import asyncio

    from contextunity.shield.service.server import serve as grpc_serve

    try:
        asyncio.run(grpc_serve(port=port))
    except KeyboardInterrupt:
        pass


def main(argv: list[str] | None = None) -> None:
    """contextshield main entry point."""
    if argv is not None:
        sys.argv = [sys.argv[0]] + argv
    app()


if __name__ == "__main__":
    main()
