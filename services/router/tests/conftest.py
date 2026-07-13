from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# Multi-root monorepo collection: keep local packages (e.g. unit.conductor) importable.
_TESTS_DIR = Path(__file__).resolve().parent
_tests_dir = str(_TESTS_DIR)
if _tests_dir not in sys.path:
    sys.path.insert(0, _tests_dir)

# services/router/tests → contextunity package root
_ROUTER_PACKAGE_ROOT = Path(__file__).resolve().parents[3]


def pytest_configure(config: pytest.Config) -> None:
    """Pin catalog allowlist for the whole test process (env-only roots).

    Module-scoped fixtures load the catalog before function-scoped monkeypatch
    autouse runs, so setdefault here — not only in a function fixture.
    """
    os.environ.setdefault("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(_ROUTER_PACKAGE_ROOT))


@pytest.fixture(autouse=True)
def _disable_langfuse_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Globally disable Langfuse tracing during tests to avoid accidental reporting."""
    import contextunity.router.modules.observability.langfuse as lf

    monkeypatch.setattr(lf, "_enabled", lambda *args, **kwargs: False)


@pytest.fixture(autouse=True)
def _isolate_shared_security_config(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Give each Router test an explicit bootstrap secret and fresh shared config."""
    from contextunity.core.config import reset_core_config

    monkeypatch.setenv("CU_PROJECT_SECRET", "bootstrap-secret")
    reset_core_config()
    yield
    reset_core_config()
