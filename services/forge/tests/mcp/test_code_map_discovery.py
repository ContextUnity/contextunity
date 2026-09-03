from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.types import JsonDict, is_json_dict
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace.code_map import (
    index_builder,
    index_queries,
)
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue, normalize_json
from contextunity.forge.workspace.contracts import (
    CodeMapDiscoveryCandidate,
    CodeMapDiscoveryResponse,
)
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError


def public_discovery_candidate(candidate: object) -> CodeMapDiscoveryCandidate:
    assert isinstance(candidate, dict)
    return CodeMapDiscoveryCandidate.model_validate(
        {field: candidate[field] for field in CodeMapDiscoveryCandidate.model_fields}
    )


def json_object(value: object) -> JsonObject:
    normalized = normalize_json(value)
    assert isinstance(normalized, dict)
    return normalized


def json_array(value: object) -> list[JsonValue]:
    normalized = normalize_json(value)
    assert isinstance(normalized, list)
    return normalized


def core_json_object(value: object) -> JsonDict:
    assert is_json_dict(value)
    return value


def discover_with_field_override(
    connection: sqlite3.Connection, field: str, value: str | int
) -> JsonObject:
    if field == "limit":
        assert isinstance(value, int) and not isinstance(value, bool)
        return index_queries.discover(
            connection,
            query_text="valid query",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=value,
        )
    assert isinstance(value, str)
    if field == "query_text":
        return index_queries.discover(
            connection,
            query_text=value,
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=10,
        )
    if field == "match_mode":
        return index_queries.discover(
            connection,
            query_text="valid query",
            match_mode=value,
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=10,
        )
    if field == "component":
        return index_queries.discover(
            connection,
            query_text="valid query",
            match_mode="all",
            component=value,
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=10,
        )
    if field == "path_prefix":
        return index_queries.discover(
            connection,
            query_text="valid query",
            match_mode="all",
            component="services/demo",
            path_prefix=value,
            source_class="production",
            cursor=None,
            limit=10,
        )
    if field == "source_class":
        return index_queries.discover(
            connection,
            query_text="valid query",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class=value,
            cursor=None,
            limit=10,
        )
    assert field == "cursor"
    return index_queries.discover(
        connection,
        query_text="valid query",
        match_mode="all",
        component="services/demo",
        path_prefix="services/demo",
        source_class="production",
        cursor=value,
        limit=10,
    )


def discover_response(
    connection: sqlite3.Connection,
    *,
    query_text: str,
    match_mode: Literal["all", "any"],
    component: str | None,
    path_prefix: str | None,
    source_class: Literal["any", "production", "test"] | None,
    cursor: str | None,
    limit: int,
) -> CodeMapDiscoveryResponse:
    result = index_queries.discover(
        connection,
        query_text=query_text,
        match_mode=match_mode,
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
        cursor=cursor,
        limit=limit,
    )
    candidates = result["candidates"]
    assert isinstance(candidates, list)
    return CodeMapDiscoveryResponse.model_validate(
        {
            "candidates": [public_discovery_candidate(candidate) for candidate in candidates],
            **{
                field: result[field]
                for field in CodeMapDiscoveryResponse.model_fields
                if field != "candidates"
            },
        }
    )


