"""Shared root-test fixtures and pytest options."""

from __future__ import annotations

import os

import pytest


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register the explicit live Brain/Postgres endpoint selector."""
    group = parser.getgroup("contextunity live infrastructure")
    group.addoption(
        "--brain-test-dsn",
        dest="brain_test_dsn",
        default=None,
        help="dedicated Postgres DSN for live Brain tests (defaults to BRAIN_TEST_DSN)",
    )


def resolve_brain_test_dsn(pytestconfig: pytest.Config) -> str:
    """Resolve the dedicated live-test endpoint from the sole test configuration seam.

    ``POSTGRES_DSN`` is runtime configuration, not a test selector. A live
    gate must fail instead of reporting skipped persistence coverage when the
    dedicated endpoint is absent.
    """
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


@pytest.fixture(scope="session")
def brain_test_dsn(pytestconfig: pytest.Config) -> str:
    """Expose the root-owned dedicated live Brain test endpoint."""
    return resolve_brain_test_dsn(pytestconfig)
