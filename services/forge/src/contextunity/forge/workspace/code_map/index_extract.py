# ruff: noqa: E501
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from .index_model import LANGUAGES, Edge, Facts, Node
from .index_sources import (
    component_names,
    component_root,
    extract_proto,
    extract_typescript,
    extract_yaml,
    is_generated_path,
    is_test_path,
    link_proto_contracts,
    module_name,
)

PERMISSION_RE = re.compile(r"^[a-z][a-z0-9_-]*:[a-z*][a-z0-9_*-]*$")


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
            )
        )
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
            )
        )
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


def extract(root: Path, paths: list[Path]) -> Facts:
    facts = Facts()
    relative_paths = [path.relative_to(root).as_posix() for path in paths]
    names = component_names(root, paths, facts)
    module_candidates: dict[str, list[str]] = {}
    path_modules: dict[str, str] = {}
    for path, relative in zip(paths, relative_paths, strict=True):
        language = LANGUAGES[path.suffix.lower()]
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
    for path, relative in zip(paths, relative_paths, strict=True):
        language = LANGUAGES[path.suffix.lower()]
        module = module_name(relative)
        module_id = f"module:{relative}"
        component_id = f"component:{component_root(relative)}"
        if language == "proto":
            extract_proto(path, relative, module_id, facts)
        elif language == "python":
            _extract_python(
                path, relative, module, module_id, component_id, facts, units, functions
            )
        elif language in {"typescript", "javascript", "vue"}:
            extract_typescript(path, relative, module_id, component_id, path_modules, facts)
        elif language == "yaml":
            extract_yaml(path, relative, module_id, facts)

    link_proto_contracts(facts)

    from .index_python_links import link_python

    link_python(units, functions, module_ids, facts)
    return facts


def _extract_python(
    path: Path,
    relative: str,
    module: str,
    module_id: str,
    component_id: str,
    facts: Facts,
    units: list[PythonUnit],
    functions: list[FunctionFact],
) -> None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
    except (SyntaxError, UnicodeDecodeError) as error:
        facts.error(relative, getattr(error, "lineno", 1) or 1, str(error))
        return
    unit = PythonUnit(
        relative,
        module,
        module_id,
        component_id,
        tree,
        is_test_path(relative),
        is_generated_path(relative),
    )
    units.append(unit)
    collector = PythonCollector(unit, facts)
    collector.visit(tree)
    functions.extend(collector.functions)
