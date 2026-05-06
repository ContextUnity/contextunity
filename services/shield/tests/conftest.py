import pytest
from contextunity.shield.config import reset_config


@pytest.fixture(autouse=True)
def reset_shield_config():
    """Reset shield configuration before every test to prevent state leakage."""
    reset_config()
    yield
    reset_config()
