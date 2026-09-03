from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core.types import JsonDict, is_json_dict
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.identity import LocalWorkspace


def test_attach_source_context_bounds_include_both_sides_of_python_symbols(tmp_path: Path) -> None:
    """Keep symbol capture bounded separately from requested trailing context."""
    from contextunity.forge.workspace.code_map import index_queries
    from contextunity.forge.workspace.code_map_inspection import attach_source

    lines = [*(f"# before-{line}" for line in range(1, 40))]
    lines.extend(("def target() -> int:", "    return 1"))
    lines.extend(f"# after-{line}" for line in range(42, 101))
    write_test_file(tmp_path, "services/demo/runtime.py", "\n".join(lines) + "\n")
    cache = tmp_path / ".cache"
    database = cache / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-inspect-context",
    )
    expected = {
        0: (40, 41),
        1: (39, 42),
        2: (38, 43),
        30: (10, 71),
        32: (8, 73),
    }

    last_source: JsonDict | None = None
    with sqlite3.connect(database) as connection:
        for context_lines, (start_line, end_line) in expected.items():
            inspected = index_queries.inspect_symbol(connection, "function:target")
            assert is_json_dict(inspected)
            result = attach_source(
                connection,
                workspace,
                inspected,
                context_lines=context_lines,
            )
            source_value = result["source"]
            assert is_json_dict(source_value)
            source = source_value
            assert (source["start_line"], source["end_line"]) == (start_line, end_line)
            content = source["content"]
            assert isinstance(content, str)
            assert content.splitlines()[0] == lines[start_line - 1]
            assert content.splitlines()[-1] == lines[end_line - 1]
            last_source = source

    assert last_source is not None
    last_content = last_source["content"]
    assert isinstance(last_content, str)
    assert "# before-38" in last_content
    assert "# after-43" in last_content
