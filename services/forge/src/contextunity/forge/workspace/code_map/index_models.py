from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Self, TypeGuard

from .index_model import Edge, Facts, Node
from .index_types import JsonObject

MAX_LINKER_RECORDS = 10_000
MAX_LINKER_STRING_BYTES = 64 * 1024
MAX_OBSERVED_STRING_CHARS = 1024


def _is_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _is_array(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _object(value: object, field: str, keys: set[str]) -> dict[str, object]:
    if not _is_object(value) or set(value) != keys:
        raise ValueError(f"invalid Python linker {field}")
    return value


def _array(value: object, field: str) -> list[object]:
    if not _is_array(value):
        raise ValueError(f"invalid Python linker {field}")
    if len(value) > MAX_LINKER_RECORDS:
        raise ValueError(f"invalid Python linker {field}")
    return value


def _text(value: object, field: str, *, maximum: int = MAX_LINKER_STRING_BYTES) -> str:
    if not isinstance(value, str) or len(value.encode("utf-8")) > maximum:
        raise ValueError(f"invalid Python linker {field}")
    return value


def _optional_text(value: object, field: str) -> str | None:
    return None if value is None else _text(value, field)


def _line(value: object, field: str, source_lines: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= source_lines:
        raise ValueError(f"invalid Python linker {field}")
    return value


def _expression(
    value: object,
    field: str,
    expected: type[ast.expr] | tuple[type[ast.expr], ...] = ast.expr,
) -> str:
    text = _text(value, field)
    try:
        parsed = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError) as error:
        raise ValueError(f"invalid Python linker {field}") from error
    if not isinstance(parsed, expected):
        raise ValueError(f"invalid Python linker {field} category")
    return text


@dataclass(frozen=True)
class PythonAliasInput:
    name: str
    asname: str | None

    @classmethod
    def from_json(cls, value: object) -> Self:
        item = _object(value, "alias", {"name", "asname"})
        return cls(
            _text(item["name"], "alias.name"), _optional_text(item["asname"], "alias.asname")
        )

    def to_json(self) -> JsonObject:
        return {"name": self.name, "asname": self.asname}


@dataclass(frozen=True)
class PythonImportInput:
    line: int
    from_import: bool
    module: str | None
    level: int
    names: tuple[PythonAliasInput, ...]

    @classmethod
    def from_json(cls, value: object, source_lines: int) -> Self:
        item = _object(value, "import", {"line", "from", "module", "level", "names"})
        from_import = item["from"]
        level = item["level"]
        if (
            not isinstance(from_import, bool)
            or isinstance(level, bool)
            or not isinstance(level, int)
            or level < 0
            or level > MAX_LINKER_RECORDS
        ):
            raise ValueError("invalid Python linker import")
        names = tuple(
            PythonAliasInput.from_json(alias) for alias in _array(item["names"], "aliases")
        )
        if not names:
            raise ValueError("invalid Python linker aliases")
        return cls(
            _line(item["line"], "import.line", source_lines),
            from_import,
            _optional_text(item["module"], "import.module"),
            level,
            names,
        )

    def to_json(self) -> JsonObject:
        return {
            "line": self.line,
            "from": self.from_import,
            "module": self.module,
            "level": self.level,
            "names": [item.to_json() for item in self.names],
        }


@dataclass(frozen=True)
class PythonClassInput:
    name: str
    line: int
    bases: tuple[str, ...]

    @classmethod
    def from_json(cls, value: object, source_lines: int) -> Self:
        item = _object(value, "class", {"name", "line", "bases"})
        return cls(
            _text(item["name"], "class.name"),
            _line(item["line"], "class.line", source_lines),
            tuple(_expression(base, "class.base") for base in _array(item["bases"], "class.bases")),
        )

    def to_json(self) -> JsonObject:
        return {"name": self.name, "line": self.line, "bases": list(self.bases)}


@dataclass(frozen=True)
class PythonParameterInput:
    name: str
    annotation: str | None

    @classmethod
    def from_json(cls, value: object) -> Self:
        item = _object(value, "parameter", {"name", "annotation"})
        annotation = item["annotation"]
        return cls(
            _text(item["name"], "parameter.name"),
            None if annotation is None else _expression(annotation, "parameter.annotation"),
        )

    def to_json(self) -> JsonObject:
        return {"name": self.name, "annotation": self.annotation}


@dataclass(frozen=True)
class PythonExpressionInput:
    line: int
    expression: str

    @classmethod
    def from_json(
        cls,
        value: object,
        source_lines: int,
        field: str,
        category: type[ast.expr] | tuple[type[ast.expr], ...],
    ) -> Self:
        item = _object(value, field, {"line", "expression"})
        return cls(
            _line(item["line"], f"{field}.line", source_lines),
            _expression(item["expression"], f"{field}.expression", category),
        )

    def to_json(self) -> JsonObject:
        return {"line": self.line, "expression": self.expression}


@dataclass(frozen=True)
class PythonStringInput:
    line: int
    value: str

    @classmethod
    def from_json(cls, value: object, source_lines: int) -> Self:
        item = _object(value, "string", {"line", "value"})
        text = _text(item["value"], "string.value")
        if len(text) > MAX_OBSERVED_STRING_CHARS:
            raise ValueError("invalid Python linker string.value")
        return cls(_line(item["line"], "string.line", source_lines), text)

    def to_json(self) -> JsonObject:
        return {"line": self.line, "value": self.value}


@dataclass(frozen=True)
class PythonWithBindingInput:
    line: int
    name: str
    expression: str

    @classmethod
    def from_json(cls, value: object, source_lines: int) -> Self:
        item = _object(value, "with binding", {"line", "name", "expression"})
        return cls(
            _line(item["line"], "with.line", source_lines),
            _text(item["name"], "with.name"),
            _expression(item["expression"], "with.expression"),
        )

    def to_json(self) -> JsonObject:
        return {"line": self.line, "name": self.name, "expression": self.expression}


@dataclass(frozen=True)
class PythonFunctionInput:
    name: str
    line: int
    end_line: int
    class_name: str | None
    is_async: bool
    decorators: tuple[str, ...]
    parameters: tuple[PythonParameterInput, ...]
    returns: str | None
    calls: tuple[PythonExpressionInput, ...]
    subscripts: tuple[PythonExpressionInput, ...]
    strings: tuple[PythonStringInput, ...]
    with_bindings: tuple[PythonWithBindingInput, ...]

    @classmethod
    def from_json(cls, value: object, source_lines: int, class_names: frozenset[str]) -> Self:
        keys = {
            "name",
            "line",
            "end_line",
            "class_name",
            "async",
            "decorators",
            "parameters",
            "returns",
            "calls",
            "subscripts",
            "strings",
            "with_bindings",
        }
        item = _object(value, "function", keys)
        line = _line(item["line"], "function.line", source_lines)
        end_line = _line(item["end_line"], "function.end_line", source_lines)
        is_async = item["async"]
        if end_line < line or not isinstance(is_async, bool):
            raise ValueError("invalid Python linker function span")
        returns = item["returns"]
        class_name = _optional_text(item["class_name"], "function.class_name")
        if class_name is not None and class_name not in class_names:
            raise ValueError("invalid Python linker function.class_name")
        return cls(
            _text(item["name"], "function.name"),
            line,
            end_line,
            class_name,
            is_async,
            tuple(
                _expression(value, "function.decorator")
                for value in _array(item["decorators"], "function.decorators")
            ),
            tuple(
                PythonParameterInput.from_json(value)
                for value in _array(item["parameters"], "function.parameters")
            ),
            None if returns is None else _expression(returns, "function.returns"),
            tuple(
                PythonExpressionInput.from_json(value, source_lines, "call", ast.Call)
                for value in _array(item["calls"], "function.calls")
            ),
            tuple(
                PythonExpressionInput.from_json(value, source_lines, "subscript", ast.Subscript)
                for value in _array(item["subscripts"], "function.subscripts")
            ),
            tuple(
                PythonStringInput.from_json(value, source_lines)
                for value in _array(item["strings"], "function.strings")
            ),
            tuple(
                PythonWithBindingInput.from_json(value, source_lines)
                for value in _array(item["with_bindings"], "function.with_bindings")
            ),
        )

    def to_json(self) -> JsonObject:
        return {
            "name": self.name,
            "line": self.line,
            "end_line": self.end_line,
            "class_name": self.class_name,
            "async": self.is_async,
            "decorators": list(self.decorators),
            "parameters": [item.to_json() for item in self.parameters],
            "returns": self.returns,
            "calls": [item.to_json() for item in self.calls],
            "subscripts": [item.to_json() for item in self.subscripts],
            "strings": [item.to_json() for item in self.strings],
            "with_bindings": [item.to_json() for item in self.with_bindings],
        }


@dataclass(frozen=True)
class PythonLinkerInput:
    """Closed file-local observations consumed by the Python global linker."""

    imports: tuple[PythonImportInput, ...]
    classes: tuple[PythonClassInput, ...]
    functions: tuple[PythonFunctionInput, ...]
    module_references: tuple[PythonExpressionInput, ...]

    def to_json(self) -> JsonObject:
        return {
            "imports": [item.to_json() for item in self.imports],
            "classes": [item.to_json() for item in self.classes],
            "functions": [item.to_json() for item in self.functions],
            "module_references": [item.to_json() for item in self.module_references],
        }

    @classmethod
    def from_json(cls, value: JsonObject, source_lines: int) -> PythonLinkerInput:
        item = _object(value, "input", {"imports", "classes", "functions", "module_references"})
        classes = tuple(
            PythonClassInput.from_json(value, source_lines)
            for value in _array(item["classes"], "classes")
        )
        class_names = frozenset(value.name for value in classes)
        return cls(
            tuple(
                PythonImportInput.from_json(value, source_lines)
                for value in _array(item["imports"], "imports")
            ),
            classes,
            tuple(
                PythonFunctionInput.from_json(value, source_lines, class_names)
                for value in _array(item["functions"], "functions")
            ),
            tuple(
                PythonExpressionInput.from_json(
                    value, source_lines, "module reference", (ast.Name, ast.Attribute)
                )
                for value in _array(item["module_references"], "module_references")
            ),
        )


@dataclass(frozen=True)
class FileExtraction:
    """Path-bound file-local observations and unresolved linker input."""

    path: str
    source_digest: str
    language: str
    source_lines: int
    is_test: bool
    generated: bool
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    errors: tuple[tuple[str, int, str], ...]
    search_content: tuple[tuple[str, str], ...]
    python_ir: PythonLinkerInput | None = None
    typescript_imports: tuple[tuple[int, str], ...] = ()
    component_name: str | None = None

    def add_to(self, facts: Facts) -> None:
        for node in self.nodes:
            facts.node(node)
        for edge in self.edges:
            facts.edge(edge)
        facts.errors.extend(self.errors)
        for node_id, content in self.search_content:
            facts.searchable(node_id, content)


@dataclass(frozen=True)
class ExtractionResult:
    facts: Facts
    files: tuple[FileExtraction, ...]
    cache_hits: int
    cache_misses: int
