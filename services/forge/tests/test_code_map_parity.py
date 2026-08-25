"""Parity fixtures for Code Map's former local Architecture Index semantics."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import sqlite3
import textwrap
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from contextunity.forge.workspace.code_map import (
    index_builder,
    index_queries,
    index_query_selectors,
)
from contextunity.forge.workspace.code_map.index_model import discover_source_files
from contextunity.forge.workspace.code_map.index_models import FileExtraction
from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION
from contextunity.forge.workspace.code_map.index_sources import (
    is_generated_path,
    is_test_path,
)
from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")


def _query(database: Path, term: str, *, with_rationale: bool = False) -> dict[str, object]:
    with sqlite3.connect(database) as connection:
        return index_queries.query(connection, term, with_rationale)


def _count_extractions(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[str], Callable[[], None]]:
    from contextunity.forge.workspace.code_map import index_extract

    extracted: list[str] = []
    original = index_extract.extract_file

    def counted(path: Path, root: Path, source_digest: str, source_lines: int) -> FileExtraction:
        extracted.append(path.relative_to(root).as_posix())
        return original(path, root, source_digest, source_lines)

    monkeypatch.setattr(index_extract, "extract_file", counted)
    return extracted, extracted.clear


def _projection(database: Path) -> dict[str, list[tuple[object, ...]]]:
    statements = {
        "files": "SELECT * FROM files ORDER BY path",
        "nodes": "SELECT * FROM nodes ORDER BY node_id",
        "edges": "SELECT * FROM edges ORDER BY id",
        "errors": "SELECT * FROM errors ORDER BY path, line, message",
        "resolution_coverage": (
            "SELECT * FROM resolution_coverage ORDER BY path, line, expression"
        ),
    }
    with sqlite3.connect(database) as connection:
        return {name: list(connection.execute(sql)) for name, sql in statements.items()}


def test_bounded_edge_candidates_rank_semantics_before_sql_limit() -> None:
    with sqlite3.connect(":memory:") as connection:
        connection.row_factory = sqlite3.Row
        connection.execute(
            "CREATE TABLE edge_relations (id INTEGER PRIMARY KEY, src TEXT, dst TEXT, kind TEXT, "
            "path TEXT, line INTEGER, evidence TEXT, confidence TEXT)"
        )
        for index in range(9):
            connection.execute(
                "INSERT INTO edge_relations VALUES (?,?,?,?,?,?,?,?)",
                (index + 1, f"import-{index}", "target", "imports", f"a/{index}.py", 1, "", "1"),
            )
        connection.execute(
            "INSERT INTO edge_relations VALUES (?,?,?,?,?,?,?,?)",
            (100, "direct-call", "target", "calls", "z/direct.py", 1, "", "1"),
        )

        rows = index_queries._edges_for_ids(  # noqa: SLF001 - regression test for bounded admission
            connection,
            {"target"},
            direction="in",
            row_limit=9,
        )

    assert len(rows) == 9
    assert any(row["kind"] == "calls" for row in rows)


@pytest.fixture
def sample_repo(tmp_path: Path) -> tuple[Path, Path]:
    files = {
        "packages/core/protos/demo.proto": """
            service DemoService {
              rpc Ping (PingRequest) returns (PingReply);
              rpc Missing (PingRequest) returns (PingReply);
            }
        """,
        "services/demo/handler.py": """
            class DemoHandlersMixin:
                def Ping(self, request, context):
                    permission = "brain:read"
                    return permission
        """,
        "packages/sdk/client.py": """
            def do_ping(stub, request):
                return stub.Ping(request)
        """,
        "services/demo/config.py": """
            import os

            def load_config():
                return os.getenv("FEATURE_GATE", "off")
        """,
        "services/demo/tests/test_handler.py": """
            def test_ping(stub, request):
                assert stub.Ping(request)
        """,
    }
    for relative, content in files.items():
        _write(tmp_path, relative, content)
    return tmp_path, tmp_path / ".cache" / "code-map.sqlite"


@pytest.fixture
def full_repo(tmp_path: Path) -> tuple[Path, Path]:
    files = {
        "packages/core/protos/demo.proto": """
            package demo;
            service DemoService {
              rpc Ping (demo.PingRequest) returns (demo.PingReply);
            }
        """,
        "packages/core/protos/common.proto": """
            package demo;
            message PingRequest {}
            message PingReply {}
        """,
        "packages/sdk/pyproject.toml": """
            [project]
            name = "contextunity-sdk"
            version = "1.0.0"
        """,
        "packages/sdk/src/contextunity/sdk/helpers.py": """
            def normalize(value):
                return value
        """,
        "packages/sdk/src/contextunity/sdk/client.py": """
            from contextunity.sdk.helpers import normalize

            def do_ping(stub, request):
                return stub.Ping(normalize(request))
        """,
        "services/demo/src/contextunity/demo/handler.py": """
            import os

            class DemoHandlersMixin:
                def Ping(self, request, context):
                    enabled = os.environ["STRICT_GATE"]
                    permission = "brain:read"
                    return enabled, permission
        """,
        "services/demo/tests/test_handler.py": """
            from contextunity.sdk.client import do_ping

            def test_ping(stub, request):
                assert do_ping(stub, request)
        """,
        "extensions/rag/ui/api.ts": """
            export function fetchPing() { return 1 }
        """,
        "extensions/rag/ui/page.ts": """
            import { fetchPing } from './api'
            export const loadPage = () => fetchPing()
        """,
        "extensions/rag/contextunity.project.yaml": """
            memory:
              limit: 10
        """,
    }
    for relative, content in files.items():
        _write(tmp_path, relative, content)
    return tmp_path, tmp_path / ".cache" / "code-map.sqlite"


def test_build_status_and_vertical_slice_match_legacy_contract(
    sample_repo: tuple[Path, Path],
) -> None:
    root, database = sample_repo

    first = index_builder.build(root, database)
    second = index_builder.build(root, database)
    result = _query(database, "Ping", with_rationale=True)
    with sqlite3.connect(database) as connection:
        status = index_queries.status(connection)

    assert first["status"] == "rebuilt"
    assert first["files"] == 5
    assert first["rpcs"] == 2
    assert second["status"] == "unchanged"
    assert first["corpus_hash"] == second["corpus_hash"]
    assert len(str(status["index_version"])) == 12
    assert {edge["kind"] for edge in result["edges"]} >= {"calls_rpc", "handles", "tests"}
    assert all(node["path"] and node["line"] for node in result["nodes"])
    rationale = result["rationale_query"]
    assert rationale["verify_authority"] is True
    assert "Ping" in rationale["query"]


def test_path_unwired_and_config_queries_match_legacy_contract(
    sample_repo: tuple[Path, Path],
) -> None:
    root, database = sample_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        path = index_queries.find_path(connection, "function:do_ping", "handler:Ping")
        unwired = index_queries.unwired(connection)
        config = index_queries.query(connection, "FEATURE_GATE")

    assert [edge["kind"] for edge in path["edges"]] == ["calls_rpc", "handles"]
    assert [item["name"] for item in unwired["rpcs"]] == ["Missing"]
    assert {edge["kind"] for edge in config["edges"]} == {"reads_config"}


def test_builder_rejects_missing_source_roots(tmp_path: Path) -> None:
    with pytest.raises(
        LocalEvidenceInvalidArgumentError, match="packages, services, or extensions"
    ):
        index_builder.build(tmp_path, tmp_path / ".cache" / "code-map.sqlite")


def test_source_discovery_prunes_noise_without_using_recursive_glob(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(tmp_path, "packages/core/live.py", "def live(): return True")
    _write(tmp_path, "packages/core/node_modules/dependency.py", "def ignored(): return True")
    _write(tmp_path, "services/demo/vendor/library.py", "def ignored(): return True")
    _write(tmp_path, "services/demo/pnpm-lock.yaml", "lockfileVersion: 9")

    def reject_recursive_glob(*_args: object, **_kwargs: object) -> list[Path]:
        raise AssertionError("source discovery must prune before recursive enumeration")

    monkeypatch.setattr(Path, "rglob", reject_recursive_glob)
    inventory = discover_source_files(tmp_path)

    assert [path.relative_to(tmp_path).as_posix() for path in inventory.paths] == [
        "packages/core/live.py"
    ]
    assert inventory.excluded_files == 1
    assert inventory.pruned_directories == 2


def test_source_discovery_and_hash_enforce_capacity_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace.code_map import index_model

    _write(tmp_path, "packages/core/one.py", "VALUE = '1234'\n")
    _write(tmp_path, "packages/core/two.py", "VALUE = '5678'\n")
    monkeypatch.setattr(index_model, "MAX_SOURCE_FILES", 1)
    with pytest.raises(LocalEvidenceUnavailableError, match="inventory exceeds"):
        discover_source_files(tmp_path)

    monkeypatch.setattr(index_model, "MAX_SOURCE_FILES", 10)
    inventory = discover_source_files(tmp_path)
    monkeypatch.setattr(index_model, "MAX_SOURCE_BYTES", 4)
    with pytest.raises(LocalEvidenceUnavailableError, match="corpus exceeds"):
        index_model.corpus_hash(tmp_path, inventory.paths)


def test_source_discovery_fails_closed_on_walk_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_model
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    _write(tmp_path, "packages/core/live.py", "def live(): return True")

    def failing_walk(
        _root: Path,
        *,
        topdown: bool,
        onerror: object,
    ) -> list[tuple[str, list[str], list[str]]]:
        assert topdown is True
        assert callable(onerror)
        onerror(PermissionError("private subtree"))
        return []

    monkeypatch.setattr(index_model.os, "walk", failing_walk)

    with pytest.raises(LocalEvidenceUnavailableError, match="source tree"):
        discover_source_files(tmp_path)


def test_ignored_artifact_changes_do_not_invalidate_the_corpus(tmp_path: Path) -> None:
    _write(tmp_path, "packages/core/live.py", "def live(): return True")
    _write(tmp_path, "packages/core/node_modules/dependency.py", "VALUE = 1")
    database = tmp_path / ".cache" / "code-map.sqlite"

    first = index_builder.build(tmp_path, database)
    _write(tmp_path, "packages/core/node_modules/dependency.py", "VALUE = 2")
    second = index_builder.build(tmp_path, database)

    assert first["status"] == "rebuilt"
    assert second["status"] == "unchanged"
    assert first["corpus_hash"] == second["corpus_hash"]


def test_query_applies_one_coherent_node_and_edge_budget(tmp_path: Path) -> None:
    for number in range(40):
        _write(
            tmp_path,
            f"services/demo/module_{number}.py",
            f"def function_{number}():\n    return {number}\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.query(connection, "services/demo", limit=10)

    node_ids = {str(node["id"]) for node in result["nodes"]}
    assert len(result["nodes"]) <= 10
    assert len(result["edges"]) <= 10
    assert result["truncated"] is True
    assert all(
        str(edge["src"]) in node_ids and str(edge["dst"]) in node_ids for edge in result["edges"]
    )


def test_neighbors_applies_coherent_sql_and_graph_budgets(tmp_path: Path) -> None:
    for number in range(40):
        _write(
            tmp_path,
            f"services/demo/module_{number}.py",
            f"def function_{number}():\n    return {number}\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.neighbors(
            connection,
            "component:services/demo",
            depth=2,
            limit=10,
        )

    node_ids = {str(node["id"]) for node in result["nodes"]}
    assert len(result["nodes"]) <= 10
    assert len(result["edges"]) <= 10
    assert result["truncated"] is True
    assert all(
        str(edge["src"]) in node_ids and str(edge["dst"]) in node_ids for edge in result["edges"]
    )


def test_doctor_reports_inventory_and_rpc_quality_from_indexed_edges(
    sample_repo: tuple[Path, Path],
) -> None:
    root, database = sample_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        indexes = {str(row[1]) for row in connection.execute("PRAGMA index_list(edges)")}
        doctor = index_queries.doctor(connection)
        file_neighbors = index_queries.neighbors(
            connection,
            "file:packages/sdk/client.py",
            limit=10,
        )

    assert "edges_kind" in indexes
    assert doctor["quality"]["files"] == {
        "indexed": 5,
        "excluded_files": 0,
        "pruned_directories": 0,
    }
    assert doctor["quality"]["nodes"]["isolated"] == 0
    assert {node["kind"] for node in file_neighbors["nodes"]} >= {"module"}
    assert "file" not in {node["kind"] for node in file_neighbors["nodes"]}
    assert doctor["quality"]["rpcs"] == {
        "total": 2,
        "with_caller": 1,
        "with_handler": 1,
        "with_test": 1,
        "complete": 1,
    }
    classifications = {item["name"]: item for item in doctor["rpc_classifications"]}
    assert {item["classification"] for item in classifications.values()} == {
        "complete",
        "missing_handler",
    }
    missing = next(
        item for item in classifications.values() if item["classification"] == "missing_handler"
    )
    assert missing["missing"] == ["handler", "production_caller", "direct_or_indirect_test"]
    assert doctor["rpc_classification_counts"] == {"complete": 1, "missing_handler": 1}


def test_doctor_limit_truncation_retains_diagnostic_counts(
    sample_repo: tuple[Path, Path],
) -> None:
    root, database = sample_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        default = index_queries.doctor(connection, limit=80)
        limited = index_queries.doctor(connection, limit=1)

    assert len(default["rpc_classifications"]) == 2
    assert default["truncated"] is False
    assert len(limited["rpc_classifications"]) == 1
    assert limited["truncated"] is True
    assert limited["diagnostic_counts"]["rpc_classifications"] == 2
    assert limited["omitted_diagnostics"] == {"rpc_classifications": 1}
    missing = limited["rpc_classifications"][0]
    assert missing["missing"] == ["handler"]
    assert missing["missing_count"] == 3
    assert missing["missing_truncated"] is True


def test_traversals_fail_closed_on_ambiguous_selectors(
    sample_repo: tuple[Path, Path],
) -> None:
    root, database = sample_repo
    _write(
        root,
        "packages/core/protos/other.proto",
        """
            service OtherService {
              rpc Ping (PingRequest) returns (PingReply);
            }
        """,
    )
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        ambiguous = index_queries.neighbors(connection, "rpc:Ping", limit=10)
        qualified = index_queries.neighbors(connection, "rpc:DemoService.Ping", limit=10)
        path = index_queries.find_path(
            connection,
            "rpc:Ping",
            "handler:Ping",
        )

    assert ambiguous["resolution"]["status"] == "ambiguous"
    assert ambiguous["resolution"]["candidate_count"] == 2
    assert ambiguous["nodes"] == []
    assert ambiguous["edges"] == []
    assert qualified["resolution"]["status"] == "resolved"
    assert qualified["nodes"]
    assert path["found"] is False
    assert path["start_resolution"]["status"] == "ambiguous"


def test_package_qualified_rpc_selectors_preserve_ambiguous_call_evidence(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/alpha/protos/service.proto",
        """
            package alpha;
            service Store { rpc Get (GetRequest) returns (GetReply); }
        """,
    )
    _write(
        tmp_path,
        "packages/beta/protos/service.proto",
        """
            package beta;
            service Store { rpc Get (GetRequest) returns (GetReply); }
        """,
    )
    _write(
        tmp_path,
        "services/demo/src/demo/runtime.py",
        """
            class StoreHandler:
                def Get(self, request, context):
                    return request

            def call(stub, request):
                return stub.Get(request)
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        qualified = index_queries.neighbors(connection, "rpc:alpha.Store.Get", limit=10)
        abbreviated = index_queries.neighbors(connection, "rpc:Store.Get", limit=10)
        guessed_edges = connection.execute(
            "SELECT kind FROM edges WHERE kind IN ('calls_rpc', 'handles')"
        ).fetchall()

    assert qualified["resolution"]["status"] == "resolved"
    assert qualified["resolution"]["candidates"][0]["qualname"] == "alpha.Store.Get"
    assert abbreviated["resolution"]["status"] == "ambiguous"
    assert guessed_edges == []


