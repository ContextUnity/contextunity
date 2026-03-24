"""contextctl — CLI for ContextShield security management.

Key generation, token minting, revocation and key rotation operations.

Usage:
    python -m contextshield.cli project-create my-project
    python -m contextshield.cli project-list
    python -m contextshield.cli project-rotate my-project
    python -m contextshield.cli project-policy my-project --ttl 3600 --allow brain:read,tools:write
    python -m contextshield.cli project-delete my-project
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


SERVICE_PERMISSIONS_MAP = {
    "brain": ["brain:read", "brain:write"],
    "router": ["router:execute", "tools:register"],
    "worker": ["worker:execute", "worker:schedule"],
    "zero": ["zero:*"],
    "shield": ["shield:secrets:read", "shield:secrets:write"],
    "commerce": ["graph:commerce"],
    "medical": ["graph:medical"],
}


def cmd_project_create(args: argparse.Namespace) -> None:
    """Create a new project and generate its Ed25519 keypair."""
    db = _get_shield_db()

    # Generate an HMAC secret for Shield authentication
    from contextcore.cli.mint import generate_hmac_secret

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

    permissions = set()
    services_dict = manifest_dict.get("services", {})

    if services_dict.get("brain", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["brain"])
    if services_dict.get("router", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["router"])
    if services_dict.get("zero", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["zero"])
    if services_dict.get("worker", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["worker"])
    # Shield is fundamentally required for reading secrets payload bounds
    permissions.update(SERVICE_PERMISSIONS_MAP["shield"])

    router = manifest_dict.get("router", {})

    for tool in router.get("tools", []):
        tool_name = tool.get("name")
        if tool_name:
            permissions.add(f"tool:{tool_name}")

    # Derive graph from template mode
    graph = router.get("graph", {})
    template = graph.get("template")
    if template:
        if template in ["sql_analytics"] or "medical" in template:
            permissions.update(SERVICE_PERMISSIONS_MAP["medical"])
            # Requires Trace & Memory for historical states
            permissions.update(["trace:write", "trace:read", "memory:write", "memory:read", "graph:*"])
        elif template in ["news_writer", "product_writer"]:
            permissions.update(SERVICE_PERMISSIONS_MAP["commerce"])
            permissions.update(["trace:write", "trace:read", "memory:write", "memory:read", "graph:*"])
        else:
            permissions.add(f"graph:{template}")

    # Fallback missing things
    permissions.update(["graph:*"])  # Router generally needs access to dispatch various sub-graphs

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
            print(f"⚠️  Project '{project_id}' not found in ShieldDB. Expected auto-creation? Use project-create first.")
            sys.exit(1)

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

    # project-delete
    p_delete = sub.add_parser("project-delete", help="Delete a project from ShieldDB")
    p_delete.add_argument("project_id", help="Project identifier")

    # project-create
    p_create = sub.add_parser("project-create", help="Create project and generate PKI keys")
    p_create.add_argument("project_id", help="Project identifier")
    p_create.add_argument("--services", help="Comma-separated list of services to grant (brain,router,zero...)")

    # project-list
    sub.add_parser("project-list", help="List all registered projects in ShieldDB")

    # project-rotate
    p_rotate_proj = sub.add_parser("project-rotate", help="Rotate project's PKI keys")
    p_rotate_proj.add_argument("project_id", help="Project identifier")

    # project-policy
    p_policy = sub.add_parser("project-policy", help="Manage project's token policy")
    p_policy.add_argument("project_id", help="Project identifier")
    p_policy.add_argument("--ttl", type=int, help="Set max TTL in seconds")
    p_policy.add_argument("--set", help="Comma-separated list of allowed permissions (OVERWRITES ALL)")
    p_policy.add_argument("--allow", help="Comma-separated list of permissions to add")
    p_policy.add_argument("--deny", help="Comma-separated list of permissions to remove (revoke)")

    # project-sync
    p_sync = sub.add_parser("project-sync", help="Parse project manifest and sync permissions automatically")
    p_sync.add_argument("manifest_path", help="Path to project directory or contextunity.project.yaml")

    args = parser.parse_args(argv)

    commands = {
        "project-create": cmd_project_create,
        "project-list": cmd_project_list,
        "project-rotate": cmd_project_rotate,
        "project-policy": cmd_project_policy,
        "project-delete": cmd_project_delete,
        "project-sync": cmd_project_sync,
    }

    commands[args.command](args)


if __name__ == "__main__":
    main()
