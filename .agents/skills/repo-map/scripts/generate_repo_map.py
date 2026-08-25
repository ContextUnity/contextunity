#!/usr/bin/env python3
"""Generate the deterministic, Griffe-backed ContextUnity repository map."""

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

from pydantic import TypeAdapter, ValidationError


@dataclass(frozen=True)
class Component:
    """One curated component included in the repository map."""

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

EXCLUDED_PARTS = frozenset({"__pycache__", ".venv", "node_modules", "migrations", "static", "locale", "egg-info"})
EXCLUDED_SUFFIXES = ("_pb2.py", "_pb2_grpc.py", ".min.js")
_OBJECT_MAP = TypeAdapter(dict[str, object])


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


def clean_output(text: str) -> str:
    """Normalize generated text so repository whitespace checks remain stable."""
    return "\n".join(line.rstrip() for line in text.splitlines()).rstrip() + "\n"


def should_skip_path(path: str) -> bool:
    """Return whether a generated, cache, or vendor path is out of map scope."""
    return bool(set(Path(path).parts) & EXCLUDED_PARTS) or path.endswith(EXCLUDED_SUFFIXES)


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _mapping(value: object) -> dict[str, object] | None:
    try:
        return _OBJECT_MAP.validate_python(value)
    except ValidationError:
        return None


def _walk_public(node: dict[str, object], *, modules: set[str], symbols: set[str]) -> None:
    members = _mapping(node.get("members"))
    if members is None:
        return
    for value in members.values():
        member = _mapping(value)
        if member is None:
            continue
        source_path = _text(member.get("relative_filepath"))
        if source_path and should_skip_path(source_path):
            continue
        kind = _text(member.get("kind"))
        qualified = _text(member.get("path")) or _text(member.get("name"))
        if kind == "module" and qualified:
            modules.add(qualified)
        elif kind in {"class", "function"} and not member.get("is_private") and not member.get("is_special"):
            if qualified:
                symbols.add(qualified)
                modules.add(qualified.rsplit(".", 1)[0] if "." in qualified else qualified)
        _walk_public(member, modules=modules, symbols=symbols)


def run_griffe(component: Component, source_root: Path) -> dict[str, object]:
    """Dump one component through Griffe without importing project code."""
    griffe = shutil.which("griffe")
    if griffe is None:
        raise RuntimeError("griffe executable not found. Install it in the active environment.")
    search = source_root / component.search_path
    if not search.is_dir():
        raise RuntimeError(f"Search path does not exist: {search}")
    with tempfile.TemporaryDirectory(prefix="cu-repo-map-") as temporary:
        output = Path(temporary) / f"{component.id}.json"
        subprocess.run(
            [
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
                str(output),
            ],
            check=True,
            cwd=source_root,
        )
        parsed = _mapping(json.loads(output.read_text(encoding="utf-8")))
        if parsed is None:
            raise RuntimeError(f"Griffe emitted an invalid object for {component.package}")
        return parsed


def component_map(component: Component, source_root: Path) -> dict[str, object]:
    """Return deterministic module and public-symbol counts for one component."""
    modules: set[str] = set()
    symbols: set[str] = set()
    for value in run_griffe(component, source_root).values():
        node = _mapping(value)
        if node is not None:
            _walk_public(node, modules=modules, symbols=symbols)
    module_counts = {name: sum(symbol.startswith(f"{name}.") for symbol in symbols) for name in sorted(modules)}
    return {
        "id": component.id,
        "title": component.title,
        "path": component.path,
        "package": component.package,
        "role": component.role,
        "module_count": len(modules),
        "symbol_count": len(symbols),
        "modules": module_counts,
    }


def _relative(path: Path, root: Path) -> str | None:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def anchor_files(source_root: Path, component: Component, limit: int = 10) -> list[str]:
    """Return a curated, deterministic list of source navigation anchors."""
    root = source_root / component.path
    anchors: list[str] = []
    for name in ("README.md", "AGENTS.md", "pyproject.toml"):
        path = root / name
        relative = _relative(path, source_root) if path.is_file() and not path.is_symlink() else None
        if relative is not None:
            anchors.append(relative)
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
            relative = _relative(path, source_root)
            if relative is not None and not path.is_symlink() and not should_skip_path(relative):
                anchors.append(relative)
            if len(anchors) >= limit:
                return anchors
    return anchors


def tests_for_component(source_root: Path, component: Component, limit: int = 6) -> list[str]:
    """Return deterministic test anchors without following source symlinks."""
    root = source_root / component.path
    tests: list[str] = []
    for path in sorted(root.rglob("*.py")):
        relative = _relative(path, source_root)
        if relative is None or path.is_symlink() or should_skip_path(relative):
            continue
        if "test" in path.name.lower() or "/tests/" in f"/{relative}":
            tests.append(relative)
    return tests[:limit]


def _component_key(component: dict[str, object]) -> tuple[str, str, str, str]:
    return (
        _text(component.get("id")),
        _text(component.get("package")),
        _text(component.get("path")),
        _text(component.get("title")),
    )


