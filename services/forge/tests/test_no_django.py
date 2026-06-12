"""Ensure no Django imports exist in the forge service source tree."""

from __future__ import annotations

import subprocess
from pathlib import Path


def test_no_django_imports() -> None:
    src = Path(__file__).resolve().parents[1] / "src"
    r = subprocess.run(
        ["grep", "-rn", "import django", str(src)],
        capture_output=True,
        text=True,
    )
    # grep exit 1 == no matches (good). Any matched line is a failure.
    assert r.returncode == 1, f"Django imports found:\n{r.stdout}"
