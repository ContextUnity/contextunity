"""Parity fixtures for Code Map's former local Architecture Index semantics."""

from __future__ import annotations

import json
import sqlite3
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_model import discover_source_files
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


def test_bounded_edge_candidates_rank_semantics_before_sql_limit() -> None:
    with sqlite3.connect(":memory:") as connection:
        connection.row_factory = sqlite3.Row
        connection.execute(
            "CREATE TABLE edges (id INTEGER PRIMARY KEY, src TEXT, dst TEXT, kind TEXT, "
            "path TEXT, line INTEGER, evidence TEXT, confidence TEXT, occurrence_count INTEGER)"
        )
        for index in range(9):
            connection.execute(
                "INSERT INTO edges VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    index + 1,
                    f"import-{index}",
                    "target",
                    "imports",
                    f"a/{index}.py",
                    1,
                    "",
                    "1",
                    1,
                ),
            )
        connection.execute(
            "INSERT INTO edges VALUES (?,?,?,?,?,?,?,?,?)",
            (100, "direct-call", "target", "calls", "z/direct.py", 1, "", "1", 1),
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
                    "FROM edges ORDER BY id"
                )
            )

    assert persisted_edges(first_database) == persisted_edges(second_database)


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
            "evidence TEXT, confidence TEXT, occurrence_count INTEGER)"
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
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="query terms must be at most"):
            index_queries.query(connection, "x" * 513)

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
            "SELECT src, dst FROM edges WHERE kind = 'calls' AND src LIKE '%callers.py%'"
        ).fetchall()

    assert rows == []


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
        assert index_queries.status(connection)["schema_version"] == "5"
