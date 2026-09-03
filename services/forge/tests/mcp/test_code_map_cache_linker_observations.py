"""Fail-closed Python-linker observation cache parity."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from shutil import copy2
from typing import Literal

import pytest
from support.code_map_parity import (
    _connection,
    _count_extractions,
    _projection,
    _write,
    payload_object,
)
from support.code_map_parity import json_list as _json_list
from support.code_map_parity import json_object as _json_object

from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue

type FieldMutation = Literal[
    "root-unknown",
    "import-missing",
    "import-unknown",
    "import-bool-line",
    "import-bad-level",
    "import-over-level",
    "alias-missing",
    "alias-unknown",
    "alias-wrong-type",
    "class-missing",
    "class-unknown",
    "class-bad-line",
    "class-bad-expression",
    "function-missing",
    "function-unknown",
    "function-bad-span",
    "function-wrong-async",
    "function-unknown-class",
    "function-bad-return",
    "parameter-missing",
    "parameter-unknown",
    "parameter-bad-annotation",
    "call-missing",
    "call-unknown",
    "call-bad-expression",
    "call-wrong-category",
    "subscript-missing",
    "subscript-unknown",
    "subscript-bad-expression",
    "subscript-wrong-category",
    "string-missing",
    "string-unknown",
    "string-over-bound",
    "with-missing",
    "with-unknown",
    "with-bad-expression",
    "reference-missing",
    "reference-unknown",
    "reference-bad-expression",
    "reference-wrong-category",
]
type LinkerMutation = FieldMutation | Literal["function-over-count"]
type MutationTarget = tuple[JsonObject, str, JsonValue | None]

LINKER_MUTATIONS: tuple[LinkerMutation, ...] = (
    "root-unknown",
    "import-missing",
    "import-unknown",
    "import-bool-line",
    "import-bad-level",
    "import-over-level",
    "alias-missing",
    "alias-unknown",
    "alias-wrong-type",
    "class-missing",
    "class-unknown",
    "class-bad-line",
    "class-bad-expression",
    "function-missing",
    "function-unknown",
    "function-bad-span",
    "function-wrong-async",
    "function-unknown-class",
    "function-bad-return",
    "function-over-count",
    "parameter-missing",
    "parameter-unknown",
    "parameter-bad-annotation",
    "call-missing",
    "call-unknown",
    "call-bad-expression",
    "call-wrong-category",
    "subscript-missing",
    "subscript-unknown",
    "subscript-bad-expression",
    "subscript-wrong-category",
    "string-missing",
    "string-unknown",
    "string-over-bound",
    "with-missing",
    "with-unknown",
    "with-bad-expression",
    "reference-missing",
    "reference-unknown",
    "reference-bad-expression",
    "reference-wrong-category",
)


def _mutate_linker_ir(payload: JsonObject, mutation: LinkerMutation) -> None:
    ir = _json_object(payload["python_ir"], "python_ir")
    imports = _json_list(ir["imports"], "imports")
    classes = _json_list(ir["classes"], "classes")
    functions = _json_list(ir["functions"], "functions")
    references = _json_list(ir["module_references"], "module_references")
    import0 = _json_object(imports[0], "import")
    names = _json_list(import0["names"], "names")
    alias0 = _json_object(names[0], "alias")
    class0 = _json_object(classes[0], "class")
    function0 = _json_object(functions[0], "function")
    parameters = _json_list(function0["parameters"], "parameters")
    calls = _json_list(function0["calls"], "calls")
    subscripts = _json_list(function0["subscripts"], "subscripts")
    strings = _json_list(function0["strings"], "strings")
    with_bindings = _json_list(function0["with_bindings"], "with_bindings")
    parameter0 = _json_object(parameters[0], "parameter")
    call0 = _json_object(calls[0], "call")
    subscript0 = _json_object(subscripts[0], "subscript")
    string0 = _json_object(strings[0], "string")
    with0 = _json_object(with_bindings[0], "with")
    reference0 = _json_object(references[0], "reference")
    if mutation == "function-over-count":
        ir["functions"] = functions * 10_001
        return
    targets: dict[FieldMutation, MutationTarget] = {
        "root-unknown": (ir, "unknown", True),
        "import-missing": (import0, "line", None),
        "import-unknown": (import0, "unknown", True),
        "import-bool-line": (import0, "line", True),
        "import-bad-level": (import0, "level", -1),
        "import-over-level": (import0, "level", 10_001),
        "alias-missing": (alias0, "name", None),
        "alias-unknown": (alias0, "unknown", True),
        "alias-wrong-type": (alias0, "asname", 1),
        "class-missing": (class0, "name", None),
        "class-unknown": (class0, "unknown", True),
        "class-bad-line": (class0, "line", 0),
        "class-bad-expression": (class0, "bases", ["x +"]),
        "function-missing": (function0, "name", None),
        "function-unknown": (function0, "unknown", True),
        "function-bad-span": (function0, "end_line", 0),
        "function-wrong-async": (function0, "async", 1),
        "function-unknown-class": (function0, "class_name", "Missing"),
        "function-bad-return": (function0, "returns", "x +"),
        "parameter-missing": (parameter0, "name", None),
        "parameter-unknown": (parameter0, "unknown", True),
        "parameter-bad-annotation": (parameter0, "annotation", "x +"),
        "call-missing": (call0, "line", None),
        "call-unknown": (call0, "unknown", True),
        "call-bad-expression": (call0, "expression", "x +"),
        "call-wrong-category": (call0, "expression", "value"),
        "subscript-missing": (subscript0, "line", None),
        "subscript-unknown": (subscript0, "unknown", True),
        "subscript-bad-expression": (subscript0, "expression", "x +"),
        "subscript-wrong-category": (subscript0, "expression", "value"),
        "string-missing": (string0, "value", None),
        "string-unknown": (string0, "unknown", True),
        "string-over-bound": (string0, "value", "x" * 1025),
        "with-missing": (with0, "name", None),
        "with-unknown": (with0, "unknown", True),
        "with-bad-expression": (with0, "expression", "x +"),
        "reference-missing": (reference0, "line", None),
        "reference-unknown": (reference0, "unknown", True),
        "reference-bad-expression": (reference0, "expression", "x +"),
        "reference-wrong-category": (reference0, "expression", "helper()"),
    }
    target, key, value = targets[mutation]
    if value is None:
        target.pop(key)
    else:
        target[key] = value


@pytest.fixture(scope="module")
def canonical_linker_cache(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("canonical-linker-repo")
    target = "services/demo/sample.py"
    _write(
        root,
        target,
        """
            import os as operating_system

            class Demo(Base):
                def run(self, value: str) -> str:
                    with open("name") as stream:
                        return operating_system.environ["KEY"] + helper(value)

            RESULT = operating_system.name
        """,
    )
    _write(root, "services/demo/other.py", "def other(): return 1")
    canonical = tmp_path_factory.mktemp("canonical-linker-cache") / "canonical.sqlite"
    index_builder.build(root, canonical, force=True)
    return root, canonical


def test_python_cache_payload_contains_only_closed_linker_observations(
    canonical_linker_cache: tuple[Path, Path],
) -> None:
    _root, canonical = canonical_linker_cache
    with _connection(canonical) as connection:
        payload = connection.execute(
            "SELECT payload FROM file_extractions WHERE path=?", ("services/demo/sample.py",)
        ).fetchone()[0]
    parsed = payload_object(payload)
    assert set(parsed) == {
        "component_name",
        "edges",
        "errors",
        "format",
        "generated",
        "is_test",
        "language",
        "nodes",
        "path",
        "python_ir",
        "search_content",
        "source_digest",
        "source_lines",
        "typescript_imports",
    }
    python_ir = _json_object(parsed["python_ir"], "python_ir")
    assert set(python_ir) == {"imports", "classes", "functions", "module_references"}
    import_record = _json_object(_json_list(python_ir["imports"], "imports")[0], "import")
    assert set(import_record) == {"line", "from", "module", "level", "names"}
    alias = _json_object(_json_list(import_record["names"], "names")[0], "alias")
    assert set(alias) == {"name", "asname"}
    class_record = _json_object(_json_list(python_ir["classes"], "classes")[0], "class")
    assert set(class_record) == {"name", "line", "bases"}
    function = _json_object(_json_list(python_ir["functions"], "functions")[0], "function")
    assert set(function) == {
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
    parameter = _json_object(_json_list(function["parameters"], "parameters")[0], "parameter")
    assert set(parameter) == {"name", "annotation"}
    call = _json_object(_json_list(function["calls"], "calls")[0], "call")
    subscript = _json_object(_json_list(function["subscripts"], "subscripts")[0], "subscript")
    reference = _json_object(
        _json_list(python_ir["module_references"], "module_references")[0], "reference"
    )
    assert set(call) == set(subscript) == set(reference) == {"line", "expression"}
    string = _json_object(_json_list(function["strings"], "strings")[0], "string")
    assert set(string) == {"line", "value"}
    with_binding = _json_object(_json_list(function["with_bindings"], "with_bindings")[0], "with")
    assert set(with_binding) == {"line", "name", "expression"}


@pytest.mark.parametrize("mutation", LINKER_MUTATIONS)
def test_incremental_cache_rejects_malformed_linker_shapes_from_canonical_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: LinkerMutation,
    canonical_linker_cache: tuple[Path, Path],
) -> None:
    root, canonical = canonical_linker_cache
    target = "services/demo/sample.py"
    reuse_database = tmp_path / f"reuse-{mutation}.sqlite"
    copy2(canonical, reuse_database)
    with _connection(reuse_database) as connection:
        payload = connection.execute(
            "SELECT payload FROM file_extractions WHERE path=?", (target,)
        ).fetchone()[0]
        parsed = payload_object(payload)
        _mutate_linker_ir(parsed, mutation)
        mutated = json.dumps(
            parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        connection.execute(
            "UPDATE file_extractions SET payload=?, payload_bytes=?, payload_digest=?, "
            "canonical_bytes=?, canonical_digest=? WHERE path=?",
            (
                mutated,
                len(mutated),
                hashlib.sha256(mutated).hexdigest(),
                len(mutated),
                hashlib.sha256(mutated).hexdigest(),
                target,
            ),
        )
    extracted, _reset = _count_extractions(monkeypatch)
    warm = tmp_path / f"warm-{mutation}.sqlite"
    clean = tmp_path / f"clean-{mutation}.sqlite"

    index_builder.build(root, warm, force=True, reuse_database=reuse_database)
    index_builder.build(root, clean, force=True)

    assert extracted == [target, "services/demo/other.py", target]
    assert _projection(warm) == _projection(clean)