def test_discovery_contract_exists_at_facade_and_backend(tmp_path: Path) -> None:
    write_test_file(
        tmp_path,
        "services/demo/lifecycle.py",
        """
        def lifecycle_schema_preflight() -> None:
            return None

        def lifecycle_schema_preflight_worker() -> None:
            return None
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/tests/test_lifecycle.py",
        "def test_lifecycle_schema_preflight() -> None: pass\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        first = discover_response(
            connection,
            query_text="lifecycle schema preflight",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=1,
        )
        assert first.page_state == "results"
        assert first.corpus_status in {"complete", "incomplete"}
        assert len(first.candidates) == 1
        assert first.candidates[0].source_class == "production"
        assert first.candidates[0].match_reasons
        assert first.next_cursor
        assert first == discover_response(
            connection,
            query_text="lifecycle schema preflight",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=1,
        )
        cursor_variations: tuple[
            tuple[Literal["all", "any"], str, str, Literal["any", "production", "test"]], ...
        ] = (
            ("any", "services/demo", "services/demo", "production"),
            ("all", "services/other", "services/demo", "production"),
            ("all", "services/demo", "services/other", "production"),
            ("all", "services/demo", "services/demo", "any"),
        )
        for match_mode, component, path_prefix, source_class in cursor_variations:
            with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
                discover_response(
                    connection,
                    query_text="lifecycle schema preflight",
                    match_mode=match_mode,
                    component=component,
                    path_prefix=path_prefix,
                    source_class=source_class,
                    cursor=first.next_cursor,
                    limit=1,
                )
        fingerprint = connection.execute(
            "SELECT value FROM metadata WHERE key='corpus_hash'"
        ).fetchone()[0]
        connection.execute("UPDATE metadata SET value=? WHERE key='corpus_hash'", ("0" * 64,))
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
            discover_response(
                connection,
                query_text="lifecycle schema preflight",
                match_mode="all",
                component="services/demo",
                path_prefix="services/demo",
                source_class="production",
                cursor=first.next_cursor,
                limit=1,
            )

        connection.execute("UPDATE metadata SET value=? WHERE key='corpus_hash'", (fingerprint,))
        schema_version = connection.execute(
            "SELECT value FROM metadata WHERE key='schema_version'"
        ).fetchone()[0]
        connection.execute("UPDATE metadata SET value='999' WHERE key='schema_version'")
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
            discover_response(
                connection,
                query_text="lifecycle schema preflight",
                match_mode="all",
                component="services/demo",
                path_prefix="services/demo",
                source_class="production",
                cursor=first.next_cursor,
                limit=1,
            )
        connection.execute(
            "UPDATE metadata SET value=? WHERE key='schema_version'", (schema_version,)
        )
        second = discover_response(
            connection,
            query_text="lifecycle schema preflight",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=first.next_cursor,
            limit=1,
        )
        assert second.candidates != first.candidates
        assert second.truncated is False
        assert second.next_cursor is None
        empty = discover_response(
            connection,
            query_text="term-that-does-not-exist",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="any",
            cursor=None,
            limit=10,
        )
        assert empty.page_state == "empty"
        assert empty.candidates == []
        any_terms = discover_response(
            connection,
            query_text="lifecycle absentterm",
            match_mode="any",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=10,
        )
        all_terms = discover_response(
            connection,
            query_text="lifecycle absentterm",
            match_mode="all",
            component="services/demo",
            path_prefix="services/demo",
            source_class="production",
            cursor=None,
            limit=10,
        )
        assert any_terms.total > 0
        assert all_terms.page_state == "empty"
        assert all(
            item.path.startswith("services/demo/") and item.source_class == "production"
            for item in any_terms.candidates
        )
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
            discover_response(
                connection,
                query_text="different query",
                match_mode="all",
                component="services/demo",
                path_prefix="services/demo",
                source_class="production",
                cursor=first.next_cursor,
                limit=1,
            )


def test_discovery_terms_are_deduplicated_and_have_a_closed_capacity(tmp_path: Path) -> None:
    write_test_file(tmp_path, "services/demo/owner.py", "def owner() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    unique_query = " ".join(f"term{index}" for index in range(index_queries.MAX_DISCOVERY_TERMS))
    duplicate_term_query = unique_query + " TERM0 term0"
    over_capacity_query = unique_query + f" term{index_queries.MAX_DISCOVERY_TERMS}"

    with sqlite3.connect(database) as connection:
        accepted = discover_response(
            connection,
            query_text=duplicate_term_query,
            match_mode="all",
            component=None,
            path_prefix=None,
            source_class="any",
            cursor=None,
            limit=1,
        )
        assert accepted.page_state == "empty"
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="too many terms"):
            discover_response(
                connection,
                query_text=over_capacity_query,
                match_mode="all",
                component=None,
                path_prefix=None,
                source_class="any",
                cursor=None,
                limit=1,
            )


def test_discovery_deep_path_cursor_stays_publicly_bounded_and_pages(tmp_path: Path) -> None:
    deep_directory = "/".join("nested" + str(index) + "x" * 100 for index in range(20))
    for suffix in ("first", "second"):
        write_test_file(
            tmp_path,
            f"services/demo/{deep_directory}/{suffix}.py",
            f"def deep_cursor_owner_{suffix}() -> None: pass\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        first = index_queries.discover(
            connection,
            query_text="deep cursor owner",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=None,
            limit=1,
        )
        assert isinstance(first["next_cursor"], str)
        assert len(first["next_cursor"]) <= 2048
        second = index_queries.discover(
            connection,
            query_text="deep cursor owner",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=first["next_cursor"],
            limit=1,
        )

    assert first["candidates"] != second["candidates"]
    assert second["page_state"] == "results"


def test_discovery_cursor_accepts_equivalent_normalized_query(tmp_path: Path) -> None:
    write_test_file(tmp_path, "services/demo/a.py", "def foo_bar_related() -> None: pass\n")
    write_test_file(tmp_path, "services/demo/z.py", "def foo_bar() -> None: pass\n")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        snake_first = discover_response(
            connection,
            query_text="foo_bar",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=None,
            limit=1,
        )
        normalized_first = discover_response(
            connection,
            query_text="foo bar",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=None,
            limit=1,
        )
        snake_continuation = discover_response(
            connection,
            query_text="foo bar",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=snake_first.next_cursor,
            limit=1,
        )
        normalized_continuation = discover_response(
            connection,
            query_text="foo bar",
            match_mode="all",
            component="services/demo",
            path_prefix=None,
            source_class="production",
            cursor=normalized_first.next_cursor,
            limit=1,
        )

    assert snake_first.candidates == normalized_first.candidates
    assert snake_continuation.candidates == normalized_continuation.candidates
    assert [item.path for item in snake_first.candidates] == ["services/demo/a.py"]
    assert [item.path for item in snake_continuation.candidates] == ["services/demo/z.py"]


@pytest.mark.parametrize(
    ("position", "invalid"),
    [
        (0, None),
        (0, True),
        (1, 2),
        (2, 4),
        (3, {}),
        (3, ""),
        (4, 0),
        (5, []),
        (5, ""),
    ],
)
def test_discovery_cursor_rejects_every_invalid_order_field_type(
    position: int,
    invalid: JsonValue,
) -> None:
    order: list[JsonValue] = [1, 0, 2, "services/demo.py", 7, "function:demo"]
    order[position] = invalid
    payload: JsonObject = {
        "index_fingerprint": "a" * 64,
        "schema_version": "5",
        "filter_digest": "b" * 64,
        "last_order_tuple": order,
    }
    cursor = index_queries.encode_discovery_cursor(payload)
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
        index_queries.decode_discovery_cursor(cursor)


@pytest.mark.parametrize(
    "mutation",
    [
        {"index_fingerprint": "A" * 64},
        {"index_fingerprint": "a" * 63},
        {"schema_version": 5},
        {"schema_version": ""},
        {"filter_digest": "z" * 64},
        {"extra": "field"},
    ],
)
def test_discovery_cursor_rejects_invalid_envelope(mutation: JsonObject) -> None:
    payload: JsonObject = {
        "index_fingerprint": "a" * 64,
        "schema_version": "5",
        "filter_digest": "b" * 64,
        "last_order_tuple": [1, 0, 2, "services/demo.py", 7, "function:demo"],
    }
    payload.update(mutation)
    cursor = index_queries.encode_discovery_cursor(payload)
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="cursor"):
        index_queries.decode_discovery_cursor(cursor)


@pytest.mark.parametrize("value", ["services\\demo", "services//demo", "services/./demo"])
def test_discovery_rejects_noncanonical_repository_prefix(value: str) -> None:
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="component"):
        index_queries.validate_discovery_path(value, field="component", maximum=256)


@pytest.mark.parametrize("literal", ["percent%", "under_score"])
def test_discovery_path_filters_are_literal_not_sql_patterns(
    tmp_path: Path,
    literal: str,
) -> None:
    sibling = "percentX" if literal == "percent%" else "underXscore"
    for component in (literal, sibling):
        write_test_file(
            tmp_path,
            f"services/{component}/owner.py",
            "def shared_literal_owner() -> None: pass\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        for field in ("component", "path_prefix"):
            if field == "component":
                result = index_queries.discover(
                    connection,
                    query_text="shared literal owner",
                    match_mode="all",
                    component=f"services/{literal}",
                    path_prefix=None,
                    source_class="production",
                    cursor=None,
                    limit=10,
                )
            else:
                result = index_queries.discover(
                    connection,
                    query_text="shared literal owner",
                    match_mode="all",
                    component=None,
                    path_prefix=f"services/{literal}",
                    source_class="production",
                    cursor=None,
                    limit=10,
                )
            candidates = [json_object(item) for item in json_array(result["candidates"])]
            assert {str(item["path"]) for item in candidates} == {f"services/{literal}/owner.py"}


@pytest.mark.parametrize(
    ("query_text", "production_path", "production_symbol"),
    [
        (
            "PostgreSQL lifecycle schema preflight content hash RLS",
            "services/brain/src/lifecycle_schema.py",
            "postgresql_lifecycle_schema_preflight_content_hash_rls",
        ),
        (
            "documentation delete empty source jobs",
            "services/forge/src/documentation_jobs.py",
            "documentation_delete_empty_source_jobs",
        ),
        (
            "worker credential isolation brain token",
            "services/worker/src/credential_isolation.py",
            "worker_credential_isolation_brain_token",
        ),
    ],
)
def test_discovery_issue_prose_has_closed_reasons_and_frozen_total_order(
    tmp_path: Path,
    query_text: str,
    production_path: str,
    production_symbol: str,
) -> None:
    write_test_file(tmp_path, production_path, f"def {production_symbol}() -> None: pass\n")
    write_test_file(
        tmp_path,
        f"tests/test_{Path(production_path).stem}.py",
        f"def test_{production_symbol}() -> None: pass\n",
    )
    write_test_file(
        tmp_path,
        "shared/generic.py",
        "def lifecycle_documentation_worker_brain() -> None: pass\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        result = discover_response(
            connection,
            query_text=query_text,
            match_mode="any",
            component=None,
            path_prefix=None,
            source_class=None,
            cursor=None,
            limit=20,
        )

    allowed_reasons = {
        "exact_identifier",
        "qualified_identifier",
        "all_terms",
        "partial_terms",
        "path_term",
        "production_class",
        "test_class",
    }
    candidates = result.candidates
    assert candidates and candidates[0].path == production_path
    assert "all_terms" in candidates[0].match_reasons
    assert "production_class" in candidates[0].match_reasons
    assert all(
        set(candidate.match_reasons) <= allowed_reasons and len(candidate.match_reasons) <= 8
        for candidate in candidates
    )

    def frozen_order(candidate: CodeMapDiscoveryCandidate) -> tuple[int | str, ...]:
        reasons = set(candidate.match_reasons)
        production_rank = 0 if candidate.source_class == "production" else 1
        exactness_rank = (
            0
            if "exact_identifier" in reasons
            else 1
            if "qualified_identifier" in reasons
            else 2
            if "all_terms" in reasons
            else 3
        )
        return (
            candidate.bm25_score_micros,
            production_rank,
            exactness_rank,
            candidate.path,
            candidate.line,
            candidate.public_node_id,
        )

    assert candidates == sorted(candidates, key=frozen_order)


@pytest.mark.parametrize(
    ("override", "value"),
    [
        ("query_text", ""),
        ("query_text", "x" * 513),
        ("component", ""),
        ("component", "x" * 257),
        ("path_prefix", ""),
        ("path_prefix", "x" * 513),
        ("cursor", "x" * 2049),
        ("limit", 0),
        ("limit", 101),
        ("match_mode", "xor"),
        ("source_class", "generated"),
        ("path_prefix", "/absolute/path"),
        ("path_prefix", "services/../escape"),
    ],
    ids=[
        "query-empty",
        "query-over-max",
        "component-empty",
        "component-over-max",
        "path-empty",
        "path-over-max",
        "cursor-over-max",
        "limit-below-min",
        "limit-over-max",
        "match-mode-invalid",
        "source-class-invalid",
        "path-absolute",
        "path-escape",
    ],
)
def test_discovery_backend_rejects_every_out_of_bound_field(
    override: str,
    value: str | int,
) -> None:
    with sqlite3.connect(":memory:") as connection:
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        with pytest.raises(LocalEvidenceInvalidArgumentError):
            discover_with_field_override(connection, override, value)
    if override == "query_text":
        assert isinstance(value, str)
        if len(value) > 512:
            assert statements == []


def test_runtime_profile_excludes_structural_and_test_edges_from_traversal_and_degree(
    tmp_path: Path,
) -> None:
    write_test_file(
        tmp_path,
        "services/demo/runtime.py",
        """
        def target() -> None:
            return None

        def caller() -> None:
            target()
        """,
    )
    write_test_file(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        """
        from services.demo.runtime import target

        def test_target() -> None:
            target()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        runtime = json_object(
            index_queries.neighbors(
                connection,
                "function:target",
                direction="both",
                depth=2,
                limit=20,
                profile="runtime",
            )
        )

    edges = [json_object(edge) for edge in json_array(runtime["edges"])]
    edge_kinds = {str(edge["kind"]) for edge in edges}
    assert edge_kinds <= {"calls", "calls_rpc", "handles", "imports", "references"}
    assert not edge_kinds & {"contains", "defines", "owns", "tests"}
    assert runtime["hub_degree"] == len(edges)


def test_clean_current_checkout_code_map_stays_within_storage_budget(tmp_path: Path) -> None:
    from contextunity.forge.workspace.code_map import index_cache

    repository = Path(__file__).resolve().parents[4]
    database = tmp_path / "current-checkout-code-map.sqlite"
    index_builder.build(repository, database, force=True)
    with sqlite3.connect(database) as connection:
        logical_relations = int(connection.execute("SELECT count(*) FROM edges").fetchone()[0])
        raw_occurrences = int(
            connection.execute("SELECT coalesce(sum(occurrence_count), 0) FROM edges").fetchone()[0]
        )
        edge_classes = {
            str(kind): int(count)
            for kind, count in connection.execute(
                "SELECT kind, count(*) FROM edges GROUP BY kind ORDER BY kind"
            )
        }
    database_bytes = database.stat().st_size
    assert database_bytes <= index_cache.MAX_DATABASE_BYTES, {
        "logical_relations": logical_relations,
        "raw_occurrences": raw_occurrences,
        "edge_classes": edge_classes,
        "database_bytes": database_bytes,
    }
    assert raw_occurrences >= logical_relations
