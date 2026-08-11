#!/usr/bin/env python3
"""Generate Griffe-backed API docs and compact agent repo map."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Component:
    id: str
    title: str
    path: str
    search_path: str
    package: str
    role: str


COMPONENTS: tuple[Component, ...] = (
    Component(
        "packages-core",
        "ContextUnity Core",
        "packages/core",
        "packages/core/src",
        "contextunity.core",
        "Kernel, SDK, ContextUnit, auth, config, discovery, manifest contracts.",
    ),
    Component(
        "packages-cli",
        "ContextUnity CLI",
        "packages/cli",
        "packages/cli/src",
        "contextunity.cli",
        "Unified local platform CLI, config commands, local supervisor, operational entrypoints.",
    ),
    Component(
        "services-brain",
        "ContextBrain",
        "services/brain",
        "services/brain/src",
        "contextunity.brain",
        "Memory service: knowledge, graph, episodic/user facts, Blackboard, traces, storage backends.",
    ),
    Component(
        "services-router",
        "ContextRouter",
        "services/router",
        "services/router/src",
        "contextunity.router",
        "Graph compiler/runtime, model/tool routing, federated execution, telemetry, privacy masking.",
    ),
    Component(
        "services-shield",
        "ContextShield",
        "services/shield",
        "services/shield/src",
        "contextunity.shield",
        "Policy, firewall, secrets, signing, delegation, PKI/security boundaries.",
    ),
    Component(
        "services-forge",
        "ContextForge",
        "services/forge",
        "services/forge/src",
        "contextunity.forge",
        "Observability dashboards (GridViewSpec) and unified MCP devtools surface.",
    ),
    Component(
        "services-worker",
        "ContextWorker",
        "services/worker",
        "services/worker/src",
        "contextunity.worker",
        "Workflow/job execution, scheduling, Worker service API.",
    ),
)

EXCLUDED_PARTS = {
    "__pycache__",
    ".venv",
    "node_modules",
    "migrations",
    "static",
    "locale",
    "egg-info",
}
EXCLUDED_SUFFIXES = ("_pb2.py", "_pb2_grpc.py", ".min.js")


def generation_timestamp(contextunity_root: Path) -> str:
    """Return reproducible provenance from SOURCE_DATE_EPOCH or the Git revision."""
    raw_epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if raw_epoch is None:
        raw_epoch = subprocess.run(
            ["git", "show", "-s", "--format=%ct", "HEAD"],
            cwd=contextunity_root,
            capture_output=True,
            check=True,
            text=True,
        ).stdout.strip()
    return datetime.fromtimestamp(int(raw_epoch), UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def rel(path: Path, base: Path) -> str:
    return path.resolve().relative_to(base.resolve()).as_posix()


def clean_output(text: str) -> str:
    """Normalize generated text so repository whitespace checks stay clean."""
    return "\n".join(line.rstrip() for line in text.splitlines()).rstrip() + "\n"


def rel_from(path: Path, base: Path) -> str:
    return os.path.relpath(path.resolve(), base.resolve())


def should_skip_path(path: str) -> bool:
    parts = set(Path(path).parts)
    return bool(parts & EXCLUDED_PARTS) or path.endswith(EXCLUDED_SUFFIXES)


def annotation_to_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        cls = value.get("cls")
        if cls == "ExprName":
            return str(value.get("name", ""))
        if cls == "ExprAttribute":
            prefix = annotation_to_str(value.get("parent"))
            name = str(value.get("name", ""))
            return f"{prefix}.{name}" if prefix else name
        if cls == "ExprSubscript":
            left = annotation_to_str(value.get("left"))
            slice_value = annotation_to_str(value.get("slice"))
            # Griffe represents tuple[...] as ExprSubscript with left=tuple and slice=ExprTuple.
            if left == "tuple":
                return f"tuple[{slice_value}]"
            if left == "dict":
                return f"dict[{slice_value}]"
            if slice_value:
                return f"{left}[{slice_value}]"
            return left
        if cls == "ExprBinOp":
            left = annotation_to_str(value.get("left"))
            right = annotation_to_str(value.get("right"))
            op = value.get("operator", "|")
            return f"{left} {op} {right}".strip()
        if cls == "ExprTuple":
            elements_raw = value.get("elements")
            elements = [annotation_to_str(item) for item in elements_raw] if isinstance(elements_raw, list) else []
            # Griffe emits the slice of dict[...]/tuple[...] as an ExprTuple even when
            # the source uses square-bracket syntax. Render it as comma-separated
            # elements without parentheses so the surrounding brackets are clean.
            return ", ".join(elements)
        if "name" in value:
            return str(value["name"])
    if isinstance(value, list):
        return ", ".join(annotation_to_str(item) for item in value)
    return str(value)


def doc_summary(obj: dict[str, Any]) -> str:
    raw = obj.get("docstring")
    if isinstance(raw, dict):
        text = str(raw.get("value", ""))
    elif isinstance(raw, str):
        text = raw
    else:
        text = ""
    for line in text.strip().splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def canonical_component_key(component: dict[str, Any]) -> tuple[str, str, str, str]:
    """Return the stable ordering key for a generated component."""
    return (
        str(component.get("id", "")),
        str(component.get("package", "")),
        str(component.get("path", "")),
        str(component.get("title", "")),
    )


def canonical_module_key(module: dict[str, Any]) -> tuple[str, str, str]:
    """Return the stable ordering key for a generated module."""
    return (
        str(module.get("name", "")),
        str(module.get("path", "")),
        str(module.get("summary", "")),
    )


def canonical_symbol_key(symbol: dict[str, Any]) -> tuple[str, str, str, str, str, str, str, str]:
    """Return the stable ordering key for a generated public symbol."""
    return (
        str(symbol.get("component", "")),
        str(symbol.get("qualified_name", "")),
        str(symbol.get("kind", "")),
        str(symbol.get("name", "")),
        str(symbol.get("signature", "")),
        str(symbol.get("summary", "")),
        str(symbol.get("path", "")),
        str(symbol.get("line", "")),
    )


def canonical_components(components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy and canonically order component, module, and symbol collections."""
    canonicalized = []
    for component in components:
        normalized = dict(component)
        normalized["modules"] = []
        for module in sorted(component.get("modules", []), key=canonical_module_key):
            normalized_module = dict(module)
            normalized_module["symbols"] = sorted(module.get("symbols", []), key=canonical_symbol_key)
            normalized["modules"].append(normalized_module)
        normalized["symbols"] = sorted(component.get("symbols", []), key=canonical_symbol_key)
        canonicalized.append(normalized)
    return sorted(canonicalized, key=canonical_component_key)


