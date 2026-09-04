"""Regression coverage for root pytest bootstrap isolation."""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

import pytest

_ROOT_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


class _NoNetworkSocket:
    """Fail if root bootstrap attempts network endpoint discovery."""

    @staticmethod
    def create_connection(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("ordinary pytest bootstrap must not probe TCP")


def test_ordinary_pytest_bootstrap_never_discovers_or_exports_brain_dsn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live endpoints must come only from pytest's explicit configuration seam."""
    monkeypatch.delenv("BRAIN_TEST_DSN", raising=False)
    monkeypatch.delenv("POSTGRES_DSN", raising=False)
    monkeypatch.setitem(sys.modules, "socket", _NoNetworkSocket())

    runpy.run_path(str(_ROOT_CONFTEST), run_name="_ordinary_pytest_bootstrap")

    assert "BRAIN_TEST_DSN" not in os.environ
    assert "POSTGRES_DSN" not in os.environ
