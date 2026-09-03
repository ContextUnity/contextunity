#!/usr/bin/env python3
"""Initialize Brain database schema from scratch.

Usage:
    # With uv (from contextunity.brain directory):
    uv run python -m scripts.init_brain

    # With env vars:
    POSTGRES_DSN=postgresql://brain:brain_dev@localhost:5433/brain \
    PGVECTOR_DIM=768 uv run python -m scripts.init_brain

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
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from contextunity.core.config.env import read_credential
from dotenv import load_dotenv

if TYPE_CHECKING:
    from alembic.config import Config

type AlembicUpgrader = Callable[[Config, str], None]

env_file = Path(__file__).resolve().parents[1] / ".env"
if env_file.exists():
    load_dotenv(env_file)


def _upgrade_to_head(alembic_config: Config, revision: str) -> None:
    """Apply a revision through the production Alembic command boundary."""
    from alembic import command

    command.upgrade(alembic_config, revision)


async def init_brain(dsn: str, *, upgrader: AlembicUpgrader = _upgrade_to_head) -> None:
    """Apply the canonical Alembic schema; runtime never owns lifecycle DDL."""
    from alembic.config import Config

    os.environ["POSTGRES_DSN"] = dsn
    alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))

    print("🧠 Applying Brain Alembic schema...")
    print(f"   DSN: {dsn.split('@')[-1] if '@' in dsn else '***'}")
    print(f"   Vector dim: {os.getenv('PGVECTOR_DIM', '768')}")
    upgrader(alembic_config, "head")

    print("✅ Brain Alembic schema applied successfully!")


def main(
    argv: Sequence[str] | None = None,
    *,
    upgrader: AlembicUpgrader = _upgrade_to_head,
) -> None:
    """Initialize the schema from canonical configuration and explicit boundaries."""
    parser = argparse.ArgumentParser(description="Initialize Brain database schema")
    parser.parse_args(argv)

    dsn = read_credential("postgres_dsn")
    if not dsn:
        print("❌ Error: Set POSTGRES_DSN or postgres_dsn credential", file=sys.stderr)
        sys.exit(1)

    asyncio.run(init_brain(dsn, upgrader=upgrader))


if __name__ == "__main__":
    main()
