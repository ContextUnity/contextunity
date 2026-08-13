"""Consistency checks for generated API summaries."""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPOSITORY_ROOT = Path(__file__).parents[1]
API_ROOT = REPOSITORY_ROOT / "docs" / "reference" / "api"
GENERATOR = REPOSITORY_ROOT / ".agents" / "skills" / "griffe-api-docs" / "scripts" / "generate_api_docs.py"


def _generator_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("contextunity_generated_api_docs", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_generated_api_summaries_match_component_headers() -> None:
    index = (API_ROOT / "index.md").read_text(encoding="utf-8")
    repo_map = (REPOSITORY_ROOT / "docs" / "repo_map.txt").read_text(encoding="utf-8")
    entries = re.findall(
        r"^- \[(?P<title>[^]]+)]\((?P<file>[^)]+)\) - "
        r"(?P<modules>\d+) modules, (?P<symbols>\d+) public classes/functions/methods$",
        index,
        flags=re.MULTILINE,
    )
    assert entries

    for title, filename, modules, symbols in entries:
        component = (API_ROOT / filename).read_text(encoding="utf-8")
        assert re.search(rf"^Modules: `{modules}`$", component, flags=re.MULTILINE)
        assert re.search(
            rf"^Public classes/functions/methods: `{symbols}`$",
            component,
            flags=re.MULTILINE,
        )
        repo_section = re.search(
            rf"^### {re.escape(title)}$.*?(?=^### |\Z)",
            repo_map,
            flags=re.MULTILINE | re.DOTALL,
        )
        assert repo_section is not None
        assert f"- Modules indexed: {modules}" in repo_section.group()
        assert f"- Public symbols indexed: {symbols}" in repo_section.group()


def test_generation_timestamp_is_reproducible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generator = _generator_module()
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "0")

    assert generator.generation_timestamp(REPOSITORY_ROOT) == "1970-01-01T00:00:00Z"
    assert generator.generation_timestamp(REPOSITORY_ROOT) == "1970-01-01T00:00:00Z"


def test_signature_renders_serialized_griffe_expressions() -> None:
    generator = _generator_module()
    annotated = {
        "cls": "ExprSubscript",
        "left": {"cls": "ExprName", "name": "Annotated"},
        "slice": {
            "cls": "ExprTuple",
            "elements": [
                {"cls": "ExprName", "name": "str"},
                {"cls": "ExprLiteral", "value": "source path"},
            ],
        },
    }
    default = {
        "cls": "ExprCall",
        "function": {
            "cls": "ExprAttribute",
            "values": [
                {"cls": "ExprName", "name": "pydantic"},
                {"cls": "ExprName", "name": "Field"},
            ],
        },
        "arguments": [
            {
                "cls": "ExprKeyword",
                "name": "default_factory",
                "value": {"cls": "ExprName", "name": "list"},
            },
            {
                "cls": "ExprKeyword",
                "name": "description",
                "value": {"cls": "ExprLiteral", "value": "source paths"},
            },
        ],
    }

    rendered = generator.signature(
        {
            "kind": "function",
            "name": "configure",
            "parameters": [{"name": "sources", "annotation": annotated, "default": default}],
            "returns": {
                "cls": "ExprSubscript",
                "left": {"cls": "ExprName", "name": "list"},
                "slice": {"cls": "ExprName", "name": "str"},
            },
        }
    )

    assert rendered == (
        'configure(sources: Annotated[str, "source path"] = '
        'pydantic.Field(default_factory=list, description="source paths")) -> list[str]'
    )
    assert "{'cls':" not in rendered


