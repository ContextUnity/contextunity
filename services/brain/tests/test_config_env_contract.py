"""Brain config environment contract regressions."""

from __future__ import annotations

from contextunity.brain.core.config import get_core_config, reset_core_config


def test_brain_database_url_is_canonical(monkeypatch):
    """BRAIN_DATABASE_URL is canonical; generic DATABASE_URL must not override it."""
    reset_core_config()
    monkeypatch.setenv("BRAIN_DATABASE_URL", "brain-specific")
    monkeypatch.setenv("DATABASE_URL", "generic")

    cfg = get_core_config()

    assert cfg.database_url == "brain-specific"
    reset_core_config()
