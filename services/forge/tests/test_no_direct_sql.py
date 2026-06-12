"""Ensure no direct DB config calls (brain_db / set_config tenant) exist in the forge src tree."""

from __future__ import annotations

import subprocess
from pathlib import Path


def test_no_direct_sql_patterns() -> None:
    src = Path(__file__).resolve().parents[1] / "src"
    r = subprocess.run(
        ["grep", "-rEn", r"brain_db|set_config.*current_tenant", str(src)],
        capture_output=True,
        text=True,
    )
    # grep exit 1 == no matches (good). Any matched line is a failure.
    assert r.returncode == 1, f"Direct SQL/DB config patterns found:\n{r.stdout}"
