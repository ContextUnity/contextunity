"""Shared fixtures for ContextZero tests.

Provides EphemeralAES256Backend as the default encryption backend
so that MappingStore never falls back to PlaintextBackend in tests.
"""

from __future__ import annotations

import pytest
from contextzero.masking.encryption import EphemeralAES256Backend


@pytest.fixture
def encryption_backend() -> EphemeralAES256Backend:
    """Provide a real encryption backend for tests."""
    return EphemeralAES256Backend(key_ttl_seconds=3600)
