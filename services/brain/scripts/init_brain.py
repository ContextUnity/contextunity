#!/usr/bin/env python3
"""Initialize Brain database schema from scratch.

Usage:
    # With uv (from contextunity.brain directory):
    uv run python -m scripts.init_brain

    # With env vars:
    BRAIN_DATABASE_URL=postgresql://brain:brain_dev@localhost:5433/brain \
    PGVECTOR_DIM=1536 uv run python -m scripts.init_brain

    # Or from docker-compose entrypoint:
    python -m scripts.init_brain && python -m contextunity.brain

This script is idempotent — safe to run multiple times.
All schema changes are owned by the Alembic migration chain.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path


async def init_brain(
    dsn: str,
) -> None:
    """Apply the canonical Alembic schema; runtime never owns lifecycle DDL."""
    from alembic import command
    from alembic.config import Config

    os.environ["BRAIN_DATABASE_URL"] = dsn
    alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))

    print("🧠 Applying Brain Alembic schema...")
    print(f"   DSN: {dsn.split('@')[-1] if '@' in dsn else '***'}")
    print(f"   Vector dim: {os.getenv('PGVECTOR_DIM', '1536')}")
    command.upgrade(alembic_config, "head")

    print("✅ Brain Alembic schema applied successfully!")


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize Brain database schema")
    parser.add_argument(
        "--dsn",
        default=None,
        help="Database URL (default: BRAIN_DATABASE_URL or DATABASE_URL env)",
    )
    args = parser.parse_args()

    dsn = args.dsn or os.getenv("BRAIN_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not dsn:
        print("❌ Error: Set BRAIN_DATABASE_URL or pass --dsn", file=sys.stderr)
        sys.exit(1)

    asyncio.run(init_brain(dsn))


if __name__ == "__main__":
    main()