def test_signature_preserves_tuple_defaults_and_comprehensions() -> None:
    generator = _generator_module()
    rendered = generator.signature(
        {
            "kind": "function",
            "name": "configure",
            "parameters": [
                {
                    "name": "pair",
                    "default": {
                        "cls": "ExprTuple",
                        "elements": ["'cli'", "50151"],
                        "implicit": False,
                    },
                },
                {
                    "name": "names",
                    "default": {
                        "cls": "ExprGeneratorExp",
                        "element": {"cls": "ExprName", "name": "name"},
                        "generators": [
                            {
                                "cls": "ExprComprehension",
                                "target": {"cls": "ExprName", "name": "name"},
                                "iterable": {"cls": "ExprName", "name": "items"},
                                "conditions": [],
                                "is_async": False,
                            }
                        ],
                    },
                },
            ],
        }
    )

    assert rendered == "configure(pair = ('cli', 50151), names = (name for name in items))"
    ast.parse(f"def {rendered}:\n    pass\n")


def test_signature_preserves_lambda_defaults() -> None:
    generator = _generator_module()
    rendered = generator.signature(
        {
            "kind": "function",
            "name": "configure",
            "parameters": [
                {
                    "name": "predicate",
                    "default": {
                        "cls": "ExprLambda",
                        "parameters": [{"cls": "ExprParameter", "name": "value"}],
                        "body": {
                            "cls": "ExprCompare",
                            "left": "'ok'",
                            "operators": ["in"],
                            "comparators": [
                                {
                                    "cls": "ExprCall",
                                    "function": {
                                        "cls": "ExprAttribute",
                                        "values": [
                                            {"cls": "ExprName", "name": "value"},
                                            {"cls": "ExprName", "name": "lower"},
                                        ],
                                    },
                                    "arguments": [],
                                }
                            ],
                        },
                    },
                }
            ],
        }
    )

    assert rendered == "configure(predicate = lambda value: 'ok' in value.lower())"
    ast.parse(f"def {rendered}:\n    pass\n")


def test_signature_preserves_parameter_kinds_and_separators() -> None:
    generator = _generator_module()

    rendered = generator.signature(
        {
            "kind": "function",
            "name": "configure",
            "parameters": [
                {"name": "path", "kind": "positional-only"},
                {"name": "mode", "kind": "positional or keyword"},
                {"name": "values", "kind": "variadic positional"},
                {"name": "strict", "kind": "keyword-only"},
                {"name": "options", "kind": "variadic keyword"},
            ],
        }
    )

    assert rendered == "configure(path, /, mode, *values, strict, **options)"
    assert (
        generator.signature(
            {
                "kind": "function",
                "name": "configure",
                "parameters": [
                    {"name": "first", "kind": "keyword-only"},
                    {"name": "second", "kind": "keyword-only"},
                ],
            }
        )
        == "configure(*, first, second)"
    )
    ast.parse(f"def {rendered}:\n    pass\n")


def test_signature_ignores_serialized_variadic_defaults() -> None:
    generator = _generator_module()
    rendered = generator.signature(
        {
            "kind": "function",
            "name": "eval",
            "parameters": [
                {"name": "args", "kind": "var-positional", "default": "()"},
                {"name": "kwargs", "kind": "var-keyword", "default": "{}"},
            ],
        }
    )

    assert rendered == "eval(*args, **kwargs)"
    ast.parse(f"def {rendered}:\n    pass\n")


def test_signature_strips_only_bound_classmethod_cls() -> None:
    generator = _generator_module()
    parameters = [{"name": "cls", "kind": "positional"}, {"name": "value", "kind": "positional"}]

    assert (
        generator.signature(
            {"kind": "function", "name": "build", "decorators": ["classmethod"], "parameters": parameters}
        )
        == "build(value)"
    )
    assert generator.signature({"kind": "function", "name": "build", "parameters": parameters}) == "build(cls, value)"


