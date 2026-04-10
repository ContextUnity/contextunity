"""contextctl — CLI for cu.shield security management.

Key generation, token minting, revocation and key rotation operations.

Usage:
    python -m cu.shield.cli project-create my-project
    python -m cu.shield.cli project-list
    python -m cu.shield.cli project-rotate my-project
    python -m cu.shield.cli project-policy my-project --ttl 3600 --allow brain:read,tools:write
    python -m cu.shield.cli project-delete my-project
"""

from __future__ import annotations

import argparse
import sqlite3
import sys

import typer
from contextunity.core import get_context_unit_logger

logger = get_context_unit_logger(__name__)


# ── Project PKI Management (ShieldDB) ────────────────────────────


def _get_shield_db():
    """Load ShieldDB using ShieldConfig."""
    from contextunity.shield.config import load_shield_config
    from contextunity.shield.db import ShieldDB

    config = load_shield_config()
    db_path = config.shield_db_path or "/opt/cu.shield/data/shield.db"
    master_key = config.shield_master_key

    if not master_key:
        print("⚠️  Warning: SHIELD_MASTER_KEY is not set. Private keys will be stored unencrypted.")

    return ShieldDB(db_path, master_key=master_key)


def cmd_project_create(args: argparse.Namespace) -> None:
    """Create a new project and generate its Ed25519 keypair."""
    db = _get_shield_db()

    # Generate an HMAC secret for Shield authentication
    from contextunity.core.cli.mint import generate_hmac_secret
    from contextunity.shield.manifest import SERVICE_PERMISSIONS_MAP

    if args.hmac_secret:
        hmac_secret = args.hmac_secret
        print("🛡️  Using provided HMAC secret.")
    else:
        hmac_secret = generate_hmac_secret(urlsafe=True)

    permissions = set()
    if args.services:
        for s in args.services.split(","):
            if s.strip() in SERVICE_PERMISSIONS_MAP:
                permissions.update(SERVICE_PERMISSIONS_MAP[s.strip()])
            else:
                print(f"⚠️  Unknown service '{s}'. Skipping.")
    else:
        print(f"🛡️  Project Creation: Select services to grant access to for '{args.project_id}'")
        for service, perms in SERVICE_PERMISSIONS_MAP.items():
            if input(f"  \u27a4 Grant access to {service.upper()}? (y/N): ").strip().lower() == "y":
                permissions.update(perms)

    final_permissions = list(permissions)

    try:
        record = db.create_project(args.project_id, hmac_secret=hmac_secret, permissions=final_permissions)
        policy = db.get_policy(args.project_id)

        print(f"\n✅ Project '{args.project_id}' created successfully.")
        print(f"   Key ID (kid):    {record.kid}")
        print(f"   Algorithm:       {record.algorithm}")
        print(f"   Public Key:      {record.public_key_b64}")
        print(f"   Permissions:     {', '.join(final_permissions) or '(none)'}")
        print(f"   Default TTL:     {policy.max_ttl_seconds if policy else 'unknown'}s")
        if record.hmac_secret:
            print(f"   HMAC Secret:     {record.hmac_secret}  <-- ADD TO PROJECT .env AS CU_PROJECT_SECRET")

    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


def cmd_project_rotate(args: argparse.Namespace) -> None:
    """Rotate Ed25519 keypair for a project."""
    db = _get_shield_db()

    try:
        record = db.rotate_key(args.project_id)

        print(f"✅ Key rotated for '{args.project_id}'.")
        print(f"   New Key ID:      {record.kid}")
        print(f"   Rotation Count:  {record.rotation_count}")
        print(f"   New Public Key:  {record.public_key_b64}")

    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


def cmd_project_delete(args: argparse.Namespace) -> None:
    """Delete a project from Shield."""
    db = _get_shield_db()

    deleted = db.delete_project(args.project_id)
    if deleted:
        print(f"🗑️ Project '{args.project_id}' deleted successfully.")
    else:
        print(f"❌ Project '{args.project_id}' not found.")
        sys.exit(1)


