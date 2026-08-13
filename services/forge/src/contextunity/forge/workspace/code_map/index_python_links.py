from __future__ import annotations

import ast
from collections.abc import Iterable

from .index_extract import FunctionBody, FunctionFact, PythonUnit, searchable_python_content
from .index_model import Edge, Facts, Node
from .index_python_calls import composed_client_methods, link_function_body
from .index_python_reexports import resolve_package_reexports


def link_python(
    units: list[PythonUnit],
    functions: list[FunctionFact],
    module_ids: dict[str, str],
    facts: Facts,
) -> None:
    symbol_candidates: dict[str, list[str]] = {}
    for node in facts.nodes.values():
        if node.kind in {"class", "function", "test"}:
            symbol_candidates.setdefault(node.qualname, []).append(node.id)
    by_qualname = {name: ids[0] for name, ids in symbol_candidates.items() if len(ids) == 1}
    reexported_symbols, canonical_reexports = resolve_package_reexports(
        units, by_qualname, facts, import_base=_import_base
    )
    symbols = {**by_qualname, **reexported_symbols}
    rpc_nodes: dict[str, list[str]] = {}
    for node in facts.nodes.values():
        if node.kind == "rpc":
            rpc_nodes.setdefault(node.name, []).append(node.id)
    unique_rpcs = {name: ids[0] for name, ids in rpc_nodes.items() if len(ids) == 1}
    qualified_rpcs: dict[tuple[str, str], list[str]] = {}
    for node in facts.nodes.values():
        if node.kind != "rpc":
            continue
        service = node.details.get("service")
        if isinstance(service, str) and service:
            qualified_rpcs.setdefault((service, node.name), []).append(node.id)
    function_by_id = {fact.node_id: fact for fact in functions}
    for fact in functions:
        facts.searchable(fact.node_id, searchable_python_content(fact.node))
    aliases_by_module = {
        unit.module: _imports(unit, module_ids, symbols, facts) for unit in units
    }
    composed_methods = composed_client_methods(units, functions, aliases_by_module)
    _class_relations(units, aliases_by_module, symbols, functions, facts)
    for fact in functions:
        if _is_handler(fact) and fact.name in unique_rpcs:
            facts.edge(
                Edge(
                    unique_rpcs[fact.name],
                    fact.node_id,
                    "handles",
                    fact.path,
                    fact.line,
                    fact.qualname,
                )
            )
        _decorators(fact, facts)
        function_aliases = {
            **aliases_by_module[fact.module],
            **_function_imports(fact, module_ids, symbols, facts),
        }
        link_function_body(
            fact,
            function_aliases,
            symbols,
            unique_rpcs,
            qualified_rpcs,
            function_by_id,
            composed_methods,
            canonical_reexports,
            facts,
        )


def _imports(
    unit: PythonUnit,
    module_ids: dict[str, str],
    symbols: dict[str, str],
    facts: Facts,
) -> dict[str, str]:
    return _import_aliases(
        unit.tree.body,
        module=unit.module,
        is_package=unit.path.endswith("/__init__.py") or unit.path == "__init__.py",
        module_ids=module_ids,
        symbols=symbols,
        facts=facts,
        owner_id=unit.module_id,
        path=unit.path,
    )


def _function_imports(
    fact: FunctionFact,
    module_ids: dict[str, str],
    symbols: dict[str, str],
    facts: Facts,
) -> dict[str, str]:
    body = FunctionBody()
    for statement in fact.node.body:
        body.visit(statement)
    return _import_aliases(
        (item for item in body.nodes if isinstance(item, (ast.Import, ast.ImportFrom))),
        module=fact.module,
        is_package=False,
        module_ids=module_ids,
        symbols=symbols,
        facts=facts,
        owner_id=fact.node_id,
        path=fact.path,
    )


def _import_aliases(
    statements: Iterable[ast.stmt],
    *,
    module: str,
    is_package: bool,
    module_ids: dict[str, str],
    symbols: dict[str, str],
    facts: Facts,
    owner_id: str,
    path: str,
) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for item in statements:
        if isinstance(item, ast.Import):
            for alias in item.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name
                if target := module_ids.get(alias.name):
                    facts.edge(
                        Edge(owner_id, target, "imports", path, item.lineno, alias.name)
                    )
        elif isinstance(item, ast.ImportFrom):
            base = _import_base(
                module,
                item.module,
                item.level,
                is_package=is_package,
            )
            if base is None:
                continue
            if item.module and (target := module_ids.get(base)):
                facts.edge(Edge(owner_id, target, "imports", path, item.lineno, base))
            for alias in item.names:
                qualified = f"{base}.{alias.name}" if base else alias.name
                aliases[alias.asname or alias.name] = qualified
                if target := module_ids.get(qualified):
                    facts.edge(
                        Edge(owner_id, target, "imports", path, item.lineno, qualified)
                    )
                if target := symbols.get(qualified):
                    facts.edge(
                        Edge(owner_id, target, "imports", path, item.lineno, qualified)
                    )
    return aliases


