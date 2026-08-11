"""Consistency checks for generated API summaries."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPOSITORY_ROOT = Path(__file__).parents[1]
API_ROOT = REPOSITORY_ROOT / "docs" / "reference" / "api"
PLANNER_API = REPOSITORY_ROOT.parent / "planner" / ".config" / "index" / "api.json"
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


def test_generated_api_index_matches_live_griffe_symbols() -> None:
    generator = _generator_module()
    components = generator.canonical_components(
        [generator.component_api(component, REPOSITORY_ROOT) for component in generator.COMPONENTS]
    )
    current = json.loads(PLANNER_API.read_text(encoding="utf-8"))

    assert current["source_path"] == "."
    assert current["components"] == [
        {
            "id": component["id"],
            "title": component["title"],
            "path": component["path"],
            "package": component["package"],
            "module_count": component["module_count"],
            "symbol_count": component["symbol_count"],
        }
        for component in components
    ]
    assert current["symbols"] == sorted(
        (symbol for component in components for symbol in component["symbols"]),
        key=generator.canonical_symbol_key,
    )


def test_generation_timestamp_is_reproducible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generator = _generator_module()
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "0")

    assert generator.generation_timestamp(REPOSITORY_ROOT) == "1970-01-01T00:00:00Z"
    assert generator.generation_timestamp(REPOSITORY_ROOT) == "1970-01-01T00:00:00Z"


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
        generator.write_indexes(planner_root, source_root, "1970-01-01T00:00:00Z", input_components)
        generator.write_repo_map(source_root, planner_root, "1970-01-01T00:00:00Z", input_components)
        paths = [
            *sorted((source_root / "docs" / "reference" / "api").glob("*.md")),
            source_root / "docs" / "repo_map.txt",
            planner_root / ".config" / "index" / "api.json",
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