def cmd_project_policy(args: argparse.Namespace) -> None:
    """Update project's policy (permissions and TTL)."""
    db = _get_shield_db()

    kwargs = {}
    if args.ttl:
        kwargs["max_ttl_seconds"] = args.ttl

    if args.set is not None:
        kwargs["only_permissions"] = args.set.split(",") if args.set else []

    if args.allow is not None:
        kwargs["add_allow"] = args.allow.split(",") if args.allow else []

    if args.deny is not None:
        kwargs["remove_allow"] = args.deny.split(",") if args.deny else []

    try:
        if not kwargs:
            policy = db.get_policy(args.project_id)
            if not policy:
                print(f"❌ Project '{args.project_id}' not found.")
                sys.exit(1)
            print(f"📋 Current policy for '{args.project_id}':")
        else:
            policy = db.update_policy(args.project_id, **kwargs)
            print(f"✅ Policy updated for '{args.project_id}':")

        print(f"   Max TTL:         {policy.max_ttl_seconds} seconds")
        print(f"   Allowed:         {', '.join(policy.allowed_permissions) or '(none)'}")

    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


def cmd_project_sync(args: argparse.Namespace) -> None:
    """Sync project policy from a manifest directory or file."""
    from pathlib import Path

    import yaml

    path = Path(args.manifest_path)
    if path.is_dir():
        path = path / "contextunity.project.yaml"

    if not path.exists():
        print(f"❌ Manifest not found at {path}")
        sys.exit(1)

    with open(path, "r", encoding="utf-8") as f:
        manifest_dict = yaml.safe_load(f)

    project_id = manifest_dict.get("project", {}).get("id")
    if not project_id:
        print("❌ Invalid manifest: missing project.id")
        sys.exit(1)

    from contextunity.shield.manifest import extract_permissions_from_manifest

    permissions = extract_permissions_from_manifest(manifest_dict)

    db = _get_shield_db()

    try:
        policy = db.get_policy(project_id)
        if policy:
            print(f"🔄 Synchronizing existing policy for '{project_id}'...")
            policy = db.update_policy(project_id, only_permissions=list(permissions))
            print(f"✅ Policy updated for '{project_id}':")
            print(f"   Max TTL:         {policy.max_ttl_seconds} seconds")
            print(f"   Allowed:         {', '.join(policy.allowed_permissions)}")
        else:
            if getattr(args, "hmac_secret", None):
                print(f"🔄 Auto-creating project '{project_id}' from manifest...")
                record = db.create_project(project_id, hmac_secret=args.hmac_secret, permissions=list(permissions))
                print(f"✅ Project '{project_id}' created successfully.")
                print(f"   Key ID (kid):    {record.kid}")
                print(f"   Permissions:     {', '.join(list(permissions)) or '(none)'}")
            else:
                print(
                    f"⚠️  Project '{project_id}' not found in ShieldDB. Expected auto-creation? Pass --hmac-secret to project-sync."
                )
                sys.exit(1)

    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


def cmd_create_view(args: argparse.Namespace) -> None:
    """Create the 'contextview' project in Shield with necessary admin permissions."""
    db = _get_shield_db()

    # contextview requires broad read/metrics permissions and agent config/admin capabilities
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

    if args.hmac_secret:
        hmac_secret = args.hmac_secret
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
        sys.exit(1)


def cmd_project_list(args: argparse.Namespace) -> None:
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