@pytest.mark.parametrize(
    ("decorators", "expected"),
    [
        ([{"value": {"cls": "ExprName", "name": "classmethod"}}], "build(value)"),
        ([{"value": {"cls": "ExprName", "name": "notaclassmethod"}}], "build(cls, value)"),
        (
            [
                {
                    "value": {
                        "cls": "ExprAttribute",
                        "values": [
                            {"cls": "ExprName", "name": "builtins"},
                            {"cls": "ExprName", "name": "classmethod"},
                        ],
                    }
                }
            ],
            "build(value)",
        ),
        (
            [
                {
                    "value": {
                        "cls": "ExprAttribute",
                        "values": [
                            {"cls": "ExprName", "name": "lookalike"},
                            {"cls": "ExprName", "name": "classmethod"},
                        ],
                    }
                }
            ],
            "build(cls, value)",
        ),
        (
            [
                {
                    "value": {
                        "cls": "ExprAttribute",
                        "values": [
                            {"cls": "ExprName", "name": "builtins"},
                            {"cls": "ExprName", "name": "notaclassmethod"},
                        ],
                    }
                }
            ],
            "build(cls, value)",
        ),
        ([], "build(cls, value)"),
    ],
    ids=(
        "bare-exact",
        "containing-lookalike",
        "canonical-qualified",
        "qualified-root-lookalike",
        "qualified-member-lookalike",
        "missing",
    ),
)
def test_signature_classmethod_fixture_requires_exact_normalized_identity(
    decorators: list[dict[str, object]],
    expected: str,
) -> None:
    generator = _generator_module()

    assert (
        generator.signature(
            {
                "kind": "function",
                "name": "build",
                "decorators": decorators,
                "parameters": [{"name": "cls", "kind": "positional"}, {"name": "value", "kind": "positional"}],
            }
        )
        == expected
    )


@pytest.mark.parametrize("existing_mode", [None, 0o600])
def test_per_file_publication_uses_portable_mode(
    tmp_path: Path,
    existing_mode: int | None,
) -> None:
    generator = _generator_module()
    target = tmp_path / "output.txt"
    if existing_mode is not None:
        target.write_text("old\n", encoding="utf-8")
        target.chmod(existing_mode)

    stage = generator._stage_file(target, tmp_path, "output", "new\n")
    generator._publish_file(stage, target, tmp_path)

    assert target.read_text(encoding="utf-8") == "new\n"
    assert target.stat().st_mode & 0o777 == (existing_mode or 0o644)


def test_per_file_publication_rejects_final_target_symlink(tmp_path: Path) -> None:
    generator = _generator_module()
    destination = tmp_path / "destination.txt"
    destination.write_text("unchanged\n", encoding="utf-8")
    target = tmp_path / "output.txt"
    stage = generator._stage_file(target, tmp_path, "output", "replacement\n")
    target.symlink_to(destination)

    with pytest.raises(RuntimeError, match="symlink output"):
        generator._publish_file(stage, target, tmp_path)

    assert destination.read_text(encoding="utf-8") == "unchanged\n"
    assert not stage.exists()


def test_per_file_publication_rejects_resolved_parent_escape(tmp_path: Path) -> None:
    generator = _generator_module()
    allowed_root = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed_root.mkdir()
    outside.mkdir()
    (allowed_root / "escaped").symlink_to(outside, target_is_directory=True)

    with pytest.raises(RuntimeError, match="escapes declared root"):
        generator._stage_file(
            allowed_root / "escaped" / "output.txt",
            allowed_root,
            "output",
            "replacement\n",
        )

    assert not (outside / "output.txt").exists()


def test_api_docs_publication_is_per_file_not_whole_generation_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generator = _generator_module()
    output_dir = tmp_path / "docs" / "reference" / "api"
    output_dir.mkdir(parents=True)
    first = output_dir / "first.md"
    second = output_dir / "second.md"
    first.write_text("old first\n", encoding="utf-8")
    second.write_text("old second\n", encoding="utf-8")

    def rendered_files(_generated_at: str, _components: list[dict[str, Any]]) -> dict[str, str]:
        return {"first.md": "new first\n", "second.md": "new second\n"}

    monkeypatch.setattr(generator, "render_api_docs", rendered_files)
    publish_file = generator._publish_file
    publications = 0

    def fail_second_publication(stage: Path, target: Path, root: Path) -> None:
        nonlocal publications
        publications += 1
        if publications == 2:
            raise OSError("simulated publication failure")
        publish_file(stage, target, root)

    monkeypatch.setattr(generator, "_publish_file", fail_second_publication)

    with pytest.raises(OSError, match="simulated publication failure"):
        generator.write_api_docs(tmp_path, "1970-01-01T00:00:00Z", [])

    assert first.read_text(encoding="utf-8") == "new first\n"
    assert second.read_text(encoding="utf-8") == "old second\n"


