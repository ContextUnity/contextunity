"""Code Map review regressions by bounded behavioral seam."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from support.code_map_review import build_code_map, prepare_public_service

from contextunity.forge.workspace.code_map_verification_database import DatabaseGeneration
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceQueryTimeoutError,
    LocalEvidenceUnavailableError,
)
from contextunity.forge.workspace.identity import LocalWorkspace
from contextunity.forge.workspace.service import ast_grep_search


@pytest.mark.parametrize(
    ("failure", "propagates"),
    [
        (LocalEvidenceUnavailableError, False),
        (LocalEvidenceQueryTimeoutError, True),
    ],
    ids=["unavailable", "query-timeout"],
)
def test_ast_grep_preserves_structural_matches_when_enclosing_symbol_lookup_fails_on_exit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: type[LocalEvidenceUnavailableError],
    propagates: bool,
) -> None:
    from contextunity.forge.workspace import code_map_verification

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/ast_target.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    return None\n", encoding="utf-8")
    build_code_map(service)
    real_database_connection = code_map_verification.database_connection

    @contextmanager
    def database_connection_that_fails_on_exit(
        workspace: LocalWorkspace,
        *,
        expected: DatabaseGeneration | None = None,
    ) -> Generator[tuple[sqlite3.Connection, DatabaseGeneration], None, None]:
        with real_database_connection(workspace, expected=expected) as connection:
            yield connection
        raise failure()

    monkeypatch.setattr(
        code_map_verification,
        "database_connection",
        database_connection_that_fails_on_exit,
    )

    if propagates:
        with pytest.raises(LocalEvidenceQueryTimeoutError):
            ast_grep_search(construct="function", name="target", paths=["services/demo"])
        return

    result = ast_grep_search(construct="function", name="target", paths=["services/demo"])

    assert result.code_map_index_state == "stale"
    assert result.index_fingerprint == ""
    assert result.match_count == 1
    assert result.matches[0].path == "services/demo/ast_target.py"
    assert all(match.symbol is None for match in result.matches)
