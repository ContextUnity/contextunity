# ruff: noqa: E501
from __future__ import annotations

import posixpath
import re
import tomllib
from pathlib import Path, PurePosixPath

from .index_model import LANGUAGES, Edge, Facts, Node

RPC_RE = re.compile(
    r"\brpc\s+([A-Za-z_]\w*)\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)\s*"
    r"returns\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)"
)
SERVICE_RE = re.compile(r"\bservice\s+([A-Za-z_]\w*)\s*\{")
MESSAGE_RE = re.compile(r"\bmessage\s+([A-Za-z_]\w*)\s*\{")
PACKAGE_RE = re.compile(r"\bpackage\s+([\w.]+)\s*;")
TS_IMPORT_RE = re.compile(r"(?:from\s+|import\s*)['\"]([^'\"]+)['\"]")
TS_FUNCTION_RE = re.compile(
    r"(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|"
    r"(?:export\s+)?(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=.*=>"
)
YAML_KEY_RE = re.compile(r"^([A-Za-z_][\w.-]*):(?:\s|$)")


def local_extraction_semantics() -> tuple[object, ...]:
    """Return non-callable parser material that owns file-local observations."""
    return (
        tuple(sorted(LANGUAGES.items())),
        RPC_RE.pattern,
        SERVICE_RE.pattern,
        MESSAGE_RE.pattern,
        PACKAGE_RE.pattern,
        TS_IMPORT_RE.pattern,
        TS_FUNCTION_RE.pattern,
        YAML_KEY_RE.pattern,
    )


def component_root(relative: str) -> str:
    parts = PurePosixPath(relative).parts
    return "/".join(parts[:2]) if len(parts) >= 2 else relative


def module_name(relative: str) -> str:
    parts = list(PurePosixPath(relative).parts)
    if "src" in parts:
        parts = parts[parts.index("src") + 1 :]
    parts[-1] = Path(parts[-1]).stem
    if parts[-1] in {"__init__", "index"}:
        parts.pop()
    return ".".join(parts)


def is_test_path(relative: str) -> bool:
    path = PurePosixPath(relative)
    return (
        "tests" in path.parts
        or path.name.startswith("test_")
        or path.name.endswith(("_test.py", "_test.pyi"))
    )


def is_generated_path(relative: str) -> bool:
    path = PurePosixPath(relative)
    return (
        path.name.endswith(("_pb2.py", "_pb2.pyi", "_pb2_grpc.py", "_pb2_grpc.pyi"))
        or "generated" in path.parts
    )


def component_names(root: Path, paths: list[Path], facts: Facts) -> dict[str, str]:
    names: dict[str, str] = {}
    for path in paths:
        if path.name != "pyproject.toml":
            continue
        relative = path.relative_to(root).as_posix()
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            name = data.get("project", {}).get("name")
            if isinstance(name, str):
                names[component_root(relative)] = name
        except (OSError, tomllib.TOMLDecodeError) as error:
            facts.error(relative, 1, str(error))
    return names


def extract_proto(path: Path, relative: str, module_id: str, facts: Facts) -> None:
    service: str | None = None
    package = ""
    lines = path.read_text(encoding="utf-8").splitlines()
    for text in lines:
        if match := PACKAGE_RE.search(text):
            package = match.group(1)
            break
    for line_number, text in enumerate(lines, 1):
        if match := SERVICE_RE.search(text):
            service = match.group(1)
            assert service is not None
            service_id = f"proto-service:{relative}:{service}"
            service_qualname = f"{package}.{service}" if package else service
            facts.node(
                Node(
                    service_id,
                    "service",
                    service,
                    service_qualname,
                    relative,
                    line_number,
                    language="proto",
                    details={"package": package},
                )
            )
            facts.edge(Edge(module_id, service_id, "defines", relative, line_number, text.strip()))
        if match := MESSAGE_RE.search(text):
            name = match.group(1)
            message_id = f"proto-message:{relative}:{name}"
            qualname = f"{package}.{name}" if package else name
            facts.node(
                Node(message_id, "message", name, qualname, relative, line_number, language="proto")
            )
            facts.edge(Edge(module_id, message_id, "defines", relative, line_number, text.strip()))
        if match := RPC_RE.search(text):
            name, request, response = match.groups()
            rpc_id = f"rpc:{relative}:{line_number}:{name}"
            service_qualname = f"{package}.{service}" if package and service else service
            qualname = f"{service_qualname}.{name}" if service_qualname else name
            request_type = f"{package}.{request}" if package and "." not in request else request
            response_type = f"{package}.{response}" if package and "." not in response else response
            details = {
                "request_type": request_type,
                "response_type": response_type,
                "package": package,
                "service": service or "",
            }
            facts.node(
                Node(
                    rpc_id,
                    "rpc",
                    name,
                    qualname,
                    relative,
                    line_number,
                    language="proto",
                    details=details,
                )
            )
            facts.edge(Edge(module_id, rpc_id, "defines", relative, line_number, text.strip()))
            if service:
                target = f"proto-service:{relative}:{service}"
                facts.edge(
                    Edge(rpc_id, target, "belongs_to_service", relative, line_number, service)
                )


