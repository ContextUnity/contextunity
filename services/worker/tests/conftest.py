"""Pytest bootstrap for Worker service tests."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# Multi-root monorepo collection does not put this directory on sys.path under
# importlib mode; local helpers (memory_synthesis_helpers, …) live here.
_TESTS_DIR = Path(__file__).resolve().parent
_tests_dir = str(_TESTS_DIR)
if _tests_dir not in sys.path:
    sys.path.insert(0, _tests_dir)


@pytest.fixture(autouse=True)
def _reset_worker_signing_backend() -> Iterator[None]:
    """Keep the autonomous Worker backend isolated across randomized tests."""
    from contextunity.worker.core.brain_token import reset_brain_signing_backend

    reset_brain_signing_backend()
    yield
    reset_brain_signing_backend()