def signature(obj: dict[str, Any]) -> str:
    kind = obj.get("kind")
    name = str(obj.get("name", ""))
    if kind == "class":
        return f"class {name}"
    if kind != "function":
        return name
    params: list[tuple[str, str]] = []
    for param in obj.get("parameters") or []:
        if not isinstance(param, dict):
            continue
        pname = param.get("name", "")
        if pname == "self":
            continue
        annot = annotation_to_str(param.get("annotation"))
        default = param.get("default")
        kind_param = param.get("kind", "positional")
        rendered = str(pname)
        if kind_param == "keyword-only":
            rendered = f"*{rendered}"
        elif kind_param == "var-positional":
            rendered = f"*{rendered}"
        elif kind_param == "var-keyword":
            rendered = f"**{rendered}"
        if annot:
            rendered += f": {annot}"
        if default not in (None, ""):
            rendered += f" = {default}"
        params.append((str(kind_param), rendered))
    # Normalize keyword-only parameters so the '*' separator appears once.
    positional_parts: list[str] = []
    keyword_parts: list[str] = []
    for kind_param, rendered in params:
        if kind_param == "keyword-only":
            # Strip any leading * marker from the rendered text; we add the separator separately.
            clean = rendered.lstrip("*")
            keyword_parts.append(clean)
        else:
            positional_parts.append(rendered)
    final_parts: list[str] = []
    final_parts.extend(positional_parts)
    if keyword_parts:
        final_parts.append("*")
        final_parts.extend(keyword_parts)
    returns = annotation_to_str(obj.get("returns"))
    suffix = f" -> {returns}" if returns else ""
    return f"{name}({', '.join(final_parts)}){suffix}"


