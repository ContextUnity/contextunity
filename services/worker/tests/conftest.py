"""Pytest bootstrap for Worker service tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def reset_worker_signing_backend() -> Iterator[None]:
    """Keep the autonomous Worker backend isolated across randomized tests."""
    from contextunity.worker.core.brain_token import reset_brain_signing_backend

    reset_brain_signing_backend()
    yield
    reset_brain_signing_backend()
