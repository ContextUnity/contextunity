#!/usr/bin/env python3
"""Prune expired Blackboard records from an operator shell.

Local/in-process Brain starts its own Blackboard janitor. This script is the
operator counterpart for service deployments, manual maintenance, or an
external scheduler. Safe to run repeatedly; deletion is idempotent.

Usage:
    # All tenants:
    POSTGRES_DSN=postgresql://... uv run python -m scripts.prune_blackboard

    # Single tenant:
    POSTGRES_DSN=postgresql://... uv run python -m scripts.prune_blackboard --tenant contextmed

    # Optional external schedule (every 5 minutes):
    */5 * * * * cd /path/to/services/brain && POSTGRES_DSN=... uv run python -m scripts.prune_blackboard
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from contextunity.core.config.env import read_credential
from dotenv import load_dotenv

env_file = Path(__file__).resolve().parents[1] / ".env"
if env_file.exists():
    load_dotenv(env_file)


async def prune_blackboard(dsn: str, *, tenant_id: str | None) -> int:
    """Delete expired Blackboard records; return the number deleted."""
    from contextunity.brain.storage.postgres import PostgresBrainStore

    store = PostgresBrainStore(dsn=dsn)
    try:
        deleted = await store.prune_expired_blackboard(tenant_id=tenant_id)
        print(f"Blackboard prune: deleted={deleted} tenant={tenant_id or 'all'}")
        return deleted
    finally:
        await store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Prune expired Blackboard records")
    parser.add_argument(
        "--tenant",
        default=None,
        help="Prune only this tenant (default: all tenants)",
    )
    args = parser.parse_args()

    dsn = read_credential("postgres_dsn")
    if not dsn:
        print("Error: Set POSTGRES_DSN", file=sys.stderr)
        sys.exit(1)

    asyncio.run(prune_blackboard(dsn, tenant_id=args.tenant))


if __name__ == "__main__":
    main()
