# ruff: noqa: E501
from __future__ import annotations

import ast

from .index_extract import (
    PERMISSION_RE,
    FunctionBody,
    FunctionFact,
    PythonUnit,
    searchable_python_content,
)
from .index_model import Edge, Facts, Node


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
        unit.module: _imports(unit, module_ids, by_qualname, facts) for unit in units
    }
    composed_methods = _composed_client_methods(units, functions, aliases_by_module, by_qualname)
    _class_relations(units, aliases_by_module, by_qualname, functions, facts)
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
        _function_body(
            fact,
            aliases_by_module[fact.module],
            by_qualname,
            unique_rpcs,
            qualified_rpcs,
            function_by_id,
            composed_methods,
            facts,
        )


def _imports(
    unit: PythonUnit,
    module_ids: dict[str, str],
    symbols: dict[str, str],
    facts: Facts,
) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for item in ast.walk(unit.tree):
        if isinstance(item, ast.Import):
            for alias in item.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name
                if target := module_ids.get(alias.name):
                    facts.edge(
                        Edge(unit.module_id, target, "imports", unit.path, item.lineno, alias.name)
                    )
        elif isinstance(item, ast.ImportFrom):
            base = _import_base(
                unit.module,
                item.module,
                item.level,
                is_package=unit.path.endswith("/__init__.py") or unit.path == "__init__.py",
            )
            if base is None:
                continue
            if item.module and (target := module_ids.get(base)):
                facts.edge(Edge(unit.module_id, target, "imports", unit.path, item.lineno, base))
            for alias in item.names:
                qualified = f"{base}.{alias.name}" if base else alias.name
                aliases[alias.asname or alias.name] = qualified
                if target := module_ids.get(qualified):
                    facts.edge(
                        Edge(unit.module_id, target, "imports", unit.path, item.lineno, qualified)
                    )
                if target := symbols.get(qualified):
                    facts.edge(
                        Edge(unit.module_id, target, "imports", unit.path, item.lineno, qualified)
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


def _composed_client_methods(
    units: list[PythonUnit],
    functions: list[FunctionFact],
    aliases_by_module: dict[str, dict[str, str]],
    symbols: dict[str, str],
) -> dict[tuple[str, str], str]:
    """Resolve methods inherited by uniquely composed client classes."""
    bases_by_class: dict[str, tuple[str, ...]] = {}
    for unit in units:
        aliases = aliases_by_module[unit.module]
        for node in unit.tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases: list[str] = []
            for base in node.bases:
                if isinstance(base, ast.Name):
                    bases.append(aliases.get(base.id, f"{unit.module}.{base.id}"))
            bases_by_class[f"{unit.module}.{node.name}"] = tuple(bases)

    methods_by_owner: dict[tuple[str, str], list[str]] = {}
    for function in functions:
        if function.class_name is None:
            continue
        owner = function.qualname.rsplit(".", 1)[0]
        methods_by_owner.setdefault((owner, function.name), []).append(function.node_id)

    result: dict[tuple[str, str], str] = {}
    mixin_methods: dict[str, list[str]] = {}
    for function in functions:
        if function.class_name is not None and function.class_name.endswith("Mixin"):
            mixin_methods.setdefault(function.name, []).append(function.node_id)
    for class_name, direct_bases in bases_by_class.items():
        short_name = class_name.rsplit(".", 1)[-1]
        if not short_name.endswith("Client"):
            continue
        pending = list(direct_bases)
        seen: set[str] = set()
        inherited: dict[str, list[str]] = {}
        while pending:
            base = pending.pop()
            if base in seen:
                continue
            seen.add(base)
            pending.extend(bases_by_class.get(base, ()))
            for (owner, method), node_ids in methods_by_owner.items():
                if owner == base:
                    inherited.setdefault(method, []).extend(node_ids)
        for method, node_ids in inherited.items():
            if len(node_ids) == 1:
                result[(short_name, method)] = node_ids[0]
        for method, node_ids in mixin_methods.items():
            if len(node_ids) == 1:
                result.setdefault((short_name, method), node_ids[0])
    return result


def _function_body(
    fact: FunctionFact,
    aliases: dict[str, str],
    symbols: dict[str, str],
    rpcs: dict[str, str],
    qualified_rpcs: dict[tuple[str, str], list[str]],
    function_by_id: dict[str, FunctionFact],
    composed_methods: dict[tuple[str, str], str],
    facts: Facts,
) -> None:
    body = FunctionBody()
    for statement in fact.node.body:
        body.visit(statement)
    receiver_types = _context_receiver_types(body.nodes, fact, aliases, symbols, function_by_id)
    for item in body.nodes:
        if isinstance(item, ast.Call):
            _call_edge(
                fact,
                item,
                aliases,
                symbols,
                rpcs,
                qualified_rpcs,
                function_by_id,
                composed_methods,
                receiver_types,
                facts,
            )
            if key := _config_call(item):
                _config_edge(fact, key, item.lineno, "reads_config", facts)
        elif isinstance(item, ast.Subscript) and (key := _config_subscript(item)):
            _config_edge(fact, key, item.lineno, "reads_config", facts)
        elif (
            isinstance(item, ast.Constant)
            and isinstance(item.value, str)
            and PERMISSION_RE.fullmatch(item.value)
        ):
            permission_id = f"permission:{fact.path}:{item.lineno}:{item.value}"
            node = Node(
                permission_id,
                "permission",
                item.value,
                item.value,
                fact.path,
                item.lineno,
                fact.is_test,
                "python",
            )
            facts.node(node)
            facts.edge(
                Edge(
                    fact.node_id,
                    permission_id,
                    "uses_permission",
                    fact.path,
                    item.lineno,
                    item.value,
                )
            )


def _call_edge(
    fact: FunctionFact,
    call: ast.Call,
    aliases: dict[str, str],
    symbols: dict[str, str],
    rpcs: dict[str, str],
    qualified_rpcs: dict[tuple[str, str], list[str]],
    function_by_id: dict[str, FunctionFact],
    composed_methods: dict[tuple[str, str], str],
    receiver_types: dict[str, str],
    facts: Facts,
) -> None:
    if isinstance(call.func, ast.Attribute) and not fact.generated:
        rpc_target = _qualified_rpc_target(call.func, rpcs, qualified_rpcs)
        if rpc_target is not None:
            kind = "tests" if fact.is_test else "calls_rpc"
            facts.edge(
                Edge(
                    fact.node_id,
                    rpc_target,
                    kind,
                    fact.path,
                    call.lineno,
                    ast.unparse(call.func),
                )
            )
    target: str | None = None
    if isinstance(call.func, ast.Name):
        qualified = aliases.get(call.func.id, f"{fact.module}.{call.func.id}")
        target = symbols.get(qualified)
    elif isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
        prefix = aliases.get(call.func.value.id)
        if prefix:
            target = symbols.get(f"{prefix}.{call.func.attr}")
        elif call.func.value.id in {"self", "cls"}:
            owner = fact.local_qualname.rsplit(".", 1)[0] if "." in fact.local_qualname else ""
            target = symbols.get(f"{fact.module}.{owner}.{call.func.attr}")
        elif call.func.attr not in rpcs:
            receiver_type = receiver_types.get(call.func.value.id)
            candidate: str | None = None
            if receiver_type is not None:
                candidate = symbols.get(f"{receiver_type}.{call.func.attr}")
                if candidate is None:
                    candidate = composed_methods.get(
                        (receiver_type.rsplit(".", 1)[-1], call.func.attr)
                    )
            if candidate is not None and candidate in function_by_id:
                target = candidate
    if target and target != fact.node_id:
        target_fact = function_by_id.get(target)
        if target_fact is not None:
            kind = "tests" if fact.is_test and not target_fact.is_test else "calls"
            facts.edge(
                Edge(fact.node_id, target, kind, fact.path, call.lineno, target_fact.qualname)
            )

    if (
        isinstance(call.func, ast.Call)
        and isinstance(call.func.func, ast.Name)
        and call.func.func.id == "getattr"
    ):
        facts.resolution(
            fact.path,
            call.lineno,
            ast.unparse(call.func),
            "unresolved",
            "dynamic_target",
        )

    if (
        isinstance(call.func, ast.Call)
        and isinstance(call.func.func, ast.Attribute)
        and call.func.func.attr == "tool"
        and call.args
        and isinstance(call.args[0], ast.Name)
    ):
        qualified = aliases.get(call.args[0].id, f"{fact.module}.{call.args[0].id}")
        registered = symbols.get(qualified)
        if registered is not None:
            label = call.args[0].id
            entry_id = f"entrypoint:{fact.path}:{call.lineno}:{label}"
            facts.node(
                Node(
                    entry_id,
                    "entrypoint",
                    label,
                    f"tool:{label}",
                    fact.path,
                    call.lineno,
                    fact.is_test,
                    "python",
                )
            )
            facts.edge(Edge(entry_id, registered, "registers", fact.path, call.lineno, "tool"))


def _qualified_rpc_target(
    function: ast.Attribute,
    unique_rpcs: dict[str, str],
    qualified_rpcs: dict[tuple[str, str], list[str]],
) -> str | None:
    if not isinstance(function.value, ast.Name):
        return unique_rpcs.get(function.attr)
    receiver = function.value.id
    suffix = "_stub"
    if receiver.endswith(suffix):
        receiver_prefix = receiver[: -len(suffix)].replace("_", "").casefold()
        matches = [
            node_id
            for (service, method), node_ids in qualified_rpcs.items()
            if method == function.attr
            and service.removesuffix("Service").replace("_", "").casefold() == receiver_prefix
            for node_id in node_ids
        ]
        unique_matches = set(matches)
        return matches[0] if len(unique_matches) == 1 else None
    return unique_rpcs.get(function.attr)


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


def _context_receiver_types(
    nodes: list[ast.AST],
    fact: FunctionFact,
    aliases: dict[str, str],
    symbols: dict[str, str],
    function_by_id: dict[str, FunctionFact],
) -> dict[str, str]:
    """Infer context-managed receiver types from provider return annotations."""
    result: dict[str, str] = {}
    for argument in (*fact.node.args.posonlyargs, *fact.node.args.args, *fact.node.args.kwonlyargs):
        if isinstance(argument.annotation, ast.Name):
            result[argument.arg] = aliases.get(
                argument.annotation.id,
                f"{fact.module}.{argument.annotation.id}",
            )
    for node in nodes:
        if not isinstance(node, (ast.With, ast.AsyncWith)):
            continue
        for item in node.items:
            if not isinstance(item.optional_vars, ast.Name) or not isinstance(
                item.context_expr, ast.Call
            ):
                continue
            provider = item.context_expr.func
            if not isinstance(provider, ast.Name):
                continue
            qualified = aliases.get(provider.id, f"{fact.module}.{provider.id}")
            provider_id = symbols.get(qualified)
            provider_fact = function_by_id.get(provider_id) if provider_id is not None else None
            if provider_fact is None:
                matches = [
                    candidate
                    for candidate in function_by_id.values()
                    if candidate.module == fact.module and candidate.name == provider.id
                ]
                provider_fact = matches[0] if len(matches) == 1 else None
            annotation = provider_fact.node.returns if provider_fact is not None else None
            if isinstance(annotation, ast.Subscript):
                inner = annotation.slice
                if isinstance(inner, ast.Tuple) and inner.elts:
                    inner = inner.elts[0]
                if isinstance(inner, ast.Name) and provider_fact is not None:
                    result[item.optional_vars.id] = aliases.get(
                        inner.id, f"{provider_fact.module}.{inner.id}"
                    )
    return result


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


def _config_call(call: ast.Call) -> str | None:
    if (
        not call.args
        or not isinstance(call.args[0], ast.Constant)
        or not isinstance(call.args[0].value, str)
    ):
        return None
    func = call.func
    if (
        isinstance(func, ast.Attribute)
        and func.attr == "getenv"
        and isinstance(func.value, ast.Name)
    ):
        return call.args[0].value if func.value.id == "os" else None
    if (
        isinstance(func, ast.Attribute)
        and func.attr == "get"
        and isinstance(func.value, ast.Attribute)
    ):
        owner = func.value.value
        if isinstance(owner, ast.Name) and owner.id == "os" and func.value.attr == "environ":
            return call.args[0].value
    return None


def _config_subscript(item: ast.Subscript) -> str | None:
    if not isinstance(item.value, ast.Attribute) or item.value.attr != "environ":
        return None
    if not isinstance(item.value.value, ast.Name) or item.value.value.id != "os":
        return None
    return (
        item.slice.value
        if isinstance(item.slice, ast.Constant) and isinstance(item.slice.value, str)
        else None
    )


def _config_edge(fact: FunctionFact, key: str, line: int, kind: str, facts: Facts) -> None:
    config_id = f"config:{fact.path}:{line}:{key}"
    facts.node(Node(config_id, "config", key, key, fact.path, line, fact.is_test, "python"))
    facts.edge(Edge(fact.node_id, config_id, kind, fact.path, line, key))