def cmd_rotate_master_key(args: argparse.Namespace) -> None:
    """Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY."""
    from contextunity.shield.config import load_shield_config
    from contextunity.shield.db import ShieldDB

    config = load_shield_config()
    db_path = config.shield_db_path or "/opt/cu.shield/data/shield.db"

    import getpass
    import os

    current_env_key = os.getenv("SHIELD_MASTER_KEY", config.shield_master_key)  # nosec
    prompt_text = (
        "Enter current OLD SHIELD_MASTER_KEY (press Enter to use from .env): "
        if current_env_key
        else "Enter current OLD SHIELD_MASTER_KEY: "
    )

    old_key = os.getenv("OLD_KEY") or getpass.getpass(prompt_text) or current_env_key  # nosec
    if not old_key:
        print("❌ Error: No OLD key provided and SHIELD_MASTER_KEY not found in environment.")
        return

    new_key = os.getenv("NEW_KEY") or getpass.getpass("Enter NEW SHIELD_MASTER_KEY: ")  # nosec
    if not new_key:
        print("❌ Error: New key cannot be empty.")
        return

    print(f"🔄 Rotating SHIELD_MASTER_KEY for DB: {db_path}")

    # 1. Open with old key
    old_db = ShieldDB(db_path, master_key=old_key)
    projects = old_db.list_projects()

    if not projects:
        print("✅ No projects to re-encrypt. You can just start using the new key.")
        return

    # 2. Extract plaintext keys using the old Fernet
    plaintext_data = {}
    for p in projects:
        # We need to decrypt them manually because `ShieldDB` doesn't expose plaintext private keys easily.
        conn = old_db._conn()
        row = conn.execute(
            "SELECT private_key_encrypted, hmac_secret_encrypted FROM project_keys WHERE project_id = ?",
            (p.project_id,),
        ).fetchone()
        conn.close()

        if row:
            enc_priv, enc_hmac = row
            # Use _fernet from old_db to decrypt
            dec_priv = old_db._fernet.decrypt(enc_priv) if old_db._fernet else enc_priv
            dec_hmac = old_db._fernet.decrypt(enc_hmac.encode()).decode() if enc_hmac and old_db._fernet else enc_hmac
            plaintext_data[p.project_id] = (dec_priv, dec_hmac)

    # 3. Create a temporary 'new_db' instance with the new key just for encryption
    from cryptography.fernet import Fernet

    new_fernet = Fernet(new_key.encode() if isinstance(new_key, str) else new_key)

    # 4. Update the database inline
    conn = sqlite3.connect(db_path)
    count = 0
    for pid, (dec_priv, dec_hmac) in plaintext_data.items():
        new_enc_priv = new_fernet.encrypt(dec_priv)
        new_enc_hmac = new_fernet.encrypt(dec_hmac.encode()).decode() if dec_hmac else None

        conn.execute(
            "UPDATE project_keys SET private_key_encrypted = ?, hmac_secret_encrypted = ? WHERE project_id = ?",
            (new_enc_priv, new_enc_hmac, pid),
        )
        count += 1
    conn.commit()
    conn.close()

    print(f"✅ Successfully re-encrypted {count} project records.")
    print("=====================================================")
    print("🔑 Update your infrastructure/ansible (vault_shield_master_key) with the NEW key!")


# ── Entry Point ──────────────────────────────────────────────────

app = typer.Typer(
    name="contextshield",
    help="contextunity.shield security management CLI",
    add_completion=False,
)


class SimpleArgs:
    pass


@app.command("project-delete")
def project_delete(project_id: str):
    """Delete a project from ShieldDB"""
    args = SimpleArgs()
    args.project_id = project_id
    cmd_project_delete(args)


@app.command("project-create")
def project_create(
    project_id: str,
    services: str = typer.Option(None, help="Comma-separated list of services (brain,router,zero...)"),
    hmac_secret: str = typer.Option(None, help="Exact HMAC secret to use"),
):
    """Create project and generate PKI keys"""
    args = SimpleArgs()
    args.project_id = project_id
    args.services = services
    args.hmac_secret = hmac_secret
    cmd_project_create(args)


@app.command("project-list")
def project_list():
    """List all registered projects in ShieldDB"""
    args = SimpleArgs()
    cmd_project_list(args)


@app.command("project-rotate")
def project_rotate(project_id: str):
    """Rotate project's PKI keys"""
    args = SimpleArgs()
    args.project_id = project_id
    cmd_project_rotate(args)


@app.command("rotate-master-key")
def rotate_master_key():
    """Re-encrypt the backend DB with a new master key"""
    args = SimpleArgs()
    cmd_rotate_master_key(args)


@app.command("project-policy")
def project_policy(
    project_id: str,
    ttl: int = typer.Option(None, help="Set max TTL in seconds"),
    set_permissions: str = typer.Option(None, "--set", help="Comma-separated list of allowed permissions"),
    allow: str = typer.Option(None, help="Permissions to add"),
    deny: str = typer.Option(None, help="Permissions to remove"),
):
    """Manage project's token policy"""
    args = SimpleArgs()
    args.project_id = project_id
    args.ttl = ttl
    args.set = set_permissions
    args.allow = allow
    args.deny = deny
    cmd_project_policy(args)


@app.command("project-sync")
def project_sync(manifest_path: str, hmac_secret: str = typer.Option(None, help="Optional existing HMAC secret")):
    """Parse project manifest and sync permissions automatically"""
    args = SimpleArgs()
    args.manifest_path = manifest_path
    args.hmac_secret = hmac_secret
    cmd_project_sync(args)


@app.command("create-view")
def create_view(hmac_secret: str = typer.Option(None, help="Exact HMAC secret to use")):
    """Create the 'contextview' project in Shield with predefined admin permissions"""
    args = SimpleArgs()
    args.hmac_secret = hmac_secret
    cmd_create_view(args)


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
        import sys

        sys.argv = [sys.argv[0]] + argv
    app()


if __name__ == "__main__":
    main()