def link_proto_contracts(facts: Facts) -> None:
    messages = [node for node in facts.nodes.values() if node.kind == "message"]
    qualified_candidates: dict[str, list[str]] = {}
    for node in messages:
        qualified_candidates.setdefault(node.qualname, []).append(node.id)
    by_qualname = {name: ids[0] for name, ids in qualified_candidates.items() if len(ids) == 1}
    by_name: dict[str, list[str]] = {}
    for node in messages:
        by_name.setdefault(node.name, []).append(node.id)
    for rpc in (node for node in facts.nodes.values() if node.kind == "rpc"):
        for edge_kind in ("request_type", "response_type"):
            value = rpc.details.get(edge_kind)
            if not isinstance(value, str):
                continue
            target = by_qualname.get(value)
            if target is None:
                candidates = by_name.get(value.rsplit(".", 1)[-1], [])
                target = candidates[0] if len(candidates) == 1 else None
            if target:
                facts.edge(Edge(rpc.id, target, edge_kind, rpc.path, rpc.line, value))


def extract_typescript(
    path: Path,
    relative: str,
    module_id: str,
    component_id: str,
    path_modules: dict[str, str],
    facts: Facts,
) -> None:
    for line_number, text in enumerate(
        path.read_text(encoding="utf-8", errors="replace").splitlines(), 1
    ):
        for match in TS_IMPORT_RE.finditer(text):
            specifier = match.group(1)
            if not specifier.startswith("."):
                continue
            target = posixpath.normpath(str(PurePosixPath(relative).parent / specifier))
            target_id = path_modules.get(target) or path_modules.get(f"{target}/index")
            if target_id:
                facts.edge(
                    Edge(module_id, target_id, "imports", relative, line_number, specifier, "high")
                )
        if match := TS_FUNCTION_RE.search(text):
            name = match.group(1) or match.group(2)
            node_id = f"ts:{relative}:{line_number}:{name}"
            language = LANGUAGES[path.suffix.lower()]
            qualname = f"{module_name(relative)}.{name}"
            facts.node(
                Node(node_id, "function", name, qualname, relative, line_number, language=language)
            )
            facts.edge(Edge(module_id, node_id, "defines", relative, line_number, name, "high"))
            facts.edge(Edge(component_id, node_id, "owns", relative, line_number, name, "high"))


def extract_yaml(path: Path, relative: str, module_id: str, facts: Facts) -> None:
    stack: list[tuple[int, str]] = []
    for line_number, text in enumerate(
        path.read_text(encoding="utf-8", errors="replace").splitlines(), 1
    ):
        stripped = text.lstrip()
        if not stripped or stripped.startswith(("#", "-")):
            continue
        match = YAML_KEY_RE.match(stripped)
        if not match:
            continue
        indent = len(text) - len(stripped)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, match.group(1)))
        key = ".".join(item[1] for item in stack)
        node_id = f"declaration:{relative}:{line_number}:{key}"
        details = {"authority": "declared"}
        facts.node(
            Node(
                node_id,
                "declaration",
                key,
                key,
                relative,
                line_number,
                language="yaml",
                details=details,
            )
        )
        facts.edge(
            Edge(module_id, node_id, "declares", relative, line_number, stripped, "heuristic")
        )