def test_resolve_planner_root_prefers_immediate_sibling(tmp_path: Path) -> None:
    generator = _generator_module()
    workspace = tmp_path / "workspace"
    contextunity_root = workspace / "worktrees" / "checkout"
    immediate_planner = workspace / "worktrees" / "planner"
    workspace_planner = workspace / "planner"
    contextunity_root.mkdir(parents=True)
    immediate_planner.mkdir()
    workspace_planner.mkdir()

    assert generator.resolve_planner_root(contextunity_root) == immediate_planner


def test_resolve_planner_root_uses_workspace_sibling_for_linked_worktree(tmp_path: Path) -> None:
    generator = _generator_module()
    workspace = tmp_path / "workspace"
    contextunity_root = workspace / "worktrees" / "checkout"
    planner_root = workspace / "planner"
    contextunity_root.mkdir(parents=True)
    planner_root.mkdir()

    assert generator.resolve_planner_root(contextunity_root) == planner_root


def test_resolve_planner_root_retains_cwd_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generator = _generator_module()
    contextunity_root = tmp_path / "checkout"
    contextunity_root.mkdir()
    monkeypatch.chdir(tmp_path)

    assert generator.resolve_planner_root(contextunity_root) == tmp_path / "planner"


def test_writers_canonicalize_permuted_components_modules_and_symbols(tmp_path: Path) -> None:
    generator = _generator_module()
    source_root = tmp_path / "source"
    planner_root = tmp_path / "planner"
    for component in generator.COMPONENTS[:2]:
        (source_root / component.path).mkdir(parents=True)

    def symbol(component: str, module: str, name: str) -> dict[str, Any]:
        return {
            "component": component,
            "qualified_name": f"{module}.{name}",
            "name": name,
            "kind": "function",
            "signature": f"{name}()",
            "summary": f"{name} summary.",
            "path": f"{module.replace('.', '/')}.py",
            "line": 1,
        }

    components: list[dict[str, Any]] = []
    for component in generator.COMPONENTS[:2]:
        alpha_symbols = [
            symbol(component.id, f"{component.package}.alpha", "zeta"),
            symbol(component.id, f"{component.package}.alpha", "alpha"),
        ]
        beta_symbols = [
            symbol(component.id, f"{component.package}.beta", "omega"),
            symbol(component.id, f"{component.package}.beta", "beta"),
        ]
        components.append(
            {
                "id": component.id,
                "title": component.title,
                "path": component.path,
                "package": component.package,
                "role": component.role,
                "module_count": 2,
                "symbol_count": 4,
                "modules": [
                    {
                        "name": f"{component.package}.beta",
                        "path": beta_symbols[0]["path"],
                        "summary": "",
                        "symbols": beta_symbols,
                    },
                    {
                        "name": f"{component.package}.alpha",
                        "path": alpha_symbols[0]["path"],
                        "summary": "",
                        "symbols": alpha_symbols,
                    },
                ],
                "symbols": [*beta_symbols, *alpha_symbols],
            }
        )

    def generated_bytes(input_components: list[dict[str, Any]]) -> dict[str, bytes]:
        generator.write_api_docs(source_root, "1970-01-01T00:00:00Z", input_components)
        generator.write_repo_map(source_root, planner_root, "1970-01-01T00:00:00Z", input_components)
        paths = [
            *sorted((source_root / "docs" / "reference" / "api").glob("*.md")),
            source_root / "docs" / "repo_map.txt",
        ]
        return {str(path.relative_to(tmp_path)): path.read_bytes() for path in paths}

    canonical = generated_bytes(components)
    permuted = generated_bytes(
        [
            {
                **component,
                "modules": [
                    {**module, "symbols": list(reversed(module["symbols"]))}
                    for module in reversed(component["modules"])
                ],
                "symbols": list(reversed(component["symbols"])),
            }
            for component in reversed(components)
        ]
    )

    assert permuted == canonical
