from collections.abc import Generator
from pathlib import Path

import pytest
from contextunity.shield.config import reset_config

_TEST_MASTER_KEY = "JFCeRbIcHZiiaEMgWpSaX9fH8oiKyWpDFmoA3pw0yIY="


@pytest.fixture(autouse=True)
def reset_shield_config() -> Generator[None, None, None]:
    """Reset shield configuration before every test to prevent state leakage."""
    reset_config()
    yield
    reset_config()


@pytest.fixture
def local_shield_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Configure one isolated local Shield database for a CLI test."""
    db_path = tmp_path / "shield.db"
    monkeypatch.setenv("SHIELD_DB_PATH", str(db_path))
    monkeypatch.setenv("SHIELD_MASTER_KEY", _TEST_MASTER_KEY)
    return db_path
