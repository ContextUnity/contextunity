"""Brain database script configuration regressions."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from services.brain.tests.database_script_support import (
    AlembicRecorder,
    UpgradeCall,
    load_initializer,
    run_script,
)

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"


def test_initializer_uses_canonical_postgres_dsn_through_real_alembic_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = AlembicRecorder()
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://canonical-dsn")

    load_initializer(SCRIPTS_DIR / "init_brain.py")((), upgrader=recorder.upgrade)

    assert recorder.upgrade_calls == [UpgradeCall(str(SCRIPTS_DIR.parent / "alembic.ini"), "head")]
    assert os.environ["POSTGRES_DSN"] == "postgresql://canonical-dsn"


def test_initializer_rejects_dsn_flag_through_real_argument_parser() -> None:
    result = run_script(SCRIPTS_DIR / "init_brain.py", "--dsn", "postgresql://flag-dsn")

    assert result.returncode == 2
    assert "--dsn" in result.stderr


def test_prune_blackboard_rejects_dsn_flag_through_real_argument_parser() -> None:
    """The prune target is resolved only from the canonical configuration."""
    result = run_script(SCRIPTS_DIR / "prune_blackboard.py", "--dsn", "postgresql://flag-dsn")

    assert result.returncode == 2
    assert "--dsn" in result.stderr
