"""Keep domain retrieval in Base while preserving Router execution adapters."""

from __future__ import annotations

import ast
import tomllib

import pytest

from ._architecture_scan import SERVICES_DIR, collect_python_files

pytestmark = pytest.mark.contract

ROUTER = SERVICES_DIR / "router"
SOURCE = ROUTER / "src" / "contextunity" / "router"


def test_router_source_rejects_domain_retrieval_and_agui() -> None:
    """Reject retired domain retrieval models and graph-template constants in Router source."""
    violations: list[str] = []
    sources = collect_python_files(SOURCE)
    assert sources, "Router source inventory must be nonempty"
    for path in sources:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in {"Citation", "RetrievedDoc"}:
                violations.append(f"{path.relative_to(SOURCE)}:{node.lineno}: domain model {node.name}")
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value
                in {
                    "retrieval_augmented",
                    "yaml:retrieval_augmented",
                    "rag_retrieval",
                }
            ):
                violations.append(f"{path.relative_to(SOURCE)}:{node.lineno}: domain graph {node.value}")
    assert not violations, "Router kernel ownership violations:\n" + "\n".join(violations)


@pytest.mark.parametrize(
    "retired_path",
    [
        "modules/retrieval",
        "modules/protocols/agui",
        "modules/providers/storage/vertex.py",
        "modules/providers/storage/vertex_search.py",
        "modules/providers/storage/vertex_grounding.py",
        "cortex/compiler/templates/retrieval_augmented.yaml",
    ],
)
def test_retired_router_adapters_remain_removed(retired_path: str) -> None:
    """Reject reintroduction of the retired Router adapter and template paths."""
    assert not (SOURCE / retired_path).exists(), retired_path


@pytest.mark.parametrize(
    ("module", "symbols"),
    [
        ("modules/models/llm/vertex.py", {"VertexLLM"}),
        ("modules/models/llm/openai.py", {"OpenAILLM"}),
        ("modules/models/invocation_gateway.py", {"ModelInvocationGateway"}),
        ("modules/providers/storage/gcs.py", {"GCSProvider", "list_gcs_blobs"}),
        ("modules/tools/gcs_tools.py", {"gcs_upload", "gcs_download", "gcs_list"}),
        ("cortex/compiler/platform_tools/memory.py", {"fetch_memory"}),
    ],
)
def test_generic_router_adapters_remain_available(module: str, symbols: set[str]) -> None:
    """Preserve generic cloud models, storage, invocation, and memory tool entry points."""
    path = SOURCE / module
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    definitions = {
        node.name for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert symbols <= definitions, f"{module}: missing {symbols - definitions}"


def test_vertex_extra_and_generic_memory_execution_remain() -> None:
    """Retain the Vertex install extra and the memory manager execution seam."""
    manifest = tomllib.loads((ROUTER / "pyproject.toml").read_text(encoding="utf-8"))
    assert manifest["project"]["optional-dependencies"]["vertex"]
    memory = SOURCE / "cortex/compiler/platform_tools/memory.py"
    tree = ast.parse(memory.read_text(encoding="utf-8"), filename=str(memory))
    assert any(
        isinstance(node, ast.ImportFrom)
        and node.module == "contextunity.router.core.memory"
        and any(alias.name == "MemoryManager" for alias in node.names)
        for node in ast.walk(tree)
    )
    assert any(
        isinstance(node, ast.Await)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Attribute)
        and node.value.func.attr == "compile_context"
        for node in ast.walk(tree)
    )
