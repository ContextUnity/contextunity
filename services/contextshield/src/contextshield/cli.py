"""contextctl — CLI for ContextShield security management.

Key generation, token minting, revocation and key rotation operations.

Usage:
    python -m contextshield.cli project-create my-project
    python -m contextshield.cli project-list
    python -m contextshield.cli project-rotate my-project
    python -m contextshield.cli project-policy my-project --ttl 3600 --allow brain:read,tools:write
"""

from __future__ import annotations

import argparse
import sys

from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)


# ── Project PKI Management (ShieldDB) ────────────────────────────


def _get_shield_db():
    """Load ShieldDB using ShieldConfig."""
    from contextshield.config import load_shield_config
    from contextshield.db import ShieldDB

    config = load_shield_config()
    db_path = config.shield_db_path or "/opt/contextshield/data/shield.db"
    master_key = config.shield_master_key

    if not master_key:
        print("⚠️  Warning: SHIELD_MASTER_KEY is not set. Private keys will be stored unencrypted.")

    return ShieldDB(db_path, master_key=master_key)


def cmd_project_create(args: argparse.Namespace) -> None:
    """Create a new project and generate its Ed25519 keypair."""
    db = _get_shield_db()

    try:
        record = db.create_project(args.project_id)
        policy = db.get_policy(args.project_id)

        print(f"✅ Project '{args.project_id}' created successfully.")
        print(f"   Key ID (kid):    {record.kid}")
        print(f"   Algorithm:       {record.algorithm}")
        print(f"   Public Key:      {record.public_key_b64[:30]}... ({len(record.public_key_b64)} chars)")
        print(f"   Default TTL:     {policy.max_ttl_seconds if policy else 'unknown'}s")
        if record.hmac_secret:
            print(f"   HMAC Secret:     {record.hmac_secret[:5]}... (bound)")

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
        print(f"   New Public Key:  {record.public_key_b64[:30]}...")

    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


def cmd_project_policy(args: argparse.Namespace) -> None:
    """Update project's policy (permissions and TTL)."""
    db = _get_shield_db()

    kwargs = {}
    if args.ttl:
        kwargs["max_ttl_seconds"] = args.ttl

    if args.allow is not None:
        kwargs["only_permissions"] = args.allow.split(",") if args.allow else []

    if args.deny is not None:
        kwargs["deny_permission"] = args.deny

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
        print(f"   Denied:          {', '.join(policy.denied_permissions) or '(none)'}")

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


# ── Entry Point ──────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> None:
    """contextctl main entry point."""
    parser = argparse.ArgumentParser(
        prog="contextctl",
        description="ContextShield security management CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # project-create
    p_create = sub.add_parser("project-create", help="Create project and generate PKI keys")
    p_create.add_argument("project_id", help="Project identifier")

    # project-list
    sub.add_parser("project-list", help="List all registered projects in ShieldDB")

    # project-rotate
    p_rotate_proj = sub.add_parser("project-rotate", help="Rotate project's PKI keys")
    p_rotate_proj.add_argument("project_id", help="Project identifier")

    # project-policy
    p_policy = sub.add_parser("project-policy", help="Manage project's token policy")
    p_policy.add_argument("project_id", help="Project identifier")
    p_policy.add_argument("--ttl", type=int, help="Set max TTL in seconds")
    p_policy.add_argument("--allow", help="Comma-separated list of allowed permissions")
    p_policy.add_argument("--deny", help="Add a specific denied permission")

    args = parser.parse_args(argv)

    commands = {
        "project-create": cmd_project_create,
        "project-list": cmd_project_list,
        "project-rotate": cmd_project_rotate,
        "project-policy": cmd_project_policy,
    }

    commands[args.command](args)


if __name__ == "__main__":
    main()
