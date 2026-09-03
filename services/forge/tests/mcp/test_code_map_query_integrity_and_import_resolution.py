from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_json_dict_list
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace import removal_proof
from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION
from contextunity.forge.workspace.code_map_response import validate_result_bounds
from contextunity.forge.workspace.contracts import RemovalProofRequest


def removal_request(
    *, baseline_revision: str, corpus_paths: list[str], forbidden: list[dict[str, str]]
) -> RemovalProofRequest:
    """Validate JSON-shaped removal-request fixtures at the public boundary."""
    return RemovalProofRequest.model_validate(
        {
            "baseline_revision": baseline_revision,
            "corpus_paths": corpus_paths,
            "forbidden": forbidden,
        }
    )


@pytest.mark.parametrize("schema_value", ["4", "5", "future", None])
def test_index_current_predicate_requires_exact_schema_version(
    tmp_path: Path,
    schema_value: str | None,
) -> None:
    write_test_file(tmp_path, "services/demo/owner.py", "def owner() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        if schema_value is None:
            connection.execute("DELETE FROM metadata WHERE key='schema_version'")
        else:
            connection.execute(
                "UPDATE metadata SET value=? WHERE key='schema_version'", (schema_value,)
            )
        connection.commit()

    assert index_builder.is_current(tmp_path, database) is False
    assert index_builder.build(tmp_path, database)["status"] == "rebuilt"
    with sqlite3.connect(database) as connection:
        row = connection.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()
    assert row is not None
    assert row[0] == SCHEMA_VERSION


def test_discovery_limit_does_not_bound_fixed_candidate_metadata() -> None:
    validate_result_bounds(
        {
            "candidates": [
                {
                    "match_reasons": [
                        "exact_identifier",
                        "all_terms",
                        "production_class",
                    ]
                }
            ],
            "incomplete_reasons": ["excluded_files", "parse_errors"],
        },
        limit=1,
    )


def test_discovery_sql_work_is_page_bounded(tmp_path: Path) -> None:
    body = "\n".join(f"def shared_owner_{index}() -> None: pass" for index in range(300))
    write_test_file(tmp_path, "services/demo/owners.py", body)
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    statements: list[str] = []

    def record_select_statement(statement: str) -> None:
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(record_select_statement)
        result = index_queries.discover(
            connection,
            query_text="shared owner",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=None,
            limit=1,
        )
    assert result["total"] == 300
    assert len(as_json_dict_list(result.get("candidates"))) == 1
    assert result["truncated"] is True
    assert len(statements) <= 12, "discovery regressed to per-corpus-candidate SQL"


def test_package_qualified_rpc_identity_disambiguates_equal_services(tmp_path: Path) -> None:
    for package in ("alpha", "beta"):
        write_test_file(
            tmp_path,
            f"packages/core/protos/{package}.proto",
            f"""
            syntax = "proto3";
            package {package};
            message Request {{}}
            message Response {{}}
            service DemoService {{
              rpc Ping(Request) returns (Response);
            }}
            """,
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        alpha = index_queries.resolve_selector(connection, "rpc:alpha.DemoService.Ping")
        beta = index_queries.resolve_selector(connection, "rpc:beta.DemoService.Ping")
        short = index_queries.resolve_selector(connection, "rpc:DemoService.Ping")
        contract_edges = connection.execute(
            "SELECT src, dst, kind FROM edge_relations "
            "WHERE src IN (?, ?) AND kind IN ('request_type', 'response_type')",
            (alpha[0], beta[0]),
        ).fetchall()
    assert len(alpha) == len(beta) == 1
    assert alpha != beta
    assert len(short) == 2
    assert len(contract_edges) == 4


def test_package_initializer_relative_imports_keep_package_context(tmp_path: Path) -> None:
    write_test_file(tmp_path, "packages/demo/src/pkg/__init__.py", "parent_symbol = 1\n")
    write_test_file(
        tmp_path,
        "packages/demo/src/pkg/sub/__init__.py",
        "from . import sibling\nfrom .child import Thing\nfrom .. import parent_symbol\n",
    )
    write_test_file(tmp_path, "packages/demo/src/pkg/sub/sibling.py", "value = 1\n")
    write_test_file(tmp_path, "packages/demo/src/pkg/sub/child.py", "class Thing: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        imported = {
            str(row[0])
            for row in connection.execute(
                "SELECT d.qualname FROM edge_relations e "
                "JOIN nodes s ON s.id=e.src JOIN nodes d ON d.id=e.dst "
                "WHERE s.qualname='pkg.sub' AND e.kind='imports'"
            )
        }

    assert {"pkg.sub.sibling", "pkg.sub.child", "pkg.sub.child.Thing"} <= imported


def test_relative_import_above_package_root_creates_no_false_alias(tmp_path: Path) -> None:
    write_test_file(tmp_path, "packages/demo/src/pkg/__init__.py", "from ..ghost import value\n")
    write_test_file(tmp_path, "packages/demo/src/ghost.py", "value = 1\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        row = connection.execute(
            "SELECT count(*) FROM edge_relations e "
            "JOIN nodes s ON s.id=e.src JOIN nodes d ON d.id=e.dst "
            "WHERE s.qualname='pkg' AND e.kind='imports' AND d.qualname LIKE 'ghost%'"
        ).fetchone()

    assert row is not None
    imported = row[0]
    assert imported == 0


def test_removal_graph_rejects_suffixless_import_of_distinct_deleted_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def stable_worktree_fingerprint(_root: Path) -> str:
        return "f" * 64

    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    write_test_file(
        tmp_path,
        "extensions/commerce/src/consumer.py",
        "from legacy.module import value\n",
    )
    write_test_file(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert any(
        item.dimension == "graph" and item.path is not None and item.path.endswith("consumer.py")
        for item in result.findings
    )
    assert result.outcome != "static_absence_proven"
