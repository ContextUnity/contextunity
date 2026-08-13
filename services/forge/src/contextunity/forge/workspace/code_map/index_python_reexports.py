from __future__ import annotations

import ast
from collections.abc import Callable

from .index_extract import PythonUnit
from .index_model import Facts


def resolve_package_reexports(
    units: list[PythonUnit],
    symbols: dict[str, str],
    facts: Facts,
    *,
    import_base: Callable[..., str | None],
) -> tuple[dict[str, str], dict[str, str]]:
    """Resolve finite, unambiguous explicit package re-exports to canonical symbols."""
    declarations: dict[str, set[str]] = {}
    for unit in units:
        if not _is_package_initializer(unit.path):
            continue
        for statement in unit.tree.body:
            if not isinstance(statement, ast.ImportFrom):
                continue
            base = import_base(unit.module, statement.module, statement.level, is_package=True)
            if base is None:
                continue
            for alias in statement.names:
                if alias.name == "*":
                    continue
                exported = f"{unit.module}.{alias.asname or alias.name}"
                if exported in symbols:
                    continue
                imported = f"{base}.{alias.name}" if base else alias.name
                declarations.setdefault(exported, set()).add(imported)

    resolved = dict(symbols)
    pending = dict(declarations)
    while pending:
        progress = False
        for exported in sorted(pending):
            imported_names = pending[exported]
            if not all(name in resolved for name in imported_names):
                continue
            target_ids = {resolved[name] for name in imported_names}
            del pending[exported]
            if len(target_ids) == 1:
                resolved[exported] = next(iter(target_ids))
                progress = True
        if not progress:
            break

    aliases = {name: node_id for name, node_id in resolved.items() if name not in symbols}
    canonical = {name: facts.nodes[node_id].qualname for name, node_id in aliases.items()}
    return aliases, canonical


def _is_package_initializer(path: str) -> bool:
    return path == "__init__.py" or path.endswith("/__init__.py")