def walk_public(
    obj: dict[str, Any], *, component_id: str, out_modules: dict[str, dict[str, Any]], out_symbols: list[dict[str, Any]]
) -> None:
    members = obj.get("members") or {}
    for member in members.values():
        if not isinstance(member, dict):
            continue
        path = str(member.get("relative_filepath") or "")
        if path and should_skip_path(path):
            continue
        kind = member.get("kind")
        if kind == "module":
            module_name = str(member.get("path") or member.get("name") or "")
            out_modules.setdefault(
                module_name,
                {
                    "name": module_name,
                    "path": path,
                    "summary": doc_summary(member),
                    "symbols": [],
                },
            )
            walk_public(member, component_id=component_id, out_modules=out_modules, out_symbols=out_symbols)
            continue
        if kind not in {"class", "function"}:
            walk_public(member, component_id=component_id, out_modules=out_modules, out_symbols=out_symbols)
            continue
        if member.get("is_private") or member.get("is_special"):
            continue
        qualified = str(member.get("path") or member.get("name") or "")
        module_name = qualified.rsplit(".", 1)[0] if "." in qualified else qualified
        symbol = {
            "component": component_id,
            "qualified_name": qualified,
            "name": str(member.get("name") or ""),
            "kind": str(kind),
            "signature": signature(member),
            "summary": doc_summary(member),
            "path": path,
            "line": member.get("lineno"),
        }
        out_symbols.append(symbol)
        out_modules.setdefault(module_name, {"name": module_name, "path": path, "summary": "", "symbols": []})
        out_modules[module_name]["symbols"].append(symbol)
        walk_public(member, component_id=component_id, out_modules=out_modules, out_symbols=out_symbols)


def run_griffe(component: Component, source_root: Path) -> dict[str, Any]:
    griffe = shutil.which("griffe")
    if griffe is None:
        raise RuntimeError("griffe executable not found. Install with: uv tool install griffe")
    search = source_root / component.search_path
    if not search.exists():
        raise RuntimeError(f"Search path does not exist: {search}")
    with tempfile.TemporaryDirectory(prefix="cu-griffe-") as tmp:
        out = Path(tmp) / f"{component.id}.json"
        cmd = [
            griffe,
            "dump",
            component.package,
            "--search",
            str(search),
            "--docstyle",
            "google",
            "--no-inspection",
            "--full",
            "--log-level",
            "ERROR",
            "--output",
            str(out),
        ]
        subprocess.run(cmd, check=True, cwd=source_root)
        return json.loads(out.read_text(encoding="utf-8"))


def component_api(component: Component, source_root: Path) -> dict[str, Any]:
    raw = run_griffe(component, source_root)
    modules: dict[str, dict[str, Any]] = {}
    symbols: list[dict[str, Any]] = []
    for obj in raw.values():
        if isinstance(obj, dict):
            walk_public(obj, component_id=component.id, out_modules=modules, out_symbols=symbols)
    return canonical_components(
        [
            {
                "id": component.id,
                "title": component.title,
                "path": component.path,
                "package": component.package,
                "role": component.role,
                "module_count": len(modules),
                "symbol_count": len(symbols),
                "modules": list(modules.values()),
                "symbols": symbols,
            }
        ]
    )[0]


def tests_for_component(source_root: Path, component: Component, limit: int = 24) -> list[str]:
    root = source_root / component.path
    tests = []
    if root.exists():
        for path in root.rglob("*.py"):
            rpath = rel(path, source_root)
            if should_skip_path(rpath):
                continue
            if "test" in path.name.lower() or "/tests/" in f"/{rpath}":
                tests.append(rpath)
    return sorted(tests)[:limit]


