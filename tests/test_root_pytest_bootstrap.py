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


def test_ordinary_pytest_bootstrap_blocks_operator_dotenv(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Ordinary lanes do not inherit a local operator `.env` file."""
    from contextunity.core.config.env import load_dotenv_chain

    probe_name = "CU_TEST_DOTENV_ISOLATION_PROBE"
    _ = (tmp_path / ".env").write_text(f"{probe_name}=loaded\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CU_TEST_ALLOW_DOTENV", raising=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.delenv(probe_name, raising=False)

    runpy.run_path(str(_ROOT_CONFTEST), run_name="_ordinary_pytest_bootstrap")
    load_dotenv_chain()

    assert os.environ["PYTHON_DOTENV_DISABLED"] == "1"
    assert probe_name not in os.environ


def test_explicit_live_opt_in_allows_operator_dotenv(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Live lanes can explicitly load a local operator `.env` file."""
    from contextunity.core.config.env import load_dotenv_chain

    probe_name = "CU_TEST_DOTENV_LIVE_PROBE"
    _ = (tmp_path / ".env").write_text(f"{probe_name}=loaded\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CU_TEST_ALLOW_DOTENV", "1")
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.delenv(probe_name, raising=False)

    runpy.run_path(str(_ROOT_CONFTEST), run_name="_live_pytest_bootstrap")
    load_dotenv_chain()

    assert "PYTHON_DOTENV_DISABLED" not in os.environ
    assert os.environ[probe_name] == "loaded"
