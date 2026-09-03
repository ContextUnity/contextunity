"""The unreleased Brain schema has one canonical Alembic v1 baseline."""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

_VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
_BRAIN_ROOT = Path(__file__).resolve().parents[1]


def test_canonical_v1_baseline_is_discoverable() -> None:
    assert [path.name for path in _VERSIONS.glob("*.py")] == [
        "0001_brain_v1_baseline.py",
    ]


def test_baseline_is_current_root_without_downgrade() -> None:
    """The sole root revision has no historical chain or downgrade operation."""
    config = Config(str(_BRAIN_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BRAIN_ROOT / "migrations"))
    revisions = ScriptDirectory.from_config(config)

    baseline = revisions.get_revision("0001_brain_v1_baseline")

    assert baseline is not None
    assert baseline.down_revision is None
    assert revisions.get_current_head() == baseline.revision
    assert tuple(
        revision.revision for revision in revisions.iterate_revisions("heads", "base")
    ) == (baseline.revision,)
    assert not hasattr(baseline.module, "downgrade")
