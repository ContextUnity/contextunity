"""Shared fixtures for contextunity.zero tests.

Provides EphemeralAES256Backend as the default encryption backend
so that MappingStore never falls back to PlaintextBackend in tests.
"""

from __future__ import annotations

import pytest
from contextunity.zero.masking.encryption import EphemeralAES256Backend


@pytest.fixture
def encryption_backend() -> EphemeralAES256Backend:
    """Provide a real encryption backend for tests."""
    return EphemeralAES256Backend(key_ttl_seconds=3600)


@pytest.fixture(autouse=True)
def reset_zero_config():
    """Reset zero configuration before every test to prevent state leakage."""
    from contextunity.zero.config import reset_config

    reset_config()
    yield
    reset_config()