def test_force_rebuilds_persist_identical_edge_order(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
) -> None:
    root, _database = full_repo
    first_database = tmp_path / "first.sqlite"
    second_database = tmp_path / "second.sqlite"
    index_builder.build(root, first_database, force=True)
    index_builder.build(root, second_database, force=True)

    def persisted_edges(database: Path) -> list[tuple[object, ...]]:
        with sqlite3.connect(database) as connection:
            return list(
                connection.execute(
                    "SELECT id, src, dst, kind, path, line, evidence, confidence "
                    "FROM edge_relations ORDER BY id"
                )
            )

    assert persisted_edges(first_database) == persisted_edges(second_database)


def test_incremental_cache_clean_then_canonical_warm_builds(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, canonical = full_repo
    extracted, reset = _count_extractions(monkeypatch)

    index_builder.build(root, canonical, force=True)
    assert extracted == [
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    ]

    reset()
    index_builder.build(
        root,
        tmp_path / "warm.sqlite",
        force=True,
        reuse_database=canonical,
    )
    assert extracted == []


def test_python_cache_payload_contains_only_closed_linker_observations(
    tmp_path: Path,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache, index_extract

    source = tmp_path / "services/demo/runtime.py"
    _write(
        tmp_path,
        "services/demo/runtime.py",
        """
            from demo.helpers import normalize

            class DemoClient(BaseClient):
                @tool("ping")
                def ping(self, request: Request):
                    permission = "brain:read"
                    return self.stub.Ping(normalize(request))
        """,
    )
    content = source.read_bytes()
    extraction = index_extract.extract_file(
        source,
        tmp_path,
        hashlib.sha256(content).hexdigest(),
        len(content.splitlines()),
    )

    encoded, *_metadata = index_cache.encode(extraction)
    payload = json.loads(encoded)
    linker_input = payload["python_ir"]

    assert set(linker_input) == {"imports", "classes", "functions", "module_references"}
    encoded = json.dumps(linker_input, sort_keys=True)
    assert not ({"type", "fields", "attributes"} & _nested_keys(linker_input))
    assert all(
        f'"{node_type.__name__}"' not in encoded
        for node_type in vars(__import__("ast")).values()
        if isinstance(node_type, type) and node_type.__name__[:1].isupper()
    )


def _nested_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return {
            *(str(key) for key in value),
            *(key for item in value.values() for key in _nested_keys(item)),
        }
    if isinstance(value, list):
        return {key for item in value for key in _nested_keys(item)}
    return set()


def test_extraction_version_is_owned_by_local_semantics_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_extract

    owners = index_extract.extraction_version_owners()
    owner_names = {f"{owner.__module__}.{owner.__qualname__}" for owner in owners}
    assert owner_names == {
        "contextunity.forge.workspace.code_map.index_extract._expression",
        "contextunity.forge.workspace.code_map.index_extract._function_observation",
        "contextunity.forge.workspace.code_map.index_extract._python_linker_input",
        "contextunity.forge.workspace.code_map.index_extract.FunctionBody",
        "contextunity.forge.workspace.code_map.index_extract.extract_file",
        "contextunity.forge.workspace.code_map.index_extract.PythonCollector",
        "contextunity.forge.workspace.code_map.index_extract.searchable_python_content",
        "contextunity.forge.workspace.code_map.index_models.PythonAliasInput",
        "contextunity.forge.workspace.code_map.index_models.PythonClassInput",
        "contextunity.forge.workspace.code_map.index_models.PythonExpressionInput",
        "contextunity.forge.workspace.code_map.index_models.PythonFunctionInput",
        "contextunity.forge.workspace.code_map.index_models.PythonImportInput",
        "contextunity.forge.workspace.code_map.index_models.PythonLinkerInput",
        "contextunity.forge.workspace.code_map.index_models.PythonParameterInput",
        "contextunity.forge.workspace.code_map.index_models.PythonStringInput",
        "contextunity.forge.workspace.code_map.index_models.PythonWithBindingInput",
        "contextunity.forge.workspace.code_map.index_sources.component_root",
        "contextunity.forge.workspace.code_map.index_sources.extract_proto",
        "contextunity.forge.workspace.code_map.index_sources.extract_typescript",
        "contextunity.forge.workspace.code_map.index_sources.extract_yaml",
        "contextunity.forge.workspace.code_map.index_sources.is_generated_path",
        "contextunity.forge.workspace.code_map.index_sources.is_test_path",
        "contextunity.forge.workspace.code_map.index_sources.local_extraction_semantics",
        "contextunity.forge.workspace.code_map.index_sources.module_name",
    }
    assert (
        "contextunity.forge.workspace.code_map.index_extract.python_tree_from_ir" not in owner_names
    )

    baseline = index_extract.extraction_version()
    monkeypatch.setattr(index_extract, "local_extraction_semantics", lambda: ("mutated",))
    assert index_extract.extraction_version() != baseline
    monkeypatch.undo()
    original = inspect.getsource
    for changed_owner in owners:
        monkeypatch.setattr(
            inspect,
            "getsource",
            lambda owner, changed_owner=changed_owner: (
                original(owner) + "\n# local semantic mutation"
                if owner is changed_owner
                else original(owner)
            ),
        )
        assert index_extract.extraction_version() != baseline
        monkeypatch.setattr(inspect, "getsource", original)


def test_extraction_version_excludes_global_linker_and_splits_warm_behavior(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import (
        index_extract,
        index_python_links,
        index_queries,
        index_schema,
    )

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    baseline = index_extract.extraction_version()
    original = inspect.getsource
    included = index_extract.extraction_version_owners()[0]
    monkeypatch.setattr(
        inspect,
        "getsource",
        lambda owner: (
            original(owner) + "\n# local mutation" if owner is included else original(owner)
        ),
    )
    extracted, reset = _count_extractions(monkeypatch)
    index_builder.build(root, tmp_path / "local-owner.sqlite", force=True, reuse_database=canonical)
    assert index_extract.extraction_version() != baseline
    assert extracted == sorted(
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    )

    reset()
    excluded = (
        index_extract.python_tree_from_ir,
        index_python_links.link_python,
        index_queries.query,
    )
    for owner in excluded:
        monkeypatch.setattr(
            inspect,
            "getsource",
            lambda candidate, owner=owner: (
                original(candidate) + "\n# excluded mutation"
                if candidate is owner
                else original(candidate)
            ),
        )
        assert index_extract.extraction_version() == baseline
        index_builder.build(
            root,
            tmp_path / f"excluded-{owner.__name__}.sqlite",
            force=True,
            reuse_database=canonical,
        )
        assert extracted == []
    monkeypatch.setattr(index_schema, "SCHEMA", index_schema.SCHEMA + "\n-- excluded mutation")
    assert index_extract.extraction_version() == baseline


def test_incremental_cache_is_disabled_without_explicit_reuse_source(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(root, tmp_path / "clean.sqlite", force=True)

    assert extracted == [
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    ]


def test_incremental_cache_ignores_whole_index_schema_metadata_change(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    with sqlite3.connect(canonical) as connection:
        connection.execute("UPDATE metadata SET value='next' WHERE key='schema_version'")
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / "schema.sqlite",
        force=True,
        reuse_database=canonical,
    )

    assert extracted == []


def test_incremental_cache_one_file_edit_causes_one_miss(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    changed = "packages/sdk/src/contextunity/sdk/helpers.py"
    _write(root, changed, "def normalize(value):\n    return str(value)\n")
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / "edited.sqlite",
        force=True,
        reuse_database=canonical,
    )

    assert extracted == [changed]


@pytest.mark.parametrize("operation", ["delete", "rename"])
def test_incremental_cache_delete_and_rename_do_not_reuse_removed_identity(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    original = root / "packages/sdk/src/contextunity/sdk/helpers.py"
    original.unlink()
    expected: list[str] = []
    if operation == "rename":
        renamed = "packages/sdk/src/contextunity/sdk/renamed_helpers.py"
        _write(root, renamed, "def normalize(value):\n    return value\n")
        expected = [renamed]
    extracted, _reset = _count_extractions(monkeypatch)
    rebuilt = tmp_path / f"{operation}.sqlite"

    index_builder.build(root, rebuilt, force=True, reuse_database=canonical)

    assert extracted == expected
    with sqlite3.connect(rebuilt) as connection:
        paths = {row[0] for row in connection.execute("SELECT path FROM file_extractions")}
    assert "packages/sdk/src/contextunity/sdk/helpers.py" not in paths


@pytest.mark.parametrize("field", ["extraction_version", "language"])
def test_incremental_cache_version_or_language_mismatch_is_a_miss(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    if field == "extraction_version":
        with sqlite3.connect(canonical) as connection:
            connection.execute(
                "UPDATE file_extractions SET extraction_version='obsolete' WHERE path=?",
                (target,),
            )
    else:
        with sqlite3.connect(canonical) as connection:
            connection.execute(
                "UPDATE file_extractions SET language='javascript' WHERE path=?",
                (target,),
            )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / f"{field}.sqlite",
        force=True,
        reuse_database=canonical,
    )

    assert extracted == [target]


@pytest.mark.parametrize("defect", ["malformed", "hash", "oversized"])
def test_incremental_cache_invalid_row_is_an_independent_miss(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    defect: str,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with sqlite3.connect(canonical) as connection:
        if defect == "malformed":
            connection.execute("UPDATE file_extractions SET payload='{' WHERE path=?", (target,))
            connection.execute(
                "UPDATE file_extractions SET payload_bytes=1, payload_digest=? WHERE path=?",
                (hashlib.sha256(b"{").hexdigest(), target),
            )
        elif defect == "hash":
            connection.execute(
                "UPDATE file_extractions SET payload_digest=? WHERE path=?",
                ("0" * 64, target),
            )
        else:
            payload = "x" * (index_cache.MAX_PAYLOAD_BYTES + 1)
            connection.execute(
                "UPDATE file_extractions SET payload=?, payload_bytes=?, payload_digest=? "
                "WHERE path=?",
                (
                    payload,
                    len(payload),
                    hashlib.sha256(payload.encode()).hexdigest(),
                    target,
                ),
            )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / f"{defect}.sqlite",
        force=True,
        reuse_database=canonical,
    )

    assert extracted == [target]


def _mutate_linker_ir(payload: dict[str, object], mutation: str) -> None:
    ir = payload["python_ir"]
    assert isinstance(ir, dict)
    imports = ir["imports"]
    classes = ir["classes"]
    functions = ir["functions"]
    references = ir["module_references"]
    assert isinstance(imports, list)
    assert isinstance(classes, list)
    assert isinstance(functions, list)
    assert isinstance(references, list)
    targets: dict[str, tuple[dict[str, object], str, object]] = {
        "root-unknown": (ir, "unknown", True),
        "import-missing": (imports[0], "line", None),
        "import-unknown": (imports[0], "unknown", True),
        "import-bool-line": (imports[0], "line", True),
        "import-bad-level": (imports[0], "level", -1),
        "import-over-level": (imports[0], "level", 10_001),
        "alias-missing": (imports[0]["names"][0], "name", None),
        "alias-unknown": (imports[0]["names"][0], "unknown", True),
        "alias-wrong-type": (imports[0]["names"][0], "asname", 1),
        "class-missing": (classes[0], "name", None),
        "class-unknown": (classes[0], "unknown", True),
        "class-bad-line": (classes[0], "line", 0),
        "class-bad-expression": (classes[0], "bases", ["x +"]),
        "function-missing": (functions[0], "name", None),
        "function-unknown": (functions[0], "unknown", True),
        "function-bad-span": (functions[0], "end_line", 0),
        "function-wrong-async": (functions[0], "async", 1),
        "function-unknown-class": (functions[0], "class_name", "Missing"),
        "function-bad-return": (functions[0], "returns", "x +"),
        "parameter-missing": (functions[0]["parameters"][0], "name", None),
        "parameter-unknown": (functions[0]["parameters"][0], "unknown", True),
        "parameter-bad-annotation": (functions[0]["parameters"][0], "annotation", "x +"),
        "call-missing": (functions[0]["calls"][0], "line", None),
        "call-unknown": (functions[0]["calls"][0], "unknown", True),
        "call-bad-expression": (functions[0]["calls"][0], "expression", "x +"),
        "call-wrong-category": (functions[0]["calls"][0], "expression", "value"),
        "subscript-missing": (functions[0]["subscripts"][0], "line", None),
        "subscript-unknown": (functions[0]["subscripts"][0], "unknown", True),
        "subscript-bad-expression": (functions[0]["subscripts"][0], "expression", "x +"),
        "subscript-wrong-category": (
            functions[0]["subscripts"][0],
            "expression",
            "value",
        ),
        "string-missing": (functions[0]["strings"][0], "value", None),
        "string-unknown": (functions[0]["strings"][0], "unknown", True),
        "string-over-bound": (functions[0]["strings"][0], "value", "x" * 1025),
        "with-missing": (functions[0]["with_bindings"][0], "name", None),
        "with-unknown": (functions[0]["with_bindings"][0], "unknown", True),
        "with-bad-expression": (functions[0]["with_bindings"][0], "expression", "x +"),
        "reference-missing": (references[0], "line", None),
        "reference-unknown": (references[0], "unknown", True),
        "reference-bad-expression": (references[0], "expression", "x +"),
        "reference-wrong-category": (references[0], "expression", "helper()"),
    }
    if mutation == "function-over-count":
        ir["functions"] = functions * 10_001
        return
    target, key, value = targets[mutation]
    if value is None:
        target.pop(key)
    else:
        target[key] = value


@pytest.mark.parametrize(
    "mutation",
    [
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
    ],
)
def test_incremental_cache_rejects_every_malformed_python_linker_shape_as_one_miss(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    root = tmp_path / "repo"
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
    canonical = tmp_path / "canonical.sqlite"
    index_builder.build(root, canonical, force=True)
    with sqlite3.connect(canonical) as connection:
        payload = connection.execute(
            "SELECT payload FROM file_extractions WHERE path=?", (target,)
        ).fetchone()[0]
        parsed = json.loads(payload)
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

    index_builder.build(root, warm, force=True, reuse_database=canonical)
    index_builder.build(root, clean, force=True)

    assert extracted == [target, "services/demo/other.py", target]
    assert _projection(warm) == _projection(clean)


def test_incremental_cache_persists_exact_canonical_json_v1_bytes(
    full_repo: tuple[Path, Path],
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    _root, canonical = full_repo
    index_builder.build(_root, canonical, force=True)
    with sqlite3.connect(canonical) as connection:
        payload, payload_format, payload_digest, payload_bytes = connection.execute(
            "SELECT payload, payload_format, payload_digest, payload_bytes "
            "FROM file_extractions ORDER BY path LIMIT 1"
        ).fetchone()

    parsed = json.loads(payload.decode("utf-8"))
    canonical_bytes = json.dumps(
        parsed,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    assert payload_format == "json-v1" == index_cache.PAYLOAD_FORMAT
    assert payload == canonical_bytes
    assert payload_digest == hashlib.sha256(payload).hexdigest()
    assert payload_bytes == len(payload)


@pytest.mark.parametrize("delta, admitted", [(-1, False), (0, True), (1, True)])
def test_incremental_cache_payload_bound_is_exact_and_omits_overflow(
    full_repo: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    delta: int,
    admitted: bool,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache, index_extract

    root, _canonical = full_repo
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    source = root / target
    content = source.read_bytes()
    extraction = index_extract.extract_file(
        source,
        root,
        hashlib.sha256(content).hexdigest(),
        len(content.splitlines()),
    )
    payload_size = index_cache.encode(extraction)[2]
    monkeypatch.setattr(index_cache, "MAX_PAYLOAD_BYTES", payload_size + delta)

    rows = index_cache.rows((extraction,), "test-version")

    assert bool(rows) is admitted


@pytest.mark.parametrize("mutation", ["noncanonical", "trailing", "malformed"])
def test_incremental_cache_rejects_noncanonical_or_invalid_json_bytes_independently(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with sqlite3.connect(canonical) as connection:
        payload = connection.execute(
            "SELECT payload FROM file_extractions WHERE path=?", (target,)
        ).fetchone()[0]
        if mutation == "noncanonical":
            mutated = json.dumps(json.loads(payload), ensure_ascii=False).encode("utf-8")
        elif mutation == "trailing":
            mutated = payload + b"\n"
        else:
            mutated = b"{"
        connection.execute(
            "UPDATE file_extractions SET payload=?, payload_bytes=?, payload_digest=? WHERE path=?",
            (mutated, len(mutated), hashlib.sha256(mutated).hexdigest(), target),
        )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(root, tmp_path / f"{mutation}.sqlite", force=True, reuse_database=canonical)

    assert extracted == [target]


@pytest.mark.parametrize("sidecar", ["-wal", "-shm", "-journal"])
def test_incremental_cache_rejects_database_with_sidecar(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sidecar: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    Path(f"{canonical}{sidecar}").write_bytes(b"untrusted sidecar")
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root, tmp_path / f"sidecar{sidecar}.sqlite", force=True, reuse_database=canonical
    )

    assert extracted == sorted(
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    )


def test_incremental_cache_binds_validation_and_read_to_opened_inode(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    replacement = tmp_path / "replacement.sqlite"
    replacement.write_bytes(b"not sqlite")
    os.link(canonical, tmp_path / "opened-inode.sqlite")
    original_open = index_cache.os.open
    replaced = False

    def replace_path_after_secure_open(
        path: object, flags: int, *args: object, **kwargs: object
    ) -> int:
        nonlocal replaced
        descriptor = original_open(path, flags, *args, **kwargs)
        if Path(path) == canonical and not replaced:
            replaced = True
            os.replace(replacement, canonical)
        return descriptor

    monkeypatch.setattr(index_cache.os, "open", replace_path_after_secure_open)
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(root, tmp_path / "inode.sqlite", force=True, reuse_database=canonical)

    assert extracted == sorted(
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    )


def test_incremental_cache_rejects_symlink_reuse_database(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    symlink = tmp_path / "reuse.sqlite"
    symlink.symlink_to(canonical)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with sqlite3.connect(canonical) as connection:
        version = str(
            connection.execute(
                "SELECT extraction_version FROM file_extractions WHERE path=?", (target,)
            ).fetchone()[0]
        )
    content = (root / target).read_bytes()

    assert (
        index_cache.load(
            symlink,
            root=root,
            candidates={
                target: (
                    hashlib.sha256(content).hexdigest(),
                    "python",
                    len(content.splitlines()),
                    False,
                    False,
                )
            },
            extraction_version=version,
        )
        == {}
    )


@pytest.mark.parametrize("mutation", ["node", "python_ir", "typescript_ir"])
def test_incremental_cache_cross_language_observations_are_independent_misses(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    root, canonical = full_repo
    index_builder.build(root, canonical, force=True)
    target = "packages/sdk/src/contextunity/sdk/helpers.py"
    with sqlite3.connect(canonical) as connection:
        payload = connection.execute(
            "SELECT payload FROM file_extractions WHERE path=?", (target,)
        ).fetchone()[0]
        parsed = json.loads(payload)
        if mutation == "node":
            parsed["nodes"][0]["language"] = "javascript"
        elif mutation == "python_ir":
            parsed["language"] = "javascript"
            connection.execute(
                "UPDATE file_extractions SET language='javascript' WHERE path=?", (target,)
            )
        else:
            parsed["typescript_imports"] = [[1, "./foreign"]]
        mutated = json.dumps(
            parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        connection.execute(
            "UPDATE file_extractions SET payload=?, payload_bytes=?, payload_digest=? WHERE path=?",
            (mutated, len(mutated), hashlib.sha256(mutated).hexdigest(), target),
        )
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root, tmp_path / f"language-{mutation}.sqlite", force=True, reuse_database=canonical
    )

    assert extracted == [target]


def test_incremental_cache_invalid_database_reuses_nothing(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _canonical = full_repo
    invalid = tmp_path / "invalid.sqlite"
    invalid.write_bytes(b"not sqlite")
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / "rebuilt.sqlite",
        force=True,
        reuse_database=invalid,
    )

    assert extracted == [
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    ]


def test_incremental_cache_oversized_database_is_rejected_before_sqlite_open(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    root, _canonical = full_repo
    oversized = tmp_path / "oversized.sqlite"
    with oversized.open("wb") as stream:
        stream.truncate(index_cache.MAX_DATABASE_BYTES + 1)
    original_connect = sqlite3.connect

    def connect(database: object, *args: object, **kwargs: object) -> sqlite3.Connection:
        if str(database).startswith(oversized.as_uri()):
            raise AssertionError("oversized cache must be rejected before SQLite open")
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(index_cache.sqlite3, "connect", connect)
    extracted, _reset = _count_extractions(monkeypatch)

    index_builder.build(
        root,
        tmp_path / "rebuilt.sqlite",
        force=True,
        reuse_database=oversized,
    )

    assert extracted == [
        path.relative_to(root).as_posix() for path in discover_source_files(root).paths
    ]


def test_incremental_cache_relinks_all_files_after_one_file_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "repo"
    _write(root, "extensions/rag/ui/api.ts", "export const oldName = () => 1\n")
    caller = "extensions/rag/ui/page.ts"
    _write(root, caller, "import { oldName } from './api'\nexport const page = oldName()\n")
    canonical = tmp_path / "canonical.sqlite"
    index_builder.build(root, canonical, force=True)
    _write(root, "extensions/rag/ui/api.ts", "export const newName = () => 1\n")
    extracted, _reset = _count_extractions(monkeypatch)
    rebuilt = tmp_path / "relinked.sqlite"

    index_builder.build(root, rebuilt, force=True, reuse_database=canonical)

    assert extracted == ["extensions/rag/ui/api.ts"]
    with sqlite3.connect(rebuilt) as connection:
        imports = list(
            connection.execute(
                "SELECT src, dst FROM edge_relations WHERE kind='imports' ORDER BY src, dst"
            )
        )
    assert imports == [("module:extensions/rag/ui/page.ts", "module:extensions/rag/ui/api.ts")]


def test_clean_and_warm_rebuilds_have_identical_persisted_projection(
    full_repo: tuple[Path, Path],
    tmp_path: Path,
) -> None:
    root, canonical = full_repo
    clean = tmp_path / "clean.sqlite"
    warm = tmp_path / "warm.sqlite"
    index_builder.build(root, canonical, force=True)
    index_builder.build(root, clean, force=True, reuse_database=tmp_path / "missing.sqlite")
    index_builder.build(root, warm, force=True, reuse_database=canonical)

    assert _projection(clean) == _projection(warm)


def test_find_path_reads_only_reached_frontiers(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    statements: list[str] = []

    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(statements.append)
        result = index_queries.find_path(
            connection,
            "function:do_ping",
            "handler:Ping",
        )

    assert result["found"] is True
    assert not any("SELECT * FROM edges ORDER BY id" in statement for statement in statements)
    frontier_queries = [statement for statement in statements if "WHERE src IN" in statement]
    assert frontier_queries
    assert all("LIMIT" in statement for statement in frontier_queries)


def test_slice_rpc_applies_one_coherent_budget(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    for number in range(30):
        _write(
            root,
            f"services/demo/src/contextunity/demo/caller_{number}.py",
            f"def caller_{number}(stub, request):\n    return stub.Ping(request)\n",
        )
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.slice_rpc(connection, "rpc:DemoService.Ping", limit=10)

    nodes = [node for group in result["groups"].values() for node in group]
    node_ids = {str(node["id"]) for node in nodes}
    assert len(node_ids) <= 10
    assert len(result["edges"]) <= 10
    assert result["truncated"] is True
    assert all(
        str(edge["src"]) in node_ids and str(edge["dst"]) in node_ids for edge in result["edges"]
    )


def test_nested_calls_and_source_symlinks_remain_conservative(
    sample_repo: tuple[Path, Path],
    tmp_path: Path,
) -> None:
    root, database = sample_repo
    _write(
        root,
        "packages/sdk/nested.py",
        """
            def outer():
                def nested(stub, request):
                    return stub.Ping(request)
                return nested
        """,
    )
    index_builder.build(root, database)

    result = _query(database, "outer")
    assert "calls_rpc" not in {edge["kind"] for edge in result["edges"]}

    symlink_root = tmp_path / "symlink-repo"
    (symlink_root / "packages").mkdir(parents=True)
    outside = tmp_path / "outside.py"
    outside.write_text("def leaked():\n    return 'secret'\n", encoding="utf-8")
    (symlink_root / "packages" / "leaked.py").symlink_to(outside)
    symlink_database = symlink_root / ".cache" / "code-map.sqlite"

    built = index_builder.build(symlink_root, symlink_database)
    assert built["files"] == 0
    assert built["nodes"] == 0


def test_modules_components_calls_proto_and_slice_evidence_match_legacy_contract(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    build = index_builder.build(root, database)
    ping = _query(database, "Ping")
    helpers = _query(database, "normalize")

    with sqlite3.connect(database) as connection:
        slice_result = index_queries.slice_rpc(connection, "rpc:Ping")
        unwired = index_queries.unwired(connection)

    assert build["languages"] == {
        "proto": 2,
        "python": 4,
        "toml": 1,
        "typescript": 2,
        "yaml": 1,
    }
    assert {edge["kind"] for edge in ping["edges"]} >= {
        "request_type",
        "response_type",
        "belongs_to_service",
    }
    assert {edge["kind"] for edge in helpers["edges"]} >= {"imports", "calls"}
    assert any(
        node["kind"] == "component" and node["name"] == "contextunity-sdk"
        for node in helpers["nodes"]
    )
    assert slice_result["complete"] is True
    assert {node["name"] for node in slice_result["groups"]["config"]} == {"STRICT_GATE"}
    assert {node["name"] for node in slice_result["groups"]["permissions"]} == {"brain:read"}
    assert {node["name"] for node in slice_result["groups"]["tests"]} == {"test_ping"}
    assert unwired["rpcs"] == []


def test_impact_neighbors_views_and_contextunity_analysis_match_legacy_contract(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        impact = index_queries.impact(connection, "function:normalize", depth=2)
        neighbors = index_queries.neighbors(connection, "module:contextunity.sdk.helpers")
        summary = index_queries.impact(
            connection,
            "function:normalize",
            depth=2,
            limit=2,
            view="summary",
            profile="contract",
        )
        paths = index_queries.impact(
            connection,
            "function:normalize",
            depth=2,
            view="paths-only",
            profile="release",
        )

    assert [level["depth"] for level in impact["levels"]] == [0, 1, 2]
    assert "do_ping" in {node["name"] for node in impact["levels"][1]["nodes"]}
    assert impact["analysis"]["profile"] == "runtime"
    assert impact["analysis"]["risk_level"] == "medium"
    assert impact["analysis"]["reasons"] == ["transitive downstream impact reaches depth 2"]
    assert impact["analysis"]["recommended_gates"] == ["affected-tests", "focused-tests"]
    assert impact["analysis"]["evidence"][0]["kind"] == "calls"
    assert neighbors["truncated"] is False
    assert "imports" in {edge["kind"] for edge in neighbors["edges"]}
    assert summary["mode"] == "summary"
    assert summary["truncated"] is True
    assert summary["node_count"] == 2
    assert summary["limit"] == 2
    assert summary["levels"][0]["node_count"] == 1
    assert summary["levels"][1]["paths"] == ["packages/sdk/src/contextunity/sdk/client.py"]
    assert summary["edge_kinds"] == {"calls": 1}
    assert summary["analysis"]["profile"] == "contract"
    assert summary["analysis"]["risk_level"] == "high"
    assert "widen-impact-query" in summary["analysis"]["recommended_gates"]
    assert paths["mode"] == "paths-only"
    assert paths["truncated"] is False
    assert paths["paths"] == [
        "packages/sdk/src/contextunity/sdk/client.py",
        "packages/sdk/src/contextunity/sdk/helpers.py",
        "services/demo/tests/test_handler.py",
    ]
    assert paths["analysis"]["profile"] == "release"
    assert paths["analysis"]["recommended_gates"] == [
        "affected-tests",
        "focused-tests",
        "release-gate",
    ]


def test_impact_profiles_classify_contextunity_boundaries(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        security = index_queries.impact(connection, "permission:brain:read", profile="security")
        function_security = index_queries.impact(connection, "function:Ping", profile="security")
        config = index_queries.impact(connection, "config:STRICT_GATE", profile="config")
        function_config = index_queries.impact(connection, "function:Ping", profile="config")
        contract = index_queries.impact(connection, "rpc:Ping", profile="contract")
        function_contract = index_queries.impact(connection, "function:do_ping", profile="contract")
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="unsupported impact profile"):
            index_queries.impact(connection, "rpc:Ping", profile="unknown")

    assert security["analysis"]["risk_level"] == "high"
    assert "security" in security["analysis"]["affected_categories"]
    assert "authorization-fail-paths" in security["analysis"]["recommended_gates"]
    assert security["analysis"]["evidence"][0]["kind"] == "uses_permission"
    assert "security" in function_security["analysis"]["affected_categories"]
    assert function_security["analysis"]["evidence"][0]["kind"] == "uses_permission"
    assert config["analysis"]["risk_level"] == "medium"
    assert "config-resolution" in config["analysis"]["recommended_gates"]
    assert "config" in function_config["analysis"]["affected_categories"]
    assert function_config["analysis"]["evidence"][0]["kind"] == "reads_config"
    assert contract["analysis"]["risk_level"] == "high"
    assert "rpc-contract-parity" in contract["analysis"]["recommended_gates"]
    assert "contract" in function_contract["analysis"]["affected_categories"]
    assert function_contract["analysis"]["evidence"][0]["kind"] == "calls_rpc"


def test_explain_composes_exact_ownership_boundaries_and_impact(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.explain(
            connection,
            "function:Ping",
            depth=2,
            limit=20,
            profile="release",
        )

    assert result["composed_from"] == ["impact", "neighbors", "slice"]
    assert result["ownership"][0]["kind"] == "component"
    assert {item["kind"] for item in result["boundaries"]} == {
        "reads_config",
        "uses_permission",
    }
    assert {"config", "security"} <= set(result["impact"]["analysis"]["affected_categories"])
    assert result["confidence"] == "exact"
    assert result["heuristics_used"] is False


def test_diff_impact_aggregates_existing_file_impact_without_heuristics(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.diff_impact(
            connection,
            [
                "packages/sdk/src/contextunity/sdk/helpers.py",
                "services/demo/src/contextunity/demo/handler.py",
            ],
            depth=2,
            limit=20,
            profile="release",
        )

    assert result["changed_path_count"] == 2
    assert result["resolved_path_count"] == 2
    assert {item["path"] for item in result["changes"]} == {
        "packages/sdk/src/contextunity/sdk/helpers.py",
        "services/demo/src/contextunity/demo/handler.py",
    }
    assert {"config", "security", "tests"} <= set(result["analysis"]["affected_categories"])
    assert result["heuristics_used"] is False


def test_path_profile_returns_deterministic_ranking_evidence(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.find_path(
            connection,
            "function:do_ping",
            "handler:Ping",
            profile="contract",
        )

    assert result["found"] is True
    assert result["ranking"]["profile"] == "contract"
    assert result["ranking"]["edge_kinds"] == ["calls_rpc", "handles"]
    assert result["ranking"]["confidence"] == "exact"
    assert result["ranking"]["heuristics_used"] is False


def test_typescript_yaml_doctor_export_and_entrypoint_match_legacy_contract(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    _write(root, "services/demo/src/contextunity/demo/broken.py", "def broken(:\n")
    _write(
        root,
        "services/demo/src/contextunity/demo/cli.py",
        """
            @app.command("serve")
            def serve():
                return None
        """,
    )
    index_builder.build(root, database)
    output = root / "graph.json"

    api = _query(database, "extensions.rag.ui.api")
    config = _query(database, "memory.limit")
    serve = _query(database, "serve")
    with sqlite3.connect(database) as connection:
        doctor = index_queries.doctor(connection)
        exported = index_queries.export_graph(connection, output)

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert "imports" in {edge["kind"] for edge in api["edges"]}
    assert any(node["kind"] == "declaration" for node in config["nodes"])
    assert doctor["parse_errors"][0]["path"].endswith("broken.py")
    assert exported["output"] == str(output.resolve())
    assert payload["schema_version"]
    assert payload["nodes"] and payload["edges"]
    assert "registers" in {edge["kind"] for edge in serve["edges"]}


def test_file_selectors_expand_to_symbols_tests_and_callers(tmp_path: Path) -> None:
    _write(tmp_path, "services/demo/src/demo/target.py", "def target():\n    return 1\n")
    _write(
        tmp_path,
        "services/demo/tests/test_target.py",
        "from demo.target import target\n\ndef test_target():\n    assert target() == 1\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        impact = index_queries.impact(
            connection,
            "file:services/demo/src/demo/target.py",
            depth=2,
            limit=30,
            view="paths-only",
        )
        neighbors = index_queries.neighbors(
            connection,
            "file:services/demo/src/demo/target.py",
            depth=2,
            limit=30,
        )
        evidence_slice = index_queries.slice_evidence(
            connection,
            "file:services/demo/src/demo/target.py",
            limit=30,
        )

    assert "services/demo/tests/test_target.py" in impact["paths"]
    assert any(node["kind"] == "test" for node in neighbors["nodes"])
    assert evidence_slice["groups"]["tests"]
    assert evidence_slice["complete"] is True


def test_unique_typed_method_and_mcp_registration_are_linked(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/core/src/demo/client.py",
        "class BrainClient:\n    async def get_cell(self):\n        return None\n",
    )
    _write(
        tmp_path,
        "services/forge/src/demo/docs.py",
        "from demo.client import BrainClient\n\n"
        "async def get_doc(brain: BrainClient):\n"
        "    return await brain.get_cell()\n\n"
        "def register(server):\n"
        "    server.tool(name='get_doc')(get_doc)\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.query(connection, "get_doc", limit=30)

    kinds = {(edge["kind"], str(edge["dst"])) for edge in result["edges"]}
    assert any(kind == "calls" and "BrainClient.get_cell" in dst for kind, dst in kinds)
    assert any(kind == "registers" and dst.endswith(":get_doc") for kind, dst in kinds)


def test_source_classification_covers_pytest_suffix_and_generated_stubs() -> None:
    assert is_test_path("services/demo/check_test.py") is True
    assert is_test_path("services/demo/check_test.pyi") is True
    assert is_generated_path("packages/core/demo_pb2.pyi") is True
    assert is_generated_path("packages/core/demo_pb2_grpc.pyi") is True


def test_file_projection_is_deterministically_bounded(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "services/demo/src/demo/many.py",
        "\n".join(f"def item_{index}(): return {index}" for index in range(20)),
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.neighbors(
            connection,
            "file:services/demo/src/demo/many.py",
            limit=5,
        )

    assert len(result["nodes"]) <= 5
    assert result["truncated"] is True
    assert result["resolution"]["projection_truncated"] is True


def test_neighbors_deduplicate_relations_before_capacity(tmp_path: Path) -> None:
    repeated = "".join("    shared()\n" for _ in range(100))
    _write(
        tmp_path,
        "services/demo/src/demo/relations.py",
        "def shared(): return 1\n"
        "def other(): return 2\n"
        "def start():\n"
        f"{repeated}"
        "    return other()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.neighbors(connection, "function:start", direction="out", limit=3)

    destinations = {str(edge["dst"]) for edge in result["edges"]}
    assert any(destination.endswith(":shared") for destination in destinations)
    assert any(destination.endswith(":other") for destination in destinations)
    assert len(result["edges"]) == 2


def test_quality_uses_raw_edge_occurrence_multiplicity(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "services/demo/src/demo/relations.py",
        "def shared(): return 1\ndef start(): shared(); shared()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        quality = index_queries.doctor(connection)["quality"]["edges"]
        occurrence_count = connection.execute(
            "SELECT occurrence_count FROM edges WHERE kind = 'calls'"
        ).fetchone()

    assert occurrence_count is not None
    assert occurrence_count[0] == 2
    assert quality["total"] == quality["unique_relations"] + 1
    assert quality["repeated_relations"] == 1


def test_query_deduplicates_bounded_literal_discovery_terms_before_sql() -> None:
    with sqlite3.connect(":memory:") as connection:
        connection.executescript(
            "CREATE TABLE nodes ("
            "id TEXT, kind TEXT, name TEXT, qualname TEXT, path TEXT, line INTEGER, "
            "is_test INTEGER, language TEXT, generated INTEGER, details TEXT);"
            "CREATE TABLE edges ("
            "id INTEGER PRIMARY KEY, src TEXT, dst TEXT, kind TEXT, path TEXT, line INTEGER, "
            "evidence TEXT, confidence TEXT, occurrence_count INTEGER);"
            "CREATE VIEW edge_relations AS "
            "SELECT id, src, dst, kind, path, line, evidence, confidence FROM edges"
        )
        connection.execute(
            "INSERT INTO nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "node:one",
                "function",
                "target",
                "demo.target",
                "packages/core/demo.py",
                1,
                0,
                "python",
                0,
                "{}",
            ),
        )
        result = index_queries.query(connection, "target target")
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        with pytest.raises(
            LocalEvidenceInvalidArgumentError, match="discovery query_text is invalid"
        ):
            index_queries.discover(
                connection,
                query_text="x" * 513,
                match_mode="all",
                component=None,
                path_prefix=None,
                source_class=None,
                cursor=None,
                limit=80,
            )

    assert result["terms"] == ["target"]
    assert not any("FROM nodes" in statement for statement in statements)


def test_unproven_client_receiver_names_do_not_invent_calls(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/core/src/demo/client.py",
        "class BrainClient:\n"
        "    async def get_cell(self): return None\n\n"
        "class RareClient:\n"
        "    async def rare(self): return None\n",
    )
    _write(
        tmp_path,
        "services/forge/src/demo/callers.py",
        "class Client: pass\n\n"
        "async def by_service_name(brain): return await brain.get_cell()\n"
        "async def by_client_name(something_client): return await something_client.rare()\n"
        "async def by_short_type(value: Client): return await value.get_cell()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT src, dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%callers.py%'"
        ).fetchall()

    assert rows == []


def test_explicit_package_reexports_resolve_typed_receiver_test_edges(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "packages/demo/src/demo/impl.py",
        "class Service:\n    async def invoke(self): return None\n",
    )
    _write(
        tmp_path,
        "packages/demo/src/demo/public/__init__.py",
        "from ..impl import Service as PublicService\n",
    )
    _write(
        tmp_path,
        "packages/demo/src/demo/__init__.py",
        "from .public import PublicService\n",
    )
    _write(
        tmp_path,
        "packages/demo/tests/test_service.py",
        "from demo import PublicService\n\n"
        "async def _invoke(service: PublicService):\n"
        "    await service.invoke()\n\n"
        "async def test_invoke():\n"
        "    await _invoke(PublicService())\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT src, dst, kind, confidence FROM edge_relations "
            "WHERE (src LIKE '%test_service.py%' OR src LIKE '%demo/__init__.py%') "
            "ORDER BY src, dst, kind"
        ).fetchall()

    assert any(
        src.endswith(":_invoke")
        and dst.endswith(":Service.invoke")
        and kind == "tests"
        and confidence == "exact"
        for src, dst, kind, confidence in rows
    )
    assert any(
        src.endswith(":test_invoke") and dst.endswith(":_invoke") and kind == "calls"
        for src, dst, kind, _confidence in rows
    )


def test_function_local_imports_link_exact_calls_and_helper_test_evidence(tmp_path: Path) -> None:
    """Retain local imports through the cache IR before resolving exact call edges."""
    from contextunity.forge.workspace.code_map import index_extract, index_python_links

    _write(
        tmp_path,
        "services/forge/src/contextunity/forge/workspace/code_map/index_extract.py",
        Path(index_extract.__file__).read_text(encoding="utf-8"),
    )
    _write(
        tmp_path,
        "services/forge/src/contextunity/forge/workspace/code_map/index_python_links.py",
        Path(index_python_links.__file__).read_text(encoding="utf-8"),
    )
    _write(tmp_path, "services/demo/runtime.py", "def target() -> int:\n    return 1\n")
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        "def _helper() -> int:\n"
        "    from services.demo.runtime import target\n"
        "    return target()\n\n"
        "def test_target_through_helper() -> None:\n"
        "    assert _helper() == 1\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        link_edges = connection.execute(
            "SELECT src, dst, kind, confidence FROM edge_relations "
            "WHERE src LIKE '%index_extract.py%' AND dst LIKE '%index_python_links.py%'"
        ).fetchall()
        helper_edges = connection.execute(
            "SELECT src, dst, kind, confidence FROM edge_relations "
            "WHERE src LIKE '%test_runtime.py%' OR dst LIKE '%test_runtime.py%' "
            "ORDER BY src, dst, kind"
        ).fetchall()
        inspection = index_queries.inspect_symbol(connection, "function:target", limit=20)

    assert any(
        src.endswith(":link")
        and dst.endswith(":link_python")
        and kind == "calls"
        and confidence == "exact"
        for src, dst, kind, confidence in link_edges
    )
    assert any(
        src.endswith(":_helper")
        and dst.endswith(":target")
        and kind == "tests"
        and confidence == "exact"
        for src, dst, kind, confidence in helper_edges
    )
    assert [item["name"] for item in inspection["tests"]] == ["_helper"]
    assert [item["test"]["name"] for item in inspection["indirect_tests"]] == [
        "test_target_through_helper"
    ]


def test_package_reexports_fail_closed_for_ambiguous_cyclic_and_dynamic_targets(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "packages/demo/src/left.py", "class Service:\n    def run(self): pass\n")
    _write(tmp_path, "packages/demo/src/right.py", "class Service:\n    def run(self): pass\n")
    _write(
        tmp_path,
        "packages/demo/src/facade/__init__.py",
        "from left import Service\nfrom right import Service\n",
    )
    _write(tmp_path, "packages/demo/src/cycle_a/__init__.py", "from cycle_b import Service\n")
    _write(tmp_path, "packages/demo/src/cycle_b/__init__.py", "from cycle_a import Service\n")
    _write(tmp_path, "packages/demo/src/wildcard/__init__.py", "from left import *\n")
    _write(tmp_path, "packages/demo/src/missing/__init__.py", "from nowhere import Service\n")
    _write(
        tmp_path,
        "packages/demo/src/dynamic/__init__.py",
        "from importlib import import_module\nService = import_module('left').Service\n",
    )
    _write(
        tmp_path,
        "packages/demo/src/nested/__init__.py",
        "if True:\n    from left import Service\n",
    )
    _write(
        tmp_path,
        "services/demo/src/callers.py",
        "from facade import Service\n"
        "from cycle_a import Service as CyclicService\n"
        "from wildcard import Service as WildcardService\n"
        "from missing import Service as MissingService\n"
        "from dynamic import Service as DynamicService\n"
        "from nested import Service as NestedService\n\n"
        "def ambiguous(value: Service): value.run()\n"
        "def cyclic(value: CyclicService): value.run()\n"
        "def wildcard(value: WildcardService): value.run()\n"
        "def missing(value: MissingService): value.run()\n"
        "def dynamic(value: DynamicService): value.run()\n"
        "def nested(value: NestedService): value.run()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT src, dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%callers.py%'"
        ).fetchall()

    assert rows == []


def test_local_symbol_shadows_reexport_and_initializer_change_relinks_cache(tmp_path: Path) -> None:
    _write(tmp_path, "packages/demo/src/left.py", "class Service:\n    def run(self): pass\n")
    _write(tmp_path, "packages/demo/src/right.py", "class Service:\n    def run(self): pass\n")
    initializer = "packages/demo/src/facade/__init__.py"
    _write(
        tmp_path,
        initializer,
        "from left import Service\n\nclass Service:\n    def run(self): pass\n",
    )
    _write(
        tmp_path,
        "services/demo/src/caller.py",
        "from facade import Service\n\ndef call(value: Service): value.run()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        first_target = connection.execute(
            "SELECT dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%caller.py%'"
        ).fetchone()

    assert first_target is not None and "facade/__init__.py" in first_target[0]

    _write(tmp_path, initializer, "from right import Service\n")
    result = index_builder.build(tmp_path, database)
    with sqlite3.connect(database) as connection:
        second_target = connection.execute(
            "SELECT dst FROM edge_relations WHERE kind = 'calls' AND src LIKE '%caller.py%'"
        ).fetchone()

    assert result["status"] == "rebuilt"
    assert second_target is not None and "right.py" in second_target[0]


def test_neighbors_do_not_expand_high_degree_hubs(tmp_path: Path) -> None:
    _write(tmp_path, "packages/core/src/demo/core.py", "def shared():\n    return 1\n")
    _write(
        tmp_path,
        "services/demo/src/demo/start.py",
        "from demo.core import shared\n\ndef start():\n    return shared()\n",
    )
    for number in range(140):
        _write(
            tmp_path,
            f"services/demo/src/demo/consumer_{number}.py",
            "from demo.core import shared\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with sqlite3.connect(database) as connection:
        result = index_queries.neighbors(
            connection,
            "file:services/demo/src/demo/start.py",
            depth=3,
            limit=100,
        )

    paths = {str(node["path"]) for node in result["nodes"]}
    assert not any("consumer_" in path for path in paths)
    assert result["suppressed_hubs"]


def test_concurrent_explicit_rebuilds_leave_a_complete_code_map(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: index_builder.build(root, database), range(4)))

    assert all(result["status"] in {"rebuilt", "unchanged"} for result in results)
    with sqlite3.connect(database) as connection:
        assert index_queries.status(connection)["schema_version"] == SCHEMA_VERSION


def test_force_rebuild_keeps_ten_graph_reads_on_complete_old_snapshot(
    full_repo: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reads complete during staged rebuilds.

    Kills in-place-lock, non-atomic-publish, and global-read-lock mutations.
    """
    root, database = full_repo
    index_builder.build(root, database)
    old_projection = _projection(database)
    with sqlite3.connect(database) as connection:
        old_corpus_hash = index_queries.status(connection)["corpus_hash"]
    _write(
        root,
        "services/demo/src/contextunity/demo/new_handler.py",
        "def newly_indexed_handler():\n    return 'new'\n",
    )

    publication_ready = threading.Event()
    release_publication = threading.Event()
    publication_completed = threading.Event()
    resolving_reads = threading.Barrier(10)
    original_resolve_one = index_query_selectors.resolve_one
    original_replace = Path.replace

    def hold_before_real_publication(path: Path, target: Path) -> Path:
        if path != database and Path(target).resolve() == database:
            publication_ready.set()
            assert release_publication.wait(timeout=10), "test did not release staged publication"
            result = original_replace(path, target)
            publication_completed.set()
            return result
        return original_replace(path, target)

    monkeypatch.setattr(Path, "replace", hold_before_real_publication)

    def synchronize_real_resolution(*args: object, **kwargs: object) -> object:
        resolving_reads.wait(timeout=5)
        return original_resolve_one(*args, **kwargs)

    monkeypatch.setattr(index_query_selectors, "resolve_one", synchronize_real_resolution)
    with ThreadPoolExecutor(max_workers=11) as executor:
        rebuild = executor.submit(index_builder.build, root, database, True)

        def read_old_snapshot(read_number: int) -> tuple[int, float, dict[str, object]]:
            started_at = time.perf_counter()
            with sqlite3.connect(database, timeout=1) as connection:
                assert index_queries.status(connection)["corpus_hash"] == old_corpus_hash
                assert (
                    index_queries.query(connection, "newly_indexed_handler")["selected_count"] == 0
                )
                if read_number % 2:
                    result = index_queries.impact(
                        connection,
                        "function:normalize",
                        depth=3,
                        limit=100,
                        profile="runtime",
                    )
                else:
                    result = index_queries.neighbors(
                        connection,
                        "module:contextunity.sdk.helpers",
                        depth=2,
                        limit=100,
                        profile="release",
                    )
                assert index_queries.status(connection)["corpus_hash"] == old_corpus_hash
                assert (
                    index_queries.query(connection, "newly_indexed_handler")["selected_count"] == 0
                )
            return read_number, time.perf_counter() - started_at, result

        try:
            assert publication_ready.wait(timeout=10), (
                "force rebuild did not reach real publication"
            )
            reads = [executor.submit(read_old_snapshot, number) for number in range(10)]
            completed_reads = [read.result(timeout=5) for read in reads]
            elapsed_by_read = {number: elapsed for number, elapsed, _result in completed_reads}

            assert len(elapsed_by_read) == 10
            assert max(elapsed_by_read.values()) < 5, elapsed_by_read
            assert all(
                result.get("nodes") or result.get("levels") for _, _, result in completed_reads
            )
            assert _projection(database) == old_projection
        finally:
            release_publication.set()
        rebuilt = rebuild.result(timeout=10)

    assert rebuilt["status"] == "rebuilt"
    assert publication_completed.is_set()
    with sqlite3.connect(database) as connection:
        assert index_queries.status(connection)["schema_version"] == SCHEMA_VERSION
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
    assert _query(database, "newly_indexed_handler")["selected_count"] == 1