def render_repo_map(source_root: Path, generated_at: str, components: list[dict[str, object]]) -> str:
    """Render one canonical repo-map payload without publishing it."""
    component_by_id = {component.id: component for component in COMPONENTS}
    lines = [
        "# ContextUnity Repo Map",
        "",
        "Generated for agent orientation. Use as an index, not as architectural proof.",
        f"Generated: {generated_at}",
        "Engine: griffe + curated component anchors",
        "",
        "## Scope",
        "",
        "Included: packages/core, packages/cli, services/brain, services/router, services/shield, services/forge, services/worker.",
        "Excluded: extensions, migrations, egg-info, generated protobuf stubs, static/vendor assets, minified bundles.",
        "",
        "## Components",
        "",
    ]
    for entry in sorted(components, key=_component_key):
        component = component_by_id.get(_text(entry.get("id")))
        lines.extend(
            [
                f"### {_text(entry.get('title'))}",
                "",
                f"- Path: `{_text(entry.get('path'))}`",
                f"- Package: `{_text(entry.get('package'))}`",
                f"- Role: {_text(entry.get('role'))}",
                f"- Modules indexed: {entry.get('module_count', 0)}",
                f"- Public symbols indexed: {entry.get('symbol_count', 0)}",
                "",
            ]
        )
        if component is not None:
            lines.append("Key anchors:")
            lines.extend(f"- `{anchor}`" for anchor in anchor_files(source_root, component))
            tests = tests_for_component(source_root, component)
            if tests:
                lines.extend(["", "Test anchors:", *(f"- `{test}`" for test in tests)])
        modules = _mapping(entry.get("modules"))
        if modules:
            dense = sorted(
                ((name, count) for name, count in modules.items() if isinstance(count, int)),
                key=lambda item: (-item[1], item[0]),
            )[:6]
            if dense:
                lines.extend(["", "Symbol-dense modules:", *(f"- `{name}` ({count} symbols)" for name, count in dense)])
        lines.append("")
    lines.extend(
        [
            "## Agent Use",
            "",
            "1. Start here to choose likely files.",
            "2. Verify any claim by reading the target source file.",
            "3. Use source, protobuf contracts, or Code Map selectors for exact API details.",
            "4. Use `rg` or ast-grep for exact evidence before editing.",
        ]
    )
    return clean_output("\n".join(lines))


def _fsync(path: Path, *, directory: bool = False) -> None:
    flags = os.O_RDONLY | (os.O_DIRECTORY if directory else 0)
    descriptor = os.open(path, flags)
    try:
        os.fsync(descriptor)
    except OSError as error:
        if error.errno not in {errno.EINVAL, errno.ENOTSUP}:
            raise
    finally:
        os.close(descriptor)


def _assert_target(target: Path, root: Path) -> None:
    if root.is_symlink():
        raise RuntimeError("symlink output root")
    root = root.resolve()
    try:
        relative = target.relative_to(root)
    except ValueError as error:
        raise RuntimeError("output escapes declared root") from error
    current = root
    for part in relative.parts[:-1]:
        current /= part
        if current.is_symlink():
            raise RuntimeError("symlink component in output path")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.parent.resolve().relative_to(root)
    except ValueError as error:
        raise RuntimeError("output escapes declared root") from error


def _stage_file(target: Path, root: Path, label: str, content: str) -> Path:
    """Write and durably flush one replacement file beside its final target."""
    _assert_target(target, root)
    if target.is_symlink():
        raise RuntimeError("symlink output target")
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
    descriptor, raw_stage = tempfile.mkstemp(prefix=f".{label}.", suffix=".tmp", dir=target.parent)
    stage = Path(raw_stage)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(stage, mode)
        _fsync(stage)
        _fsync(target.parent, directory=True)
        return stage
    except BaseException:
        stage.unlink(missing_ok=True)
        raise


def _publish_file(stage: Path, target: Path, root: Path) -> None:
    """Atomically replace one contained, non-symlink output and fsync its parent."""
    try:
        _assert_target(stage, root)
        _assert_target(target, root)
        if stage.is_symlink() or target.is_symlink():
            raise RuntimeError("symlink output target")
        os.replace(stage, target)
        _fsync(target.parent, directory=True)
    finally:
        stage.unlink(missing_ok=True)


def write_repo_map(source_root: Path, generated_at: str, components: list[dict[str, object]]) -> Path:
    """Render and atomically publish only ``docs/repo_map.txt``."""
    root = source_root.resolve()
    target = root / "docs" / "repo_map.txt"
    stage = _stage_file(target, root, "repo-map", render_repo_map(root, generated_at, components))
    _publish_file(stage, target, root)
    return target


def default_contextunity_root() -> Path:
    """Resolve the checkout from the script location or current directory."""
    script_root = Path(__file__).resolve().parents[4]
    for candidate in (script_root, Path.cwd().resolve(), Path.cwd().resolve() / "contextunity"):
        if (candidate / "AGENTS.md").is_file() and (candidate / "packages").is_dir():
            return candidate
    return script_root


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--contextunity-root")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path(args.contextunity_root).resolve() if args.contextunity_root else default_contextunity_root()
    generated_at = generation_timestamp(root)
    components: list[dict[str, object]] = []
    for component in COMPONENTS:
        print(f"Indexing {component.id} from {component.package}...", file=sys.stderr)
        components.append(component_map(component, root))
    rendered = render_repo_map(root, generated_at, components)
    if args.check:
        target = root / "docs" / "repo_map.txt"
        if target.is_symlink() or target.parent.is_symlink():
            raise RuntimeError("symlink output target")
        if target.is_file() and target.read_bytes() == rendered.encode("utf-8"):
            print(f"Current {root / 'docs' / 'repo_map.txt'}")
            return 0
        print(f"Stale {root / 'docs' / 'repo_map.txt'}", file=sys.stderr)
        return 1
    output = write_repo_map(root, generated_at, components)
    print(f"Updated {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
