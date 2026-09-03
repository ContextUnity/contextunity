"""Local proof of the canonical Brain Alembic revision tree."""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

_BRAIN_ROOT = Path(__file__).resolve().parents[2]


def _assert_canonical_revision_tree() -> None:
    config = Config(str(_BRAIN_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BRAIN_ROOT / "migrations"))
    revisions = ScriptDirectory.from_config(config)
    baseline = revisions.get_revision("0001_brain_v1_baseline")
    assert revisions.get_current_head() == "0001_brain_v1_baseline"
    assert tuple(revision.revision for revision in revisions.walk_revisions()) == (
        "0001_brain_v1_baseline",
    )
    assert baseline is not None and baseline.down_revision is None


def test_alembic_revision_tree_is_exact() -> None:
    """The repository migration inventory is the exact canonical v1 chain."""
    _assert_canonical_revision_tree()
