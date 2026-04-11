"""contextshield — CLI for cu.shield security management.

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

import typer
from contextunity.core import get_contextunit_logger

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
    db_path = config.shield_db_path or "/opt/cu.shield/data/shield.db"
    master_key = config.shield_master_key

    if not master_key:
        print("⚠️  Warning: SHIELD_MASTER_KEY is not set. Private keys will be stored unencrypted.")

    return ShieldDB(db_path, master_key=master_key)


@app.command("project-create")
def project_create(
    project_id: str,
    services: str = typer.Option(None, help="Comma-separated list of services (brain,router,zero...)"),
    hmac_secret: str = typer.Option(None, help="Exact HMAC secret to use"),
):
    """Create project and generate PKI keys"""
    db = _get_shield_db()

    from contextunity.core.cli.mint import generate_hmac_secret

    SERVICE_PERMISSIONS_MAP = {
        "brain": ["brain:read", "brain:write", "trace:read", "trace:write", "memory:read", "memory:write"],
        "router": ["router:execute", "tools:register"],
        "worker": ["worker:execute", "worker:schedule"],
        "zero": ["zero:*"],
        "shield": ["shield:secrets:read", "shield:secrets:write"],
    }

    if hmac_secret:
        print("🛡️  Using provided HMAC secret.")
    else:
        hmac_secret = generate_hmac_secret(urlsafe=True)

    permissions = set()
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
    hmac_secret: str = typer.Option(None, help="Optional specific HMAC secret to set"),
):
    """Reset (regenerate) the HMAC secret for a project"""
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
    ttl: int = typer.Option(None, help="Set max TTL in seconds"),
    set_permissions: str = typer.Option(None, "--set", help="Comma-separated list of allowed permissions"),
    allow: str = typer.Option(None, help="Permissions to add"),
    deny: str = typer.Option(None, help="Permissions to remove"),
):
    """Manage project's token policy.

    Run this from the Shield service directory (e.g. /opt/contextunity/shield)
    so the CLI auto-loads .env with SHIELD_MASTER_KEY.
    """

    db = _get_shield_db()

    kwargs = {}
    if ttl:
        kwargs["max_ttl_seconds"] = ttl
    if set_permissions is not None:
        kwargs["only_permissions"] = set_permissions.split(",") if set_permissions else []
    if allow is not None:
        kwargs["add_allow"] = allow.split(",") if allow else []
    if deny is not None:
        kwargs["remove_allow"] = deny.split(",") if deny else []

    try:
        if not kwargs:
            policy = db.get_policy(project_id)
            if not policy:
                print(f"❌ Project '{project_id}' not found.")
                raise typer.Exit(1)
            print(f"📋 Current policy for '{project_id}':")
        else:
            policy = db.update_policy(project_id, **kwargs)
            print(f"✅ Policy updated locally for '{project_id}':")

        print(f"   Max TTL:         {policy.max_ttl_seconds} seconds")
        print(f"   Allowed:         {', '.join(policy.allowed_permissions) or '(none)'}")
    except ValueError as e:
        print(f"❌ Error: {e}")
        raise typer.Exit(1)


@app.command("create-view")
def create_view(hmac_secret: str = typer.Option(None, help="Exact HMAC secret to use")):
    """Create the 'contextview' project in Shield with predefined admin permissions"""
    db = _get_shield_db()

    permissions = [
        "brain:read",
        "trace:read",
        "memory:read",
        "admin:read",
        "admin:write",
        "zero:*",
        "worker:*",
    ]

    from contextunity.core.cli.mint import generate_hmac_secret

    if hmac_secret:
        print("🛡️  Using provided HMAC secret for contextview.")
    else:
        hmac_secret = generate_hmac_secret(urlsafe=True)

    try:
        record = db.create_project("contextview", hmac_secret=hmac_secret, permissions=permissions)

        print("\n✅ contextview project created successfully in Shield.")
        print(f"   Key ID (kid):    {record.kid}")
        print(f"   Permissions:     {', '.join(permissions)}")
        if record.hmac_secret:
            print(f"   HMAC Secret:     {record.hmac_secret}  <-- ADD TO VIEW .env AS CU_PROJECT_SECRET")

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
    from contextunity.shield.admin import rotate_master_key_db

    rotate_master_key_db()


@app.command("serve")
def serve(port: int = typer.Option(50054, help="Port to bind the gRPC service")):
    """Start the cu.shield gRPC service"""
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
