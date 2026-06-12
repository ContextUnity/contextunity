"""Architecture guard: Forge must not mint service tokens locally."""

from __future__ import annotations

import re
from pathlib import Path

_CALL_PATTERNS = (
    re.compile(r"\bmint_service_token\s*\("),
    re.compile(r"\bget_brain_service_token\s*\("),
    re.compile(r"from contextunity\.core\.tokens import .*mint_service_token"),
)


def test_forge_src_has_no_local_token_mint() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "contextunity" / "forge"
    offenders: list[str] = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for pattern in _CALL_PATTERNS:
            if pattern.search(text):
                offenders.append(f"{path.relative_to(root)}: {pattern.pattern}")
    assert offenders == [], "Forbidden token mint in forge/: " + ", ".join(offenders)
