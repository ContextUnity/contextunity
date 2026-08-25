from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
from pathlib import PurePosixPath

from ..exceptions import LocalEvidenceInvalidArgumentError
from .index_model import metadata
from .index_query_relations import require_json_object as _require_json_object
from .index_types import JsonObject, parse_json_object

MAX_DISCOVERY_TERMS = 32


_DISCOVERY_REASONS = frozenset(
    {
        "exact_identifier",
        "qualified_identifier",
        "all_terms",
        "partial_terms",
        "path_term",
        "production_class",
        "test_class",
    }
)


def discovery_terms(value: str) -> list[str]:
    separated = re.sub(r"(?<=[a-z0-9])(?=[A-Z][a-z])", " ", value).replace("_", " ")
    return list(dict.fromkeys(term.casefold() for term in re.findall(r"[A-Za-z0-9]+", separated)))


def _discovery_filter_digest(
    *,
    query_text: str,
    match_mode: str,
    component: str | None,
    path_prefix: str | None,
    source_class: str | None,
) -> str:
    payload = json.dumps(
        {
            "query_text": query_text,
            "match_mode": match_mode,
            "component": component,
            "path_prefix": path_prefix,
            "source_class": source_class or "any",
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def encode_discovery_cursor(value: JsonObject) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    cursor = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    if len(cursor) > 2048:
        raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")
    return cursor


def decode_discovery_cursor(value: str) -> JsonObject:
    if not value or len(value) > 2048:
        raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        decoded = parse_json_object(raw.decode())
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid") from error
    result = _require_json_object(decoded, field="discovery.cursor")
    common_fields = {"index_fingerprint", "schema_version", "filter_digest"}
    result_fields = set(result)
    if result_fields != common_fields | {"last_order_tuple"} and result_fields != common_fields | {
        "last_node_id"
    }:
        raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")
    fingerprint = result.get("index_fingerprint")
    schema_version = result.get("schema_version")
    filter_digest = result.get("filter_digest")
    if (
        not isinstance(fingerprint, str)
        or re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None
        or not isinstance(schema_version, str)
        or not schema_version
        or len(schema_version) > 32
        or not isinstance(filter_digest, str)
        or re.fullmatch(r"[0-9a-f]{64}", filter_digest) is None
    ):
        raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")
    if "last_order_tuple" in result:
        order = result["last_order_tuple"]
        if not isinstance(order, list) or len(order) != 6:
            raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")
        score, source_rank, exactness_rank, path, line, public_node_id = order
        if (
            not isinstance(score, int)
            or isinstance(score, bool)
            or not isinstance(source_rank, int)
            or isinstance(source_rank, bool)
            or source_rank not in {0, 1}
            or not isinstance(exactness_rank, int)
            or isinstance(exactness_rank, bool)
            or exactness_rank not in {0, 1, 2, 3}
            or not isinstance(path, str)
            or not path
            or not isinstance(line, int)
            or isinstance(line, bool)
            or line < 1
            or not isinstance(public_node_id, str)
            or not public_node_id
        ):
            raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")
    else:
        node_id = result.get("last_node_id")
        if not isinstance(node_id, int) or isinstance(node_id, bool) or node_id < 1:
            raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")
    return result


def _literal_like_prefix(value: str) -> str:
    """Encode a normalized repository prefix for a literal SQLite LIKE match."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"


def validate_discovery_path(value: str | None, *, field: str, maximum: int) -> None:
    if value is None:
        return
    path = PurePosixPath(value)
    if (
        not value
        or len(value) > maximum
        or "\x00" in value
        or "\\" in value
        or path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != value
    ):
        raise LocalEvidenceInvalidArgumentError(f"discovery {field} is invalid")


def discover(
    connection: sqlite3.Connection,
    *,
    query_text: str,
    match_mode: str,
    component: str | None,
    path_prefix: str | None,
    source_class: str | None,
    cursor: str | None,
    limit: int,
) -> JsonObject:
    """Search the closed indexed corpus with pre-rank filters and a bound cursor."""
    if not query_text or len(query_text) > 512 or not discovery_terms(query_text):
        raise LocalEvidenceInvalidArgumentError("discovery query_text is invalid")
    if match_mode not in {"all", "any"}:
        raise LocalEvidenceInvalidArgumentError("discovery match_mode is invalid")
    if source_class not in {None, "any", "production", "test"}:
        raise LocalEvidenceInvalidArgumentError("discovery source_class is invalid")
    if limit < 1 or limit > 100:
        raise LocalEvidenceInvalidArgumentError("discovery limit must be between 1 and 100")
    validate_discovery_path(component, field="component", maximum=256)
    validate_discovery_path(path_prefix, field="path_prefix", maximum=512)
    if cursor is not None and (not cursor or len(cursor) > 2048):
        raise LocalEvidenceInvalidArgumentError("discovery cursor is invalid")

    terms = discovery_terms(query_text)
    if len(terms) > MAX_DISCOVERY_TERMS:
        raise LocalEvidenceInvalidArgumentError("discovery query_text has too many terms")
    normalized_query = " ".join(terms)
    operator = " AND " if match_mode == "all" else " OR "
    fts_query = operator.join(f'"{term}"' for term in terms)
    where = ["node_search MATCH ?"]
    parameters: list[object] = [fts_query]
    if component is not None:
        where.append("(n.path = ? OR n.path LIKE ? ESCAPE '\\')")
        parameters.extend((component, _literal_like_prefix(component)))
    if path_prefix is not None:
        where.append("(n.path = ? OR n.path LIKE ? ESCAPE '\\')")
        parameters.extend((path_prefix, _literal_like_prefix(path_prefix)))
    effective_source_class = source_class or "any"
    if effective_source_class == "production":
        where.append("n.is_test = 0 AND n.generated = 0")
    elif effective_source_class == "test":
        where.append("n.is_test = 1 AND n.generated = 0")
    else:
        where.append("n.generated = 0")

    fingerprint = metadata(connection, "corpus_hash") or ""
    schema_version = metadata(connection, "schema_version") or ""
    filter_digest = _discovery_filter_digest(
        query_text=normalized_query,
        match_mode=match_mode,
        component=component,
        path_prefix=path_prefix,
        source_class=effective_source_class,
    )
    after: tuple[object, ...] | None = None
    after_node_id: int | None = None
    if cursor is not None:
        decoded = decode_discovery_cursor(cursor)
        if (
            decoded.get("index_fingerprint") != fingerprint
            or decoded.get("schema_version") != schema_version
            or decoded.get("filter_digest") != filter_digest
        ):
            raise LocalEvidenceInvalidArgumentError("discovery cursor does not match query")
        raw_order = decoded.get("last_order_tuple")
        if isinstance(raw_order, list):
            after = tuple(raw_order)
        else:
            raw_node_id = decoded.get("last_node_id")
            assert isinstance(raw_node_id, int)
            after_node_id = raw_node_id

    connection.row_factory = sqlite3.Row
    total = int(
        connection.execute(
            "SELECT count(*) FROM node_search JOIN nodes AS n "
            "ON n.node_id = node_search.rowid WHERE " + " AND ".join(where),
            parameters,
        ).fetchone()[0]
    )
    term_match_sql = [
        "EXISTS (SELECT 1 FROM node_search "
        "WHERE node_search.rowid = n.node_id AND node_search MATCH ?)"
        for _ in terms
    ]
    all_terms_sql = " AND ".join(term_match_sql)
    matched_count_sql = " + ".join(f"CASE WHEN {item} THEN 1 ELSE 0 END" for item in term_match_sql)
    score_sql = (
        "CAST(round(bm25(node_search) * 1000000) AS INTEGER) + "
        f"({len(terms)} - ({matched_count_sql})) * 1000000000"
    )
    exactness_sql = (
        "CASE WHEN lower(n.name) = ? THEN 0 WHEN lower(n.qualname) = ? THEN 1 "
        f"WHEN {all_terms_sql} THEN 2 ELSE 3 END"
    )
    ranked_sql = (
        "SELECT n.*, node_search.rowid AS search_rowid, "
        f"{score_sql} AS score_micros, "
        "CASE WHEN n.is_test = 0 THEN 0 ELSE 1 END AS source_rank, "
        f"{exactness_sql} AS exactness_rank "
        "FROM node_search JOIN nodes AS n ON n.node_id = node_search.rowid WHERE "
        + " AND ".join(where)
    )
    ranked_parameters: list[object] = [
        *(f'"{term}"' for term in terms),
        normalized_query,
        normalized_query,
        *(f'"{term}"' for term in terms),
        *parameters,
    ]
    page_sql = "WITH ranked AS (" + ranked_sql + ")"
    if after is not None:
        page_sql += (
            " SELECT * FROM ranked WHERE (score_micros, source_rank, exactness_rank, "
            "path, line, id) "
            "> (?, ?, ?, ?, ?, ?)"
        )
        ranked_parameters.extend(after)
    elif after_node_id is not None:
        page_sql += (
            " , cursor_row AS (SELECT score_micros, source_rank, exactness_rank, path, line, id "
            "FROM ranked WHERE node_id = ?) SELECT ranked.* FROM ranked JOIN cursor_row "
            "WHERE (ranked.score_micros, ranked.source_rank, ranked.exactness_rank, "
            "ranked.path, ranked.line, ranked.id) > (cursor_row.score_micros, "
            "cursor_row.source_rank, "
            "cursor_row.exactness_rank, cursor_row.path, cursor_row.line, cursor_row.id)"
        )
        ranked_parameters.append(after_node_id)
    else:
        page_sql += " SELECT * FROM ranked"
    page_sql += " ORDER BY score_micros, source_rank, exactness_rank, path, line, id LIMIT ?"
    ranked_parameters.append(limit + 1)
    rows = connection.execute(
        page_sql,
        ranked_parameters,
    ).fetchall()
    candidates: list[JsonObject] = []
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    matched_terms_by_rowid: dict[int, set[str]] = {
        int(row["search_rowid"]): set() for row in page_rows
    }
    if page_rows:
        rowids = sorted(matched_terms_by_rowid)
        placeholders = ",".join("?" for _ in rowids)
        for term in terms:
            matched_rowids = connection.execute(
                f"SELECT rowid FROM node_search WHERE rowid IN ({placeholders}) "
                "AND node_search MATCH ?",
                (*rowids, f'"{term}"'),
            ).fetchall()
            for matched_rowid in matched_rowids:
                matched_terms_by_rowid[int(matched_rowid[0])].add(term)
    for row in page_rows:
        name = str(row["name"])
        qualname = str(row["qualname"])
        path = str(row["path"])
        matched_set = matched_terms_by_rowid[int(row["search_rowid"])]
        matched = [term for term in terms if term in matched_set]
        match_reasons: list[str] = []
        folded = normalized_query
        if name.casefold() == folded:
            match_reasons.append("exact_identifier")
        elif qualname.casefold() == folded:
            match_reasons.append("qualified_identifier")
        if len(matched) == len(terms):
            match_reasons.append("all_terms")
        elif matched:
            match_reasons.append("partial_terms")
        if any(term in discovery_terms(path) for term in terms):
            match_reasons.append("path_term")
        item_source_class = "test" if bool(row["is_test"]) else "production"
        match_reasons.append(f"{item_source_class}_class")
        match_reasons = [reason for reason in match_reasons if reason in _DISCOVERY_REASONS]
        exactness_rank = int(row["exactness_rank"])
        score_micros = int(row["score_micros"])
        order = (
            score_micros,
            0 if item_source_class == "production" else 1,
            exactness_rank,
            path,
            int(row["line"]),
            str(row["id"]),
        )
        candidates.append(
            {
                "public_node_id": str(row["id"]),
                "selector": f"{row['kind']}:{qualname}",
                "kind": str(row["kind"]),
                "name": name,
                "qualname": qualname,
                "path": path,
                "line": int(row["line"]),
                "source_class": item_source_class,
                "bm25_score_micros": score_micros,
                "match_reasons": match_reasons,
                "_order": list(order),
                "_cursor_node_id": int(row["node_id"]),
            }
        )

    next_cursor = None
    continuation_cursor = None
    if candidates:
        continuation_cursor = encode_discovery_cursor(
            {
                "index_fingerprint": fingerprint,
                "schema_version": schema_version,
                "filter_digest": filter_digest,
                "last_node_id": candidates[-1]["_cursor_node_id"],
            }
        )
        if has_more:
            next_cursor = continuation_cursor
    for item in candidates:
        item.pop("_order", None)
    incomplete_reasons: list[str] = []
    if int(metadata(connection, "excluded_files") or 0):
        incomplete_reasons.append("excluded_files")
    if int(metadata(connection, "pruned_directories") or 0):
        incomplete_reasons.append("pruned_directories")
    if connection.execute("SELECT 1 FROM errors LIMIT 1").fetchone():
        incomplete_reasons.append("parse_errors")
    if connection.execute("SELECT 1 FROM files WHERE generated = 1 LIMIT 1").fetchone():
        incomplete_reasons.append("generated_excluded")
    return {
        "candidates": candidates,
        "total": total,
        "page_state": "results" if candidates else "exhausted" if cursor else "empty",
        "next_cursor": next_cursor,
        "truncated": has_more,
        "index_fingerprint": fingerprint,
        "corpus_status": "incomplete" if incomplete_reasons else "complete",
        "incomplete_reasons": incomplete_reasons,
        "_continuation_cursor": continuation_cursor,
    }
