"""Import-direction guard for Code Map snapshot construction."""

from __future__ import annotations

from pathlib import Path

from contextunity.forge.workspace.code_map import index_queries


def test_code_map_modules_do_not_import_snapshot_owners() -> None:
    """Keep disposable snapshot construction outside read-only query owners."""
    code_map = Path(index_queries.__file__).parent
    snapshot_owners = (
        "from contextunity.forge.workspace.source_snapshot import",
        "from .snapshot_cache import",
    )
    offenders: list[str] = []
    for path in sorted(code_map.glob("index_query_*.py")):
        source = path.read_text(encoding="utf-8")
        if any(owner in source for owner in snapshot_owners):
            offenders.append(path.name)
    assert offenders == []
