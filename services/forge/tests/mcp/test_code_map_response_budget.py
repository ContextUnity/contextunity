from __future__ import annotations

import json

import pytest
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.forge.workspace.code_map import index_queries
from contextunity.forge.workspace.code_map.index_types import JsonObject, normalize_json
from contextunity.forge.workspace.code_map_response import budget_code_map_result
from contextunity.forge.workspace.contracts import CodeMapDiscoveryResponse
from contextunity.forge.workspace.exceptions import LocalEvidenceInvariantError


def _json_object(value: object) -> JsonObject:
    normalized = normalize_json(value)
    assert isinstance(normalized, dict)
    return normalized


def _json_dict(value: object) -> JsonDict:
    assert is_json_dict(value)
    return value


def test_discovery_budget_prunes_only_complete_candidate_tails() -> None:
    candidates = [
        _json_object(
            {
                "public_node_id": f"symbol:{index}",
                "kind": "function",
                "name": f"huge_{index}",
                "line": index + 1,
                "source_class": "production",
                "bm25_score_micros": index,
                "match_reasons": ["all_terms"],
                "selector": "function:" + "x" * 500,
                "qualname": "demo." + "q" * 500,
                "path": "services/demo/" + "p" * 480 + ".py",
            }
        )
        for index in range(100)
    ]
    with pytest.raises(LocalEvidenceInvariantError, match="continuation cursor"):
        budget_code_map_result(
            _json_dict(
                {
                    "candidates": json.loads(json.dumps(candidates)),
                    "total": 100,
                    "page_state": "results",
                    "next_cursor": "malformed",
                    "truncated": False,
                    "index_fingerprint": "f" * 64,
                    "corpus_status": "complete",
                    "incomplete_reasons": [],
                }
            ),
            item_limit=100,
        )
    result = budget_code_map_result(
        _json_dict(
            {
                "candidates": candidates,
                "total": 100,
                "page_state": "results",
                "next_cursor": index_queries.encode_discovery_cursor(
                    {
                        "index_fingerprint": "f" * 64,
                        "schema_version": "5",
                        "filter_digest": "e" * 64,
                        "last_order_tuple": [99, 0, 2, "services/demo/99.py", 100, "symbol:99"],
                    }
                ),
                "truncated": False,
                "index_fingerprint": "f" * 64,
                "corpus_status": "complete",
                "incomplete_reasons": [],
            }
        ),
        item_limit=100,
    )

    bounded = CodeMapDiscoveryResponse.model_validate(result)
    assert bounded.truncated is True
    assert bounded.corpus_status == "complete"
    assert bounded.incomplete_reasons == []
    assert bounded.next_cursor != "cursor-99"
    candidate_fields = {
        "public_node_id",
        "selector",
        "kind",
        "name",
        "qualname",
        "path",
        "line",
        "source_class",
        "bm25_score_micros",
        "match_reasons",
    }
    assert all(set(candidate.model_dump()) == candidate_fields for candidate in bounded.candidates)
    assert bounded.next_cursor is not None
    decoded = index_queries.decode_discovery_cursor(bounded.next_cursor)
    last_order_tuple = decoded["last_order_tuple"]
    assert isinstance(last_order_tuple, list)
    last = bounded.candidates[-1]
    assert tuple(last_order_tuple) == (
        last.bm25_score_micros,
        0,
        2,
        last.path,
        last.line,
        last.public_node_id,
    )
    assert decoded["index_fingerprint"] == bounded.index_fingerprint


def test_discovery_budget_can_page_a_large_terminal_backend_page() -> None:
    cursor_payload: JsonObject = {
        "index_fingerprint": "f" * 64,
        "schema_version": "5",
        "filter_digest": "e" * 64,
        "last_order_tuple": [99, 0, 2, "services/demo/99.py", 100, "symbol:99"],
    }
    cursor = index_queries.encode_discovery_cursor(cursor_payload)
    candidates: list[JsonObject] = [
        _json_object(
            {
                "public_node_id": f"symbol:{index}",
                "selector": "function:" + "x" * 500,
                "kind": "function",
                "name": f"huge_{index}",
                "qualname": "demo." + "q" * 500,
                "path": "services/demo/" + "p" * 480 + f"_{index}.py",
                "line": index + 1,
                "source_class": "production",
                "bm25_score_micros": index,
                "match_reasons": ["all_terms"],
            }
        )
        for index in range(100)
    ]
    result = budget_code_map_result(
        _json_dict(
            {
                "candidates": candidates,
                "total": 100,
                "page_state": "results",
                "next_cursor": None,
                "truncated": False,
                "index_fingerprint": "f" * 64,
                "corpus_status": "complete",
                "incomplete_reasons": [],
                "_continuation_cursor": cursor,
            }
        ),
        item_limit=100,
    )
    bounded = CodeMapDiscoveryResponse.model_validate(result)
    assert bounded.truncated is True
    assert isinstance(bounded.next_cursor, str)
    assert "_continuation_cursor" not in result


def test_byte_budget_marks_doctor_source_paths_truncated_without_changing_count() -> None:
    """Doctor metadata remains truthful when byte budgeting removes source paths."""
    paths = [f"services/demo/{index}-{'x' * 6_000}.py" for index in range(100)]

    result = budget_code_map_result(
        _json_dict(
            {
                "changed_source_paths_status": "available",
                "changed_source_paths": paths,
                "changed_source_path_count": len(paths),
                "changed_source_paths_truncated": False,
            }
        ),
        item_limit=len(paths),
    )

    assert result["changed_source_path_count"] == len(paths)
    returned_paths = result["changed_source_paths"]
    assert isinstance(returned_paths, list)
    assert len(returned_paths) < len(paths)
    assert result["changed_source_paths_truncated"] is True
