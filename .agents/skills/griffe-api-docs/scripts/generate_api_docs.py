#!/usr/bin/env python3
"""Generate Griffe-backed API docs and compact agent repo map."""

from __future__ import annotations

import argparse
import errno
import json
import os
import shutil
import stat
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
    return os.path.relpath(_absolute(path), _absolute(base))


def should_skip_path(path: str) -> bool:
    parts = set(Path(path).parts)
    return bool(parts & EXCLUDED_PARTS) or path.endswith(EXCLUDED_SUFFIXES)


def _absolute(path: Path | str) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


_FSYNC_UNSUPPORTED = frozenset({errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP})


def _fsync_if_supported(fd: int) -> None:
    """Flush a file to disk where the active filesystem supports it."""
    try:
        os.fsync(fd)
    except OSError as error:
        if error.errno not in _FSYNC_UNSUPPORTED:
            raise


def _validated_target(target_path: Path, allowed_root: Path) -> Path:
    """Return a non-symlink target whose resolved parent stays below its root."""
    target_path = _absolute(target_path)
    allowed_root = _absolute(allowed_root).resolve()
    resolved_parent = target_path.parent.resolve()
    try:
        resolved_parent.relative_to(allowed_root)
    except ValueError as error:
        raise RuntimeError(f"Output escapes declared root: {target_path}") from error
    if target_path.is_symlink():
        raise RuntimeError(f"Refusing to replace symlink output: {target_path}")
    return target_path


