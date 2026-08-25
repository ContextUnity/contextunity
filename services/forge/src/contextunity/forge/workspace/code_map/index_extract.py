# ruff: noqa: E501
from __future__ import annotations

import ast
import hashlib
import inspect
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .index_model import LANGUAGES, Edge, Facts, Node
from .index_models import (
    ExtractionResult,
    FileExtraction,
    PythonAliasInput,
    PythonClassInput,
    PythonExpressionInput,
    PythonFunctionInput,
    PythonImportInput,
    PythonLinkerInput,
    PythonParameterInput,
    PythonStringInput,
    PythonWithBindingInput,
)
from .index_sources import (
    component_root,
    extract_proto,
    extract_typescript,
    extract_yaml,
    is_generated_path,
    is_test_path,
    link_proto_contracts,
    local_extraction_semantics,
    module_name,
)
from .index_types import JsonObject

PERMISSION_RE = re.compile(r"^[a-z][a-z0-9_-]*:[a-z*][a-z0-9_*-]*$")


def _expression(value: ast.AST | None) -> str | None:
    return None if value is None else ast.unparse(value)


def _function_observation(
    node: ast.FunctionDef | ast.AsyncFunctionDef, class_name: str | None
) -> JsonObject:
    body = FunctionBody()
    for statement in node.body:
        body.visit(statement)
    calls = [
        {"line": item.lineno, "expression": ast.unparse(item)}
        for item in body.nodes
        if isinstance(item, ast.Call)
    ]
    subscripts = [
        {"line": item.lineno, "expression": ast.unparse(item)}
        for item in body.nodes
        if isinstance(item, ast.Subscript)
    ]
    strings = [
        {"line": item.lineno, "value": item.value[:1024]}
        for item in body.nodes
        if isinstance(item, ast.Constant) and isinstance(item.value, str)
    ]
    with_bindings: list[JsonObject] = []
    for item in body.nodes:
        if not isinstance(item, (ast.With, ast.AsyncWith)):
            continue
        for binding in item.items:
            if isinstance(binding.optional_vars, ast.Name):
                with_bindings.append(
                    {
                        "line": item.lineno,
                        "name": binding.optional_vars.id,
                        "expression": ast.unparse(binding.context_expr),
                    }
                )
    arguments = (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
    return {
        "name": node.name,
        "line": node.lineno,
        "end_line": node.end_lineno,
        "class_name": class_name,
        "async": isinstance(node, ast.AsyncFunctionDef),
        "decorators": [ast.unparse(item) for item in node.decorator_list],
        "parameters": [
            {"name": item.arg, "annotation": _expression(item.annotation)} for item in arguments
        ],
        "returns": _expression(node.returns),
        "calls": calls,
        "subscripts": subscripts,
        "strings": strings,
        "with_bindings": with_bindings,
    }


def _python_linker_input(tree: ast.Module, source_lines: int) -> PythonLinkerInput:
    imports: list[JsonObject] = []
    classes: list[JsonObject] = []
    functions: list[JsonObject] = []
    module_references: list[JsonObject] = []

    def record_import(statement: ast.Import | ast.ImportFrom) -> None:
        imports.append(
            {
                "line": statement.lineno,
                "from": isinstance(statement, ast.ImportFrom),
                "module": getattr(statement, "module", None),
                "level": getattr(statement, "level", 0),
                "names": [{"name": item.name, "asname": item.asname} for item in statement.names],
            }
        )

    def record_function_imports(node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        body = FunctionBody()
        for statement in node.body:
            body.visit(statement)
        for statement in body.nodes:
            if isinstance(statement, (ast.Import, ast.ImportFrom)):
                record_import(statement)

    for statement in tree.body:
        if isinstance(statement, (ast.Import, ast.ImportFrom)):
            record_import(statement)
        elif isinstance(statement, ast.ClassDef):
            classes.append(
                {
                    "name": statement.name,
                    "line": statement.lineno,
                    "bases": [ast.unparse(item) for item in statement.bases],
                }
            )
            for item in statement.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                functions.append(_function_observation(item, statement.name))
                record_function_imports(item)
        elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(_function_observation(statement, None))
            record_function_imports(statement)
        else:
            module_references.extend(
                {"line": item.lineno, "expression": ast.unparse(item)}
                for item in ast.walk(statement)
                if isinstance(item, (ast.Name, ast.Attribute)) and isinstance(item.ctx, ast.Load)
            )
    return PythonLinkerInput.from_json(
        {
            "imports": imports,
            "classes": classes,
            "functions": functions,
            "module_references": module_references,
        },
        source_lines,
    )


def _parse_expression(value: object) -> ast.expr:
    if not isinstance(value, str):
        raise ValueError("invalid Python linker expression")
    return ast.parse(value, mode="eval").body


def python_tree_from_ir(value: PythonLinkerInput) -> ast.Module:
    """Project flat linker observations into transient nodes for the legacy linker."""
    body: list[ast.stmt] = []
    class_nodes: dict[str, ast.ClassDef] = {}
    imports_by_function: dict[int, list[PythonImportInput]] = {
        item.line: [] for item in value.functions
    }
    module_imports: list[PythonImportInput] = []
    for item in value.imports:
        owners = [
            function
            for function in value.functions
            if function.line <= item.line <= function.end_line
        ]
        if not owners:
            module_imports.append(item)
            continue
        owner = min(owners, key=lambda function: (function.end_line - function.line, function.line))
        imports_by_function[owner.line].append(item)

    def import_node(item: PythonImportInput) -> ast.stmt:
        names = [ast.alias(name=alias.name, asname=alias.asname) for alias in item.names]
        module = item.module
        node: ast.stmt = (
            ast.ImportFrom(
                module=module,
                names=names,
                level=item.level,
            )
            if item.from_import
            else ast.Import(names=names)
        )
        node.lineno = item.line
        return node

    body.extend(import_node(item) for item in module_imports)
    for item in value.classes:
        node = ast.ClassDef(
            name=item.name,
            bases=[_parse_expression(base) for base in item.bases],
            keywords=[],
            body=[],
            decorator_list=[],
        )
        node.lineno = item.line
        class_nodes[node.name] = node
        body.append(node)
    for item in value.functions:
        args = ast.arguments(
            posonlyargs=[],
            args=[
                ast.arg(
                    arg=parameter.name,
                    annotation=(
                        None
                        if parameter.annotation is None
                        else _parse_expression(parameter.annotation)
                    ),
                )
                for parameter in item.parameters
            ],
            vararg=None,
            kwonlyargs=[],
            kw_defaults=[],
            kwarg=None,
            defaults=[],
        )
        observed_body: list[ast.stmt] = [
            import_node(import_item) for import_item in imports_by_function[item.line]
        ]
        for call in item.calls:
            expression = _parse_expression(call.expression)
            expression.lineno = call.line
            observed_body.append(ast.Expr(value=expression, lineno=expression.lineno))
        for subscript in item.subscripts:
            expression = _parse_expression(subscript.expression)
            expression.lineno = subscript.line
            observed_body.append(ast.Expr(value=expression, lineno=expression.lineno))
        for string in item.strings:
            observed_body.append(
                ast.Expr(
                    value=ast.Constant(value=string.value),
                    lineno=string.line,
                )
            )
        for binding in item.with_bindings:
            observed_body.append(
                ast.With(
                    items=[
                        ast.withitem(
                            context_expr=_parse_expression(binding.expression),
                            optional_vars=ast.Name(id=binding.name, ctx=ast.Store()),
                        )
                    ],
                    body=[ast.Pass()],
                    lineno=binding.line,
                )
            )
        function_type = ast.AsyncFunctionDef if item.is_async else ast.FunctionDef
        node = function_type(
            name=item.name,
            args=args,
            body=observed_body or [ast.Pass()],
            decorator_list=[_parse_expression(decorator) for decorator in item.decorators],
            returns=None if item.returns is None else _parse_expression(item.returns),
            type_comment=None,
        )
        node.lineno = item.line
        node.end_lineno = item.end_line
        if item.class_name is not None:
            class_nodes[item.class_name].body.append(node)
        else:
            body.append(node)
    body.extend(
        ast.Expr(
            value=_parse_expression(item.expression),
            lineno=item.line,
        )
        for item in value.module_references
    )
    return ast.fix_missing_locations(ast.Module(body=body, type_ignores=[]))


def searchable_python_content(node: ast.AST) -> str:
    """Keep bounded structural source terms without storing whole symbol bodies."""
    values: set[str] = set()
    for item in ast.walk(node):
        if isinstance(item, ast.Name):
            values.add(item.id)
        elif isinstance(item, ast.arg):
            values.add(item.arg)
        elif isinstance(item, ast.Attribute):
            values.add(item.attr)
        elif isinstance(item, ast.Call):
            values.add(ast.unparse(item.func)[:128])
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            values.update(re.findall(r"[A-Za-z0-9_]+", item.value[:1024]))
        if len(values) >= 48:
            break
    decorators = getattr(node, "decorator_list", [])
    for decorator in decorators[:8]:
        values.add(ast.unparse(decorator)[:128])
    return " ".join(sorted(values))[:1024]


@dataclass(frozen=True)
class FunctionFact:
    node_id: str
    name: str
    qualname: str
    local_qualname: str
    module: str
    module_id: str
    component_id: str
    path: str
    line: int
    is_test: bool
    generated: bool
    class_name: str | None
    node: ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class PythonUnit:
    path: str
    module: str
    module_id: str
    component_id: str
    tree: ast.Module
    is_test: bool
    generated: bool


class PythonCollector(ast.NodeVisitor):
    def __init__(self, unit: PythonUnit, facts: Facts) -> None:
        self.unit = unit
        self.facts = facts
        self.classes: list[str] = []
        self.functions: list[FunctionFact] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        local = ".".join([*self.classes, node.name])
        qualname = f"{self.unit.module}.{local}"
        node_id = f"class:{self.unit.path}:{node.lineno}:{local}"
        self.facts.node(
            Node(
                node_id,
                "class",
                node.name,
                qualname,
                self.unit.path,
                node.lineno,
                self.unit.is_test,
                "python",
                self.unit.generated,
                details={
                    "source_start_line": min(
                        [node.lineno, *(decorator.lineno for decorator in node.decorator_list)]
                    )
                },
                end_line=node.end_lineno,
            )
        )
        self.facts.searchable(node_id, searchable_python_content(node))
        self.facts.edge(
            Edge(self.unit.module_id, node_id, "defines", self.unit.path, node.lineno, local)
        )
        self.facts.edge(
            Edge(self.unit.component_id, node_id, "owns", self.unit.path, node.lineno, local)
        )
        self.classes.append(node.name)
        self.generic_visit(node)
        self.classes.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._function(node)

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        local = ".".join([*self.classes, node.name])
        qualname = f"{self.unit.module}.{local}"
        kind = "test" if self.unit.is_test else "function"
        node_id = f"py:{self.unit.path}:{node.lineno}:{local}"
        self.facts.node(
            Node(
                node_id,
                kind,
                node.name,
                qualname,
                self.unit.path,
                node.lineno,
                self.unit.is_test,
                "python",
                self.unit.generated,
                details={
                    "source_start_line": min(
                        [node.lineno, *(decorator.lineno for decorator in node.decorator_list)]
                    )
                },
                end_line=node.end_lineno,
            )
        )
        self.facts.searchable(node_id, searchable_python_content(node))
        self.facts.edge(
            Edge(self.unit.module_id, node_id, "defines", self.unit.path, node.lineno, local)
        )
        self.facts.edge(
            Edge(self.unit.component_id, node_id, "owns", self.unit.path, node.lineno, local)
        )
        self.functions.append(
            FunctionFact(
                node_id,
                node.name,
                qualname,
                local,
                self.unit.module,
                self.unit.module_id,
                self.unit.component_id,
                self.unit.path,
                node.lineno,
                self.unit.is_test,
                self.unit.generated,
                self.classes[-1] if self.classes else None,
                node,
            )
        )
        self.generic_visit(node)


class FunctionBody(ast.NodeVisitor):
    def __init__(self) -> None:
        self.nodes: list[ast.AST] = []

    def generic_visit(self, node: ast.AST) -> None:
        self.nodes.append(node)
        super().generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        pass

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        pass

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        pass


def extract_file(path: Path, root: Path, source_digest: str, source_lines: int) -> FileExtraction:
    """Extract one path without consulting any other source file."""
    relative = path.relative_to(root).as_posix()
    language = LANGUAGES[path.suffix.lower()]
    module = module_name(relative)
    module_id = f"module:{relative}"
    component_id = f"component:{component_root(relative)}"
    facts = Facts()
    python_ir: PythonLinkerInput | None = None
    typescript_imports: list[tuple[int, str]] = []
    component_name: str | None = None
    if path.name == "pyproject.toml":
        import tomllib

        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            name = data.get("project", {}).get("name")
            component_name = name if isinstance(name, str) else None
        except (OSError, tomllib.TOMLDecodeError) as error:
            facts.error(relative, 1, str(error))
    if language == "proto":
        extract_proto(path, relative, module_id, facts)
    elif language == "python":
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        except (SyntaxError, UnicodeDecodeError) as error:
            facts.error(relative, getattr(error, "lineno", 1) or 1, str(error))
        else:
            unit = PythonUnit(
                relative,
                module,
                module_id,
                component_id,
                tree,
                is_test_path(relative),
                is_generated_path(relative),
            )
            PythonCollector(unit, facts).visit(tree)
            python_ir = _python_linker_input(tree, source_lines)
    elif language in {"typescript", "javascript", "vue"}:
        # Relative imports are unresolved here and linked against the complete path map later.
        extract_typescript(path, relative, module_id, component_id, {}, facts)
        for line_number, text in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            from .index_sources import TS_IMPORT_RE

            typescript_imports.extend(
                (line_number, match.group(1)) for match in TS_IMPORT_RE.finditer(text)
            )
    elif language == "yaml":
        extract_yaml(path, relative, module_id, facts)
    return FileExtraction(
        relative,
        source_digest,
        language,
        source_lines,
        is_test_path(relative),
        is_generated_path(relative),
        tuple(sorted(facts.nodes.values(), key=lambda item: item.id)),
        tuple(facts.edges),
        tuple(facts.errors),
        tuple(sorted(facts.search_content.items())),
        python_ir,
        tuple(typescript_imports),
        component_name,
    )


_EXTRACTION_VERSION_OWNERS: tuple[type[object] | Callable[..., object], ...] = (
    _expression,
    _function_observation,
    _python_linker_input,
    PythonAliasInput,
    PythonImportInput,
    PythonClassInput,
    PythonParameterInput,
    PythonExpressionInput,
    PythonStringInput,
    PythonWithBindingInput,
    PythonFunctionInput,
    PythonLinkerInput,
    PythonCollector,
    FunctionBody,
    searchable_python_content,
    extract_file,
    extract_proto,
    extract_typescript,
    extract_yaml,
    is_generated_path,
    is_test_path,
    module_name,
    component_root,
    local_extraction_semantics,
)


def extraction_version() -> str:
    """Version file-local parser, classification, and linker-input semantics."""
    digest = hashlib.sha256()
    for owner in _EXTRACTION_VERSION_OWNERS:
        digest.update(f"{owner.__module__}.{owner.__qualname__}\0".encode())
        digest.update(inspect.getsource(owner).encode())
    digest.update(repr(local_extraction_semantics()).encode())
    return digest.hexdigest()[:12]


def extraction_version_owners() -> tuple[type[object] | Callable[..., object], ...]:
    """Return the closed local parser, IR, and classification owner set."""
    return _EXTRACTION_VERSION_OWNERS


def extract(
    root: Path,
    paths: list[Path],
    source_info: dict[str, tuple[str, int]],
    cached: dict[str, FileExtraction] | None = None,
) -> ExtractionResult:
    """Assemble local records, then resolve every global relation from scratch."""
    cached = cached or {}
    records: list[FileExtraction] = []
    hits = 0
    for path in paths:
        relative = path.relative_to(root).as_posix()
        record = cached.get(relative)
        if record is None:
            source_digest, source_lines = source_info[relative]
            record = extract_file(path, root, source_digest, source_lines)
        else:
            hits += 1
        records.append(record)
    facts = link(tuple(records))
    return ExtractionResult(facts, tuple(records), hits, len(records) - hits)


def link(records: tuple[FileExtraction, ...]) -> Facts:
    facts = Facts()
    names = {
        component_root(record.path): record.component_name
        for record in records
        if record.component_name is not None
    }
    module_candidates: dict[str, list[str]] = {}
    path_modules: dict[str, str] = {}
    for record in records:
        relative = record.path
        language = record.language
        test = is_test_path(relative)
        root_name = component_root(relative)
        component_id = f"component:{root_name}"
        component_label = names.get(root_name, root_name)
        facts.node(
            Node(
                component_id, "component", component_label, root_name, root_name, language=language
            )
        )
        module = module_name(relative)
        module_id = f"module:{relative}"
        module_candidates.setdefault(module, []).append(module_id)
        path_modules[str(Path(relative).with_suffix(""))] = module_id
        facts.node(
            Node(
                module_id,
                "module",
                module.rsplit(".", 1)[-1],
                module,
                relative,
                is_test=test,
                language=language,
                generated=is_generated_path(relative),
            )
        )
        facts.edge(Edge(component_id, module_id, "contains", relative, 1, module))

    module_ids: dict[str, str] = {}
    for name, ids in module_candidates.items():
        preferred = [node_id for node_id in ids if not facts.nodes[node_id].generated]
        candidates = preferred or ids
        if len(candidates) == 1:
            module_ids[name] = candidates[0]
    units: list[PythonUnit] = []
    functions: list[FunctionFact] = []
    for record in records:
        relative = record.path
        language = record.language
        module = module_name(relative)
        module_id = f"module:{relative}"
        component_id = f"component:{component_root(relative)}"
        record.add_to(facts)
        if language == "python" and record.python_ir is not None:
            tree = python_tree_from_ir(record.python_ir)
            unit = PythonUnit(
                relative, module, module_id, component_id, tree, record.is_test, record.generated
            )
            units.append(unit)
            collector = PythonCollector(unit, Facts())
            collector.visit(tree)
            functions.extend(collector.functions)
        elif language in {"typescript", "javascript", "vue"}:
            import posixpath
            from pathlib import PurePosixPath

            for line_number, specifier in record.typescript_imports:
                if not specifier.startswith("."):
                    continue
                target = posixpath.normpath(str(PurePosixPath(relative).parent / specifier))
                target_id = path_modules.get(target) or path_modules.get(f"{target}/index")
                if target_id:
                    facts.edge(
                        Edge(
                            module_id,
                            target_id,
                            "imports",
                            relative,
                            line_number,
                            specifier,
                            "high",
                        )
                    )

    link_proto_contracts(facts)

    from .index_python_links import link_python

    link_python(units, functions, module_ids, facts)
    return facts
