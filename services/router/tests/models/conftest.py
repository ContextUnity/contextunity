"""Shared fixtures for model tests."""

from unittest.mock import patch

import pytest


@pytest.fixture(autouse=True)
def _mock_base_model_infra():
    """Mock brain events for model unit tests.

    BaseModel.generate() and stream() emit brain events automatically.
    Unit tests that exercise provider-level _generate/_stream don't have
    a live LangGraph callback context, so we mock the infrastructure.
    """
    with (
        patch("contextunity.router.modules.models.base._emit_brain_event"),
        patch("contextunity.router.modules.models.base._emit_usage_event"),
    ):
        yield
