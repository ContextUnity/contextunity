"""CLI script for ContextUnity security management (Open Source mode).

Provides commands to generate new HMAC secrets and rotate keys
for projects running without ContextShield.

Usage:
    python -m contextcore.cli.mint hmac
    python -m contextcore.cli.mint rotate <project_id> [--redis-url REDIS_URL]
"""

from __future__ import annotations

import argparse
import base64
import secrets
import sys

from contextcore.logging import get_context_unit_logger

logger = get_context_unit_logger(__name__)


def generate_hmac_secret(urlsafe: bool = False) -> str:
    """Generate a new 32-byte secure random secret for HMAC or Fernet."""
    raw = secrets.token_bytes(32)
    if urlsafe:
        return base64.urlsafe_b64encode(raw).decode("utf-8")
    return base64.b64encode(raw).decode("utf-8")


def cmd_hmac(args: argparse.Namespace) -> int:
    """Handle the 'hmac' subcommand."""
    secret = generate_hmac_secret()

    print("✅ ContextUnity HMAC Secret Generated")
    print("====================================")
    print("This secret is used for Zero-Trust project binding.")
    print("Keep it safe. Do NOT commit it to version control.\n")
    print("🔑 Add this to your project .env:")
    print(f"CU_PROJECT_SECRET={secret}")

    return 0


def cmd_shield(args: argparse.Namespace) -> int:
    """Handle the 'shield' subcommand."""
    # Fernet strict url-safe requirement
    secret = generate_hmac_secret(urlsafe=True)

    print("🛡️ ContextShield Master Key Generated")
    print("====================================")
    print("This secret is used to encrypt the Shield SQLite Database.")
    print("Keep it safe. Do NOT commit it to version control.\n")
    print("🔑 Add this to your ContextShield .env:")
    print(f"SHIELD_MASTER_KEY={secret}")

    return 0


def cmd_redis(args: argparse.Namespace) -> int:
    """Handle the 'redis' subcommand."""
    secret = generate_hmac_secret(urlsafe=True)

    print("🗄️ Redis Encryption Key Generated")
    print("====================================")
    print("This secret is used to encrypt project keys inside Redis.")
    print("Keep it safe. Do NOT commit it to version control.\n")
    print("🔑 Add this to your Router, Brain, and Worker .env files:")
    print(f"REDIS_SECRET_KEY={secret}")

    return 0


def cmd_rotate(args: argparse.Namespace) -> int:
    """Handle the 'rotate' subcommand."""
    print(f"🔄 Rotating keys for project: {args.project_id}")

    try:
        import contextcore.discovery as discovery
    except ImportError:
        print(
            "❌ Error: Redis project key management not yet fully implemented in discovery.py (Requires Phase 3).",
            file=sys.stderr,
        )
        return 1

    projects = discovery.get_registered_projects(redis_url=args.redis_url)
    target_p = next((p for p in projects if p.get("project_id") == args.project_id), None)

    if not target_p:
        print(f"❌ Error: Project '{args.project_id}' not found in Redis registry.", file=sys.stderr)
        return 1

    new_secret = generate_hmac_secret()
    owner_tenant = target_p.get("owner_tenant", "")
    tools = target_p.get("tools", [])

    success = discovery.register_project(
        project_id=args.project_id,
        owner_tenant=owner_tenant,
        tools=tools,
        redis_url=args.redis_url,
        project_secret=new_secret,
    )

    if success:
        print(f"✅ Successfully rotated HMAC secret for project '{args.project_id}'.")
        print("=====================================================")
        print("🔑 Provide the following new secret to the project:")
        print(f"CU_PROJECT_SECRET={new_secret}")
        return 0
    else:
        print("❌ Error: Failed to update Redis registry.", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    """Main entry point for security CLI."""
    parser = argparse.ArgumentParser(
        prog="python -m contextcore.cli.mint",
        description="ContextUnity Security Management CLI",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: hmac
    subparsers.add_parser("hmac", help="Generate a new CU_PROJECT_SECRET for Open Source authentication")

    # Subcommand: shield
    subparsers.add_parser("shield", help="Generate a new SHIELD_MASTER_KEY for ContextShield Enterprise")

    # Subcommand: redis
    subparsers.add_parser("redis", help="Generate a new REDIS_SECRET_KEY to encrypt project tokens in Redis")

    # Subcommand: rotate
    rotate_parser = subparsers.add_parser(
        "rotate", help="Rotate the active key for a project in Redis (admin operation)"
    )
    rotate_parser.add_argument("project_id", help="The project ID to rotate (e.g. 'nszu')")
    rotate_parser.add_argument("--redis-url", default="", help="Redis connection URL")

    args = parser.parse_args(argv)

    if args.command == "hmac":
        return cmd_hmac(args)
    elif args.command == "shield":
        return cmd_shield(args)
    elif args.command == "redis":
        return cmd_redis(args)
    elif args.command == "rotate":
        return cmd_rotate(args)

    return 1


if __name__ == "__main__":
    sys.exit(main())
