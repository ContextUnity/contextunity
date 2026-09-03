"""Conductor unit fixtures — pin catalog allowlist to monorepo package root."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# services/router/tests/unit/conductor → contextunity package root
_REPO_ROOT = Path(__file__).resolve().parents[5]


def pytest_configure(config: pytest.Config) -> None:
    os.environ.setdefault("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(_REPO_ROOT))


@pytest.fixture(name="_conductor_catalog_roots", autouse=True)
def conductor_catalog_roots(monkeypatch: pytest.MonkeyPatch) -> None:
    """Always restore default roots (tests may temporarily empty/override env)."""
    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(_REPO_ROOT))
