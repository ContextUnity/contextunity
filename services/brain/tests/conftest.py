"""Pytest bootstrap for Brain service tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore

TESTS_DIR = Path(__file__).resolve().parent
tests_dir = str(TESTS_DIR)

if tests_dir not in sys.path:
    sys.path.insert(0, tests_dir)


@pytest.fixture(scope="session")
def brain_test_dsn(pytestconfig: pytest.Config) -> str:
    """Resolve the explicit Brain test endpoint for service-root pytest runs.

    A monorepo-root run may provide ``--brain-test-dsn``; direct Brain service
    runs rely only on the dedicated ``BRAIN_TEST_DSN`` environment contract.
    ``POSTGRES_DSN`` remains production runtime configuration and is never a
    live-test fallback.
    """
    try:
        configured = pytestconfig.getoption("brain_test_dsn")
    except ValueError:
        configured = None
    value = (configured or os.environ.get("BRAIN_TEST_DSN") or "").strip()
    if not value:
        pytest.skip("BRAIN_TEST_DSN not set — skipping live-Postgres Brain test")
    return value


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqliteBrainStore:
    return SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> PostgresBrainStore:
    from postgres_test_store import migrated_postgres_store

    schema = f"backend_contract_{uuid4().hex}"
    async with migrated_postgres_store(brain_test_dsn, schema) as store:
        yield store
