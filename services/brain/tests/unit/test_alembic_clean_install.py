"""The unreleased Brain schema has one canonical Alembic baseline."""

from __future__ import annotations

from pathlib import Path

_VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"


def test_only_v1_baseline_migration_is_discoverable() -> None:
    assert [path.name for path in _VERSIONS.glob("*.py")] == ["0001_brain_v1_baseline.py"]


def test_baseline_has_no_downgrade_or_legacy_conversion() -> None:
    source = (_VERSIONS / "0001_brain_v1_baseline.py").read_text(encoding="utf-8")
    assert 'revision = "0001_brain_v1_baseline"' in source
    assert "down_revision = None" in source
    assert "def downgrade" not in source
    assert "ALTER TABLE" not in source
    assert "UPDATE " not in source