def _import_base(
    current: str,
    module: str | None,
    level: int,
    *,
    is_package: bool,
) -> str | None:
    if not level:
        return module or ""
    package = current.split(".") if is_package else current.split(".")[:-1]
    if level > len(package):
        return None
    parent_count = level - 1
    parts = package[: len(package) - parent_count]
    if module:
        parts.extend(module.split("."))
    return ".".join(parts)


def _class_relations(
    units: list[PythonUnit],
    aliases_by_module: dict[str, dict[str, str]],
    symbols: dict[str, str],
    functions: list[FunctionFact],
    facts: Facts,
) -> None:
    methods_by_owner = {
        (function.qualname.rsplit(".", 1)[0], function.name): function.node_id
        for function in functions
        if function.class_name is not None
    }
    bases_by_class: dict[str, list[str]] = {}
    for unit in units:
        aliases = aliases_by_module[unit.module]
        for node in unit.tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            class_qualname = f"{unit.module}.{node.name}"
            class_id = symbols.get(class_qualname)
            bases: list[str] = []
            for base in node.bases:
                if not isinstance(base, ast.Name):
                    continue
                base_qualname = aliases.get(base.id, f"{unit.module}.{base.id}")
                bases.append(base_qualname)
                target = symbols.get(base_qualname)
                if class_id is not None and target is not None:
                    facts.edge(
                        Edge(class_id, target, "inherits", unit.path, node.lineno, base_qualname)
                    )
            bases_by_class[class_qualname] = bases

        module_level_nodes = [
            item
            for statement in unit.tree.body
            if not isinstance(statement, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            for item in ast.walk(statement)
        ]
        for item in module_level_nodes:
            if not isinstance(item, ast.Name) or not isinstance(item.ctx, ast.Load):
                continue
            qualified = aliases.get(item.id)
            target = symbols.get(qualified) if qualified is not None else None
            if target is not None and qualified is not None:
                facts.edge(
                    Edge(
                        unit.module_id,
                        target,
                        "references",
                        unit.path,
                        item.lineno,
                        qualified,
                    )
                )

        for item in module_level_nodes:
            if not isinstance(item, ast.Attribute) or not isinstance(item.value, ast.Name):
                continue
            owner = aliases.get(item.value.id, f"{unit.module}.{item.value.id}")
            candidates = [methods_by_owner.get((owner, item.attr))]
            for base in bases_by_class.get(owner, []):
                candidates.append(methods_by_owner.get((base, item.attr)))
            targets = {target for target in candidates if target is not None}
            if len(targets) == 1:
                facts.edge(
                    Edge(
                        unit.module_id,
                        targets.pop(),
                        "references",
                        unit.path,
                        item.lineno,
                        ast.unparse(item),
                    )
                )


def _is_handler(fact: FunctionFact) -> bool:
    marker = fact.class_name and any(
        value in fact.class_name for value in ("Handler", "Service", "Servicer")
    )
    return bool(
        marker
        and not fact.is_test
        and not fact.generated
        and fact.path.startswith(("services/", "extensions/"))
    )


def _decorators(fact: FunctionFact, facts: Facts) -> None:
    supported = {"command", "tool", "get", "post", "put", "delete", "patch", "route", "register"}
    for decorator in fact.node.decorator_list:
        call = decorator if isinstance(decorator, ast.Call) else None
        target = call.func if call else decorator
        name = (
            target.attr
            if isinstance(target, ast.Attribute)
            else target.id
            if isinstance(target, ast.Name)
            else ""
        )
        if name not in supported:
            continue
        label = fact.name
        if (
            call
            and call.args
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
        ):
            label = call.args[0].value
        line = getattr(decorator, "lineno", fact.line)
        entry_id = f"entrypoint:{fact.path}:{line}:{label}"
        facts.node(
            Node(
                entry_id,
                "entrypoint",
                label,
                f"{name}:{label}",
                fact.path,
                line,
                fact.is_test,
                "python",
            )
        )
        facts.edge(Edge(entry_id, fact.node_id, "registers", fact.path, line, name))