def anchor_files(source_root: Path, component: Component, limit: int = 10) -> list[str]:
    root = source_root / component.path
    candidates = ["README.md", "AGENTS.md", "pyproject.toml"]
    anchors = []
    for name in candidates:
        path = root / name
        if path.exists():
            anchors.append(rel(path, source_root))
    for pattern in (
        "**/*service*.py",
        "**/*server*.py",
        "**/schema.py",
        "**/models.py",
        "**/config.py",
        "**/cli.py",
        "**/*.proto",
    ):
        for path in sorted(root.glob(pattern)):
            rpath = rel(path, source_root)
            if not should_skip_path(rpath):
                anchors.append(rpath)
            if len(anchors) >= limit:
                return anchors
    return anchors


def write_api_docs(contextunity_root: Path, generated_at: str, components: list[dict[str, Any]]) -> None:
    components = canonical_components(components)
    out_dir = contextunity_root / "docs" / "reference" / "api"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    index_lines = [
        "# API Reference",
        "",
        "Generated from Python AST and docstrings with Griffe.",
        "",
        f"Generated: `{generated_at}`",
        "",
    ]
    for comp in components:
        index_lines.append(
            f"- [{comp['title']}]({comp['id']}.md) - {comp['module_count']} modules, {comp['symbol_count']} public classes/functions/methods"
        )
    (out_dir / "index.md").write_text(clean_output("\n".join(index_lines)), encoding="utf-8")

    for comp in components:
        lines = [
            f"# {comp['title']}",
            "",
            "Generated from Python AST and docstrings with Griffe.",
            "",
            f"Component: `{comp['id']}`",
            f"Package: `{comp['package']}`",
            f"Code path: `{comp['path']}`",
            f"Role: {comp['role']}",
            "",
            f"Modules: `{comp['module_count']}`",
            f"Public classes/functions/methods: `{comp['symbol_count']}`",
            "",
        ]
        for module in comp["modules"]:
            symbols = module["symbols"]
            if not symbols and not module.get("summary"):
                continue
            lines.append(f"## `{module['name']}`")
            lines.append("")
            if module.get("path"):
                lines.append(f"Path: `{module['path']}`")
                lines.append("")
            if module.get("summary"):
                lines.append(str(module["summary"]))
                lines.append("")
            for symbol in symbols[:30]:
                heading = "Class" if symbol["kind"] == "class" else "Function"
                lines.append(f"### {heading} `{symbol['name']}`")
                lines.append("")
                lines.append("```python")
                lines.append(symbol["signature"])
                lines.append("```")
                lines.append("")
                if symbol.get("summary"):
                    lines.append(str(symbol["summary"]))
                    lines.append("")
            if len(symbols) > 30:
                lines.append(
                    f"_Module has {len(symbols) - 30} more public symbols; see JSON index for the complete list._"
                )
                lines.append("")
        (out_dir / f"{comp['id']}.md").write_text(clean_output("\n".join(lines)), encoding="utf-8")


