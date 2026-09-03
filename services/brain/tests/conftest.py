"""Pytest bootstrap for Brain service tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.fixture(scope="session", name="brain_test_dsn")
def brain_test_dsn_fixture(pytestconfig: pytest.Config) -> str:
    """Bind the root-owned live endpoint resolver for legacy Brain tests."""
    try:
        configured = pytestconfig.getoption("brain_test_dsn")
    except ValueError:
        configured = None
    value = (configured or os.environ.get("BRAIN_TEST_DSN") or "").strip()
    if value:
        return value
    if os.environ.get("CU_REQUIRE_LIVE") == "1":
        pytest.fail("BRAIN_TEST_DSN is required when CU_REQUIRE_LIVE=1")
    pytest.skip("BRAIN_TEST_DSN not set — skipping live-Postgres Brain test")


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqliteBrainStore:
    return SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
