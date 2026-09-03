"""Shared typed setup and JSON assertions for bounded Code Map query tests."""

from __future__ import annotations

from pathlib import Path

from contextunity.core.types import JsonDict, is_json_dict

from contextunity.forge.jobs.contracts import EnqueueResult
from contextunity.forge.workspace.identity import LocalWorkspace


def prepare_current_query_workspace(root: Path) -> LocalWorkspace:
    """Build the minimal indexed workspace used by currentness query tests."""
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map import index_builder

    source = root / "services/demo/runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> str:\n    return 'current'\n", encoding="utf-8")
    workspace = LocalWorkspace(root, root, root / ".cache", "current-query-bounds")
    index_builder.build(root, code_map_currentness.index_database(workspace), force=True)
    return workspace


def verified_query_enqueue(*_args: object, **_kwargs: object) -> EnqueueResult:
    """Reject refresh scheduling from a query with already-proven currentness."""
    raise AssertionError("a verified current query must not enqueue refresh work")


def json_object(value: object, field: str) -> JsonDict:
    """Narrow a response field to the JSON-object contract asserted by a test."""
    if not is_json_dict(value):
        raise AssertionError(f"{field} must be a JSON object")
    return value
