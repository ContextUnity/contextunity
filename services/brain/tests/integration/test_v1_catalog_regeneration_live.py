"""Live reproducibility proof for the packaged PostgreSQL v1 catalog artifact."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration_live
_DSN = (os.environ.get("BRAIN_TEST_DSN") or "").strip()
_BRAIN_ROOT = Path(__file__).resolve().parents[2]
_ARTIFACT = _BRAIN_ROOT / "src/contextunity/brain/storage/postgres/_schema_v1_catalog_artifact.json"


def test_clean_alembic_artifact_regeneration_is_byte_exact(tmp_path: Path) -> None:
    """A second disposable PostgreSQL 16 install reproduces the entire artifact."""
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")
    regenerated = tmp_path / "postgres-v1-catalog.json"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/generate_postgres_v1_catalog.py",
            "--dsn",
            _DSN,
            "--output",
            str(regenerated),
        ],
        cwd=_BRAIN_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert regenerated.read_bytes() == _ARTIFACT.read_bytes()
