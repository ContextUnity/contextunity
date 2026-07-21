"""Finite-timeout contract for the serial pytest gate."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_GATE = _REPO_ROOT / "scripts" / "hooks" / "run-pytest-gate.sh"


@pytest.mark.parametrize("value", ["0", "-1", "not-a-number"])
def test_pytest_gate_rejects_nonpositive_or_malformed_timeout(value: str) -> None:
    environment = os.environ | {"CU_PYTEST_TIMEOUT_SECONDS": value}
    result = subprocess.run(
        ["bash", str(_GATE)],
        cwd=_REPO_ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert "CU_PYTEST_TIMEOUT_SECONDS must be a positive integer" in result.stderr