def write_indexes(planner_root: Path, source_root: Path, generated_at: str, components: list[dict[str, Any]]) -> None:
    components = canonical_components(components)
    index_dir = planner_root / ".config" / "index"
    index_dir.mkdir(parents=True, exist_ok=True)
    symbols = sorted(
        (symbol for comp in components for symbol in comp["symbols"]),
        key=canonical_symbol_key,
    )
    api_index = {
        "generated_at": generated_at,
        "engine": "griffe",
        "source_path": ".",
        "components": [
            {
                "id": comp["id"],
                "title": comp["title"],
                "path": comp["path"],
                "package": comp["package"],
                "module_count": comp["module_count"],
                "symbol_count": comp["symbol_count"],
            }
            for comp in components
        ],
        "symbols": symbols,
    }
    (index_dir / "api.json").write_text(json.dumps(api_index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_repo_map(
    contextunity_root: Path, planner_root: Path, generated_at: str, components: list[dict[str, Any]]
) -> None:
    components = canonical_components(components)
    out = contextunity_root / "docs" / "repo_map.txt"
    lines = [
        "# ContextUnity Repo Map",
        "",
        "Generated for agent orientation. Use as an index, not as architectural proof.",
        f"Generated: {generated_at}",
        "Engine: griffe + curated component anchors",
        "Canonical detailed API docs: docs/reference/api/index.md",
        "Canonical API JSON: ../planner/.config/index/api.json",
        "",
        "## Scope",
        "",
        "Included: packages/core, packages/cli, services/brain, services/router, services/shield, services/forge, services/worker.",
        "Excluded: extensions, migrations, egg-info, generated protobuf stubs, static/vendor assets, minified bundles.",
        "",
        "## Components",
        "",
    ]
    for comp in components:
        component = next(item for item in COMPONENTS if item.id == comp["id"])
        api_path = contextunity_root / "docs" / "reference" / "api" / f"{comp['id']}.md"
        lines.extend(
            [
                f"### {comp['title']}",
                "",
                f"- Path: `{comp['path']}`",
                f"- Package: `{comp['package']}`",
                f"- Role: {comp['role']}",
                f"- API: `{rel_from(api_path, contextunity_root)}`",
                f"- Modules indexed: {comp['module_count']}",
                f"- Public symbols indexed: {comp['symbol_count']}",
                "",
                "Key anchors:",
            ]
        )
        for anchor in anchor_files(contextunity_root, component):
            lines.append(f"- `{anchor}`")
        tests = tests_for_component(contextunity_root, component)
        if tests:
            lines.append("")
            lines.append("Test anchors:")
            for test in tests[:6]:
                lines.append(f"- `{test}`")
        top_modules = sorted(
            (
                module
                for module in comp["modules"]
                if module["symbols"] and not module["name"].rsplit(".", 1)[-1][:1].isupper()
            ),
            key=lambda module: (-len(module["symbols"]), canonical_module_key(module)),
        )[:6]
        if top_modules:
            lines.append("")
            lines.append("Symbol-dense modules:")
            for module in top_modules:
                lines.append(f"- `{module['name']}` ({len(module['symbols'])} symbols)")
        lines.append("")
    lines.extend(
        [
            "## Agent Use",
            "",
            "1. Start here to choose likely files.",
            "2. Verify any claim by reading the target source file.",
            "3. Use `docs/reference/api/*` for signatures/docstrings.",
            "4. Use `rg` or ast-grep for exact evidence before editing.",
            "",
        ]
    )
    out.write_text(clean_output("\n".join(lines)), encoding="utf-8")


def default_contextunity_root() -> Path:
    script_root = Path(__file__).resolve().parents[4]
    if (script_root / "AGENTS.md").exists() and (script_root / "packages").exists():
        return script_root
    cwd = Path.cwd().resolve()
    if (cwd / "AGENTS.md").exists() and (cwd / "packages").exists():
        return cwd
    if (cwd / "contextunity" / "AGENTS.md").exists():
        return cwd / "contextunity"
    return script_root


def default_planner_root(contextunity_root: Path) -> Path:
    sibling = contextunity_root.parent / "planner"
    if sibling.exists():
        return sibling
    return Path.cwd().resolve() / "planner"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contextunity-root")
    parser.add_argument("--planner-root")
    args = parser.parse_args()

    contextunity_root = (
        Path(args.contextunity_root).resolve() if args.contextunity_root else default_contextunity_root()
    )
    planner_root = Path(args.planner_root).resolve() if args.planner_root else default_planner_root(contextunity_root)
    generated_at = generation_timestamp(contextunity_root)

    components = []
    for component in COMPONENTS:
        print(f"Generating {component.id} from {component.package}...", file=sys.stderr)
        data = component_api(component, contextunity_root)
        components.append(data)

    write_api_docs(contextunity_root, generated_at, components)
    write_indexes(planner_root, contextunity_root, generated_at, components)
    write_repo_map(contextunity_root, planner_root, generated_at, components)

    print(f"Generated API docs for {len(components)} components.")
    print(f"Updated {contextunity_root / 'docs' / 'reference' / 'api'}")
    print(f"Updated {planner_root / '.config' / 'index' / 'api.json'}")
    print(f"Updated {contextunity_root / 'docs' / 'repo_map.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
