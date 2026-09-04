"""Router test bootstrap."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# Multi-root monorepo collection: keep local packages (e.g. unit.conductor) importable.
_TESTS_DIR = Path(__file__).resolve().parent / "tests"
_tests_dir = str(_TESTS_DIR)
if _tests_dir not in sys.path:
    sys.path.insert(0, _tests_dir)

# services/router → contextunity package root
_ROUTER_PACKAGE_ROOT = Path(__file__).resolve().parents[2]

# Test modules import these support plugins before pytest processes their
# module-level ``pytest_plugins`` declarations. Mark them for rewrite from the
# Router root conftest, which is loaded before any Router test module.
pytest.register_assert_rewrite(
    "unit.cortex.persistence_mixin_test_support",
    "tests.unit.conductor.cost_aware_selection_support",
)


def pytest_configure(config: pytest.Config) -> None:
    """Pin catalog allowlist for the whole test process (env-only roots).

    Module-scoped fixtures load the catalog before function-scoped monkeypatch
    autouse runs, so setdefault here — not only in a function fixture.
    """
    os.environ.setdefault("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(_ROUTER_PACKAGE_ROOT))
    # Unit collection imports a few Router modules before function fixtures.
    # Keep the live repository config from enabling a Redis-dependent runtime
    # feature in the Redis-isolated unit lane; feature tests opt in explicitly.
    os.environ.setdefault("CU_ROUTER_MEMORY_AUTO_EXTRACT_ENABLED", "0")


@pytest.fixture(autouse=True, name="_isolate_shared_security_config")
def isolate_shared_security_config(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give each Router test explicit auth roots and deterministic feature gates."""
    from contextunity.core.config import reset_core_config

    from contextunity.router.core.config import reset_core_config as reset_router_config

    monkeypatch.setenv("CU_PLATFORM_SECRET", "bootstrap-secret")
    monkeypatch.setenv("CU_PROJECT_SECRET", "bootstrap-secret")
    monkeypatch.setenv("CU_ROUTER_MEMORY_AUTO_EXTRACT_ENABLED", "0")
    reset_core_config()
    reset_router_config()
    yield
    reset_router_config()
    reset_core_config()
