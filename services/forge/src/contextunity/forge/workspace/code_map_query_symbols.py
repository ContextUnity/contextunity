"""Current-snapshot Code Map source-coordinate symbol resolution."""

from __future__ import annotations

import sqlite3
from contextvars import ContextVar
from typing import cast

from contextunity.core.types import JsonDict

from . import code_map_currentness, code_map_request, code_map_verification
from .code_map import index_inventory
from .code_map_request import QueryRequest
from .contracts import CodeMapIndexState
from .exceptions import LocalEvidenceQueryTimeoutError, LocalEvidenceUnavailableError
from .identity import LocalWorkspace

QUERY_PROGRESS_OPCODES = 1_000
REQUEST_CONTROL = cast(
    ContextVar[QueryRequest | None], getattr(code_map_request, "_REQUEST_CONTROL")
)


def enclosing_symbols(
    workspace: LocalWorkspace,
    coordinates: list[tuple[str, int, int]],
) -> tuple[CodeMapIndexState, str, list[JsonDict | None]]:
    """Resolve smallest exact current graph symbols enclosing source coordinates."""
    request = REQUEST_CONTROL.get() or QueryRequest()
    deadline = request.deadline
    database = code_map_currentness.index_database(workspace)
    try:
        source_revision = code_map_currentness.source_revision(
            workspace.root, database, check=deadline.require_remaining
        )
    except (OSError, LocalEvidenceUnavailableError):
        return "stale", "", [None] * len(coordinates)
    if not database.is_file():
        return "missing", "", [None] * len(coordinates)
    results: list[JsonDict | None] = []
    try:
        with code_map_verification.database_connection(workspace) as (connection, _generation):
            request.bind(connection)
            connection.set_progress_handler(deadline.progress, QUERY_PROGRESS_OPCODES)
            try:
                with connection:
                    connection.execute("BEGIN")
                    deadline.require_remaining()
                    revision_kind, revision = source_revision
                    verified, index_state = code_map_currentness.current_in_snapshot(
                        connection,
                        digest=revision if revision_kind == "corpus" else None,
                        version=index_inventory.INDEX_VERSION,
                        root=workspace.root.resolve(),
                        git_fingerprint=revision if revision_kind == "worktree" else None,
                        check=deadline.require_remaining,
                    )
                    if verified is None:
                        return index_state, "", [None] * len(coordinates)
                    connection.row_factory = sqlite3.Row
                    fingerprint = str(verified["corpus_hash"])
                    for path, start_line, end_line in coordinates:
                        deadline.require_remaining()
                        row = connection.execute(
                            "SELECT * FROM nodes WHERE path = ? "
                            "AND coalesce(json_extract(details, '$.source_start_line'), line) <= ? "
                            "AND end_line >= ? AND kind IN ('class', 'function', 'test') "
                            "ORDER BY (end_line - "
                            "coalesce(json_extract(details, '$.source_start_line'), line)), "
                            "line DESC, id LIMIT 1",
                            (path, start_line, end_line),
                        ).fetchone()
                        if row is None:
                            results.append(None)
                            continue
                        kind = str(row["kind"])
                        selector_kind = "function" if kind == "test" else kind
                        results.append(
                            {
                                "selector": f"{selector_kind}:{row['qualname']}",
                                "kind": kind,
                                "name": str(row["name"]),
                                "qualname": str(row["qualname"]),
                                "path": str(row["path"]),
                                "line": int(row["line"]),
                                "end_line": int(row["end_line"]),
                            }
                        )
                    deadline.require_remaining()
                    try:
                        source_changed = (
                            code_map_currentness.source_revision(
                                workspace.root, database, check=deadline.require_remaining
                            )
                            != source_revision
                        )
                    except (OSError, LocalEvidenceUnavailableError):
                        return "stale", "", [None] * len(coordinates)
                    if source_changed:
                        return "stale", fingerprint, [None] * len(coordinates)
            finally:
                connection.set_progress_handler(None, 0)
                request.unbind(connection)
    except LocalEvidenceQueryTimeoutError:
        raise
    except LocalEvidenceUnavailableError:
        return "stale", "", [None] * len(coordinates)
    except sqlite3.Error as error:
        if deadline.progress():
            raise LocalEvidenceQueryTimeoutError() from error
        return "invalid", "", [None] * len(coordinates)
    return "current", fingerprint, results