def _stage_file(target_path: Path, allowed_root: Path, label: str, content: str) -> Path:
    """Write one output to a same-parent temporary file before publication."""
    target_path = _validated_target(target_path, allowed_root)
    parent = target_path.parent
    parent.mkdir(parents=True, exist_ok=True)
    target_path = _validated_target(target_path, allowed_root)
    mode = stat.S_IMODE(target_path.stat().st_mode) if target_path.exists() else 0o644
    fd, raw_stage_path = tempfile.mkstemp(prefix=f".{label}.", suffix=".tmp", dir=parent)
    stage_path = Path(raw_stage_path)
    try:
        stage_path.chmod(mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stage_file:
            stage_file.write(content)
            stage_file.flush()
            _fsync_if_supported(stage_file.fileno())
    except BaseException:
        stage_path.unlink(missing_ok=True)
        raise
    return stage_path


def _publish_file(stage_path: Path, target_path: Path, allowed_root: Path) -> None:
    """Replace one target with its complete same-parent staged file."""
    try:
        target_path = _validated_target(target_path, allowed_root)
        os.replace(stage_path, target_path)
    except BaseException:
        stage_path.unlink(missing_ok=True)
        raise


def annotation_to_str(value: object) -> str:
    """Render a serialized Griffe expression as stable Python source."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        cls = value.get("cls")
        if cls == "ExprName":
            return str(value.get("name", ""))
        if cls == "ExprAttribute":
            values = value.get("values")
            if isinstance(values, list):
                return ".".join(filter(None, (annotation_to_str(item) for item in values)))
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
            rendered = ", ".join(elements)
            if value.get("implicit", True):
                return rendered
            if len(elements) == 1:
                rendered += ","
            return f"({rendered})"
        if cls == "ExprCall":
            function = annotation_to_str(value.get("function"))
            arguments_raw = value.get("arguments")
            arguments = (
                [annotation_to_str(argument) for argument in arguments_raw] if isinstance(arguments_raw, list) else []
            )
            return f"{function}({', '.join(arguments)})" if function else f"({', '.join(arguments)})"
        if cls == "ExprKeyword":
            name = str(value.get("name", ""))
            rendered_value = annotation_to_str(value.get("value"))
            return f"{name}={rendered_value}" if name else rendered_value
        if cls == "ExprLiteral":
            literal = value.get("value")
            if isinstance(literal, str):
                return json.dumps(literal, ensure_ascii=False)
            return repr(literal)
        if cls in {"ExprList", "ExprSet"}:
            elements_raw = value.get("elements")
            elements = [annotation_to_str(item) for item in elements_raw] if isinstance(elements_raw, list) else []
            opening, closing = ("[", "]") if cls == "ExprList" else ("{", "}")
            return f"{opening}{', '.join(elements)}{closing}"
        if cls == "ExprDict":
            keys = value.get("keys")
            values = value.get("values")
            if isinstance(keys, list) and isinstance(values, list):
                items = [
                    f"{annotation_to_str(key)}: {annotation_to_str(item)}"
                    for key, item in zip(keys, values, strict=False)
                ]
                return f"{{{', '.join(items)}}}"
            return "{}"
        if cls == "ExprUnaryOp":
            return f"{value.get('operator', '')}{annotation_to_str(value.get('operand'))}"
        if cls == "ExprStarred":
            return f"*{annotation_to_str(value.get('expression'))}"
        if cls == "ExprGeneratorExp":
            element = annotation_to_str(value.get("element"))
            generators_raw = value.get("generators")
            generators = (
                [annotation_to_str(generator) for generator in generators_raw]
                if isinstance(generators_raw, list)
                else []
            )
            return f"({element} {' '.join(generators)})"
        if cls == "ExprComprehension":
            target = annotation_to_str(value.get("target"))
            iterable = annotation_to_str(value.get("iterable"))
            prefix = "async for" if value.get("is_async") else "for"
            conditions_raw = value.get("conditions")
            conditions = (
                [annotation_to_str(condition) for condition in conditions_raw]
                if isinstance(conditions_raw, list)
                else []
            )
            suffix = "".join(f" if {condition}" for condition in conditions)
            return f"{prefix} {target} in {iterable}{suffix}"
        if cls == "ExprLambda":
            parameters_raw = value.get("parameters")
            parameters = (
                [annotation_to_str(parameter) for parameter in parameters_raw]
                if isinstance(parameters_raw, list)
                else []
            )
            return f"lambda {', '.join(parameters)}: {annotation_to_str(value.get('body'))}"
        if cls == "ExprParameter":
            return str(value.get("name", ""))
        if cls == "ExprCompare":
            left = annotation_to_str(value.get("left"))
            operators_raw = value.get("operators")
            comparators_raw = value.get("comparators")
            operators = operators_raw if isinstance(operators_raw, list) else []
            comparators = comparators_raw if isinstance(comparators_raw, list) else []
            suffix = "".join(
                f" {operator} {annotation_to_str(comparator)}"
                for operator, comparator in zip(operators, comparators, strict=False)
            )
            return f"{left}{suffix}"
        if "name" in value:
            return str(value["name"])
        if "value" in value:
            return annotation_to_str(value["value"])
        if isinstance(cls, str) and cls.startswith("Expr"):
            return cls.removeprefix("Expr").lower()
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


def is_classmethod_decorator(decorator: object) -> bool:
    """Return whether a serialized Griffe decorator names builtins.classmethod."""
    value = decorator.get("value", decorator) if isinstance(decorator, dict) else decorator
    if isinstance(value, str):
        return value == "classmethod"
    if not isinstance(value, dict):
        return False
    if value.get("cls") == "ExprName":
        return value.get("name") == "classmethod"
    if value.get("cls") != "ExprAttribute":
        return False
    values = value.get("values")
    if not isinstance(values, list) or len(values) != 2:
        return False
    return all(
        isinstance(part, dict) and part.get("cls") == "ExprName" and part.get("name") == name
        for part, name in zip(values, ("builtins", "classmethod"), strict=True)
    )


def signature(obj: dict[str, Any]) -> str:
    kind = obj.get("kind")
    name = str(obj.get("name", ""))
    if kind == "class":
        return f"class {name}"
    if kind != "function":
        return name
    kind_aliases = {
        "positional-only": "positional-only",
        "positional only": "positional-only",
        "positional": "positional",
        "positional or keyword": "positional",
        "var-positional": "var-positional",
        "variadic positional": "var-positional",
        "keyword-only": "keyword-only",
        "keyword only": "keyword-only",
        "var-keyword": "var-keyword",
        "variadic keyword": "var-keyword",
    }
    final_parts: list[str] = []
    positional_only_count = 0
    keyword_separator_added = False
    has_var_positional = False
    decorators = obj.get("decorators") or []
    is_classmethod = any(is_classmethod_decorator(decorator) for decorator in decorators)
    for param in obj.get("parameters") or []:
        if not isinstance(param, dict):
            continue
        pname = param.get("name", "")
        if pname == "self" or (pname == "cls" and is_classmethod):
            continue
        annot = annotation_to_str(param.get("annotation"))
        default = param.get("default")
        raw_kind = str(param.get("kind", "positional"))
        kind_param = kind_aliases.get(raw_kind, raw_kind)
        rendered = str(pname)
        if kind_param == "var-positional":
            rendered = f"*{rendered}"
            has_var_positional = True
        elif kind_param == "var-keyword":
            rendered = f"**{rendered}"
        if annot:
            rendered += f": {annot}"
        if kind_param not in {"var-positional", "var-keyword"} and default not in (None, ""):
            rendered += f" = {annotation_to_str(default)}"
        if kind_param == "keyword-only" and not has_var_positional and not keyword_separator_added:
            final_parts.append("*")
            keyword_separator_added = True
        final_parts.append(rendered)
        if kind_param == "positional-only":
            positional_only_count = len(final_parts)
    if positional_only_count:
        final_parts.insert(positional_only_count, "/")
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


def render_api_docs(generated_at: str, components: list[dict[str, Any]]) -> dict[str, str]:
    components = canonical_components(components)
    files: dict[str, str] = {}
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
    files["index.md"] = clean_output("\n".join(index_lines))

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
                    f"_Module has {len(symbols) - 30} more public symbols; inspect source for the complete list._"
                )
                lines.append("")
        files[f"{comp['id']}.md"] = clean_output("\n".join(lines))
    return files


def render_repo_map(contextunity_root: Path, generated_at: str, components: list[dict[str, Any]]) -> str:
    components = canonical_components(components)
    lines = [
        "# ContextUnity Repo Map",
        "",
        "Generated for agent orientation. Use as an index, not as architectural proof.",
        f"Generated: {generated_at}",
        "Engine: griffe + curated component anchors",
        "Canonical detailed API docs: docs/reference/api/index.md",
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
    return clean_output("\n".join(lines))


def write_api_docs(
    contextunity_root: Path,
    generated_at: str,
    components: list[dict[str, Any]],
) -> None:
    """Publish generated API pages with per-file atomic replacement."""
    output_dir = contextunity_root / "docs" / "reference" / "api"
    for filename, content in render_api_docs(generated_at, components).items():
        target = output_dir / filename
        _publish_file(
            _stage_file(target, contextunity_root, filename, content),
            target,
            contextunity_root,
        )


def write_repo_map(
    contextunity_root: Path,
    planner_root: Path,
    generated_at: str,
    components: list[dict[str, Any]],
) -> None:
    """Publish the generated compact repository map."""
    del planner_root
    target = contextunity_root / "docs" / "repo_map.txt"
    _publish_file(
        _stage_file(
            target, contextunity_root, "repo-map", render_repo_map(contextunity_root, generated_at, components)
        ),
        target,
        contextunity_root,
    )


def default_contextunity_root() -> Path:
    script_root = _absolute(__file__).parents[4]
    if (script_root / "AGENTS.md").exists() and (script_root / "packages").exists():
        return script_root
    cwd = _absolute(Path.cwd())
    if (cwd / "AGENTS.md").exists() and (cwd / "packages").exists():
        return cwd
    if (cwd / "contextunity" / "AGENTS.md").exists():
        return cwd / "contextunity"
    return script_root


def resolve_planner_root(contextunity_root: Path) -> Path:
    """Resolve the Planner checkout paired with a ContextUnity checkout."""
    contextunity_root = _absolute(contextunity_root)
    sibling = contextunity_root.parent / "planner"
    if sibling.exists():
        return sibling

    # Linked worktrees live at <workspace>/worktrees/<checkout>.
    if contextunity_root.parent.name == "worktrees":
        workspace_sibling = contextunity_root.parent.parent / "planner"
        if workspace_sibling.exists():
            return workspace_sibling

    # Preserve the documented fallback for layouts without a Planner checkout.
    return _absolute(Path.cwd()) / "planner"


def default_planner_root(contextunity_root: Path) -> Path:
    return resolve_planner_root(contextunity_root)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contextunity-root")
    parser.add_argument("--planner-root")
    args = parser.parse_args()

    contextunity_root = _absolute(args.contextunity_root) if args.contextunity_root else default_contextunity_root()
    generated_at = generation_timestamp(contextunity_root)

    components = []
    for component in COMPONENTS:
        print(f"Generating {component.id} from {component.package}...", file=sys.stderr)
        data = component_api(component, contextunity_root)
        components.append(data)

    api_files = render_api_docs(generated_at, components)
    repo_map = render_repo_map(contextunity_root, generated_at, components)

    api_directory = contextunity_root / "docs" / "reference" / "api"
    api_directory.mkdir(parents=True, exist_ok=True)
    staged_files: list[tuple[Path, Path]] = []
    try:
        for filename, content in api_files.items():
            target = api_directory / filename
            staged_files.append((_stage_file(target, contextunity_root, filename, content), target))
        repo_map_target = contextunity_root / "docs" / "repo_map.txt"
        staged_files.append((_stage_file(repo_map_target, contextunity_root, "repo-map", repo_map), repo_map_target))

        for stage_path, target_path in staged_files:
            _publish_file(stage_path, target_path, contextunity_root)
    finally:
        for stage_path, _ in staged_files:
            stage_path.unlink(missing_ok=True)

    print(f"Generated API docs for {len(components)} components.")
    print(f"Updated {contextunity_root / 'docs' / 'reference' / 'api'}")
    print(f"Updated {contextunity_root / 'docs' / 'repo_map.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
