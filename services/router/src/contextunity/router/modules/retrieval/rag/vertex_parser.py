"""Vertex AI Search result parser — RAG domain logic.

Converts raw Discovery Engine protobuf results into ``RetrievedDoc``
with source_type heuristics and field enrichment.

Extracted from ``providers/storage/vertex_search.py`` to enforce
the storage ↔ RAG boundary.
"""

from __future__ import annotations

from typing import Literal

from contextunity.core import get_contextunit_logger

from contextunity.router.core.types import coerce_struct_data

from .models import RetrievedDoc

logger = get_contextunit_logger(__name__)


def _proto_to_dict(proto_obj: object) -> object:
    """Convert protobuf object to dict."""
    import importlib

    _json_format = importlib.import_module("google.protobuf.json_format")
    MessageToDict = _json_format.MessageToDict

    if proto_obj is None:
        return None
    from google.protobuf.message import Message

    if isinstance(proto_obj, Message):
        try:
            return MessageToDict(proto_obj, preserving_proto_field_name=True)
        except Exception as e:
            logger.debug("MessageToDict failed, trying fallback conversion: %s", e)
    if hasattr(proto_obj, "items"):
        try:
            items = getattr(proto_obj, "items")() if callable(getattr(proto_obj, "items")) else []
        except Exception:
            items = []
        return {str(k): _proto_to_dict(v) for k, v in items}
    if hasattr(proto_obj, "__iter__") and not isinstance(proto_obj, (str, bytes, dict)):
        try:
            it = list(getattr(proto_obj, "__iter__")())
        except Exception:
            it = []
        return [_proto_to_dict(item) for item in it]
    return proto_obj


def parse_search_result(result: object) -> RetrievedDoc | None:
    """Parse Discovery Engine search result to RetrievedDoc.

    Applies source_type heuristics and enriches domain-specific fields
    (book, video, QA).
    """
    try:
        doc = getattr(result, "document", None)
        if doc is None:
            return None

        derived_obj = _proto_to_dict(getattr(doc, "derived_struct_data", None))
        struct_obj = _proto_to_dict(getattr(doc, "struct_data", None))
        derived_data: dict[str, object] = (
            {str(k): v for k, v in derived_obj.items()} if isinstance(derived_obj, dict) else {}
        )
        struct_data: dict[str, object] = (
            {str(k): v for k, v in struct_obj.items()} if isinstance(struct_obj, dict) else {}
        )
        doc_data: dict[str, object] = {**struct_data, **derived_data}

        def _get_str(k: str) -> str:
            v = doc_data.get(k)
            return str(v) if v is not None else ""

        def _get_int(k: str) -> int | None:
            v = doc_data.get(k)
            if isinstance(v, (int, float)):
                return int(v)
            if isinstance(v, str) and v.isdigit():
                return int(v)
            return None

        def _get_list(k: str) -> list[str]:
            v = doc_data.get(k)
            return [str(x) for x in v] if isinstance(v, list) else []

        content = ""
        ea = doc_data.get("extractive_answers")
        if isinstance(ea, list) and ea and isinstance(ea[0], dict):
            c = dict(ea[0]).get("content")
            content = c if isinstance(c, str) else ""
        else:
            snippets = doc_data.get("snippets")
            if isinstance(snippets, list) and snippets and isinstance(snippets[0], dict):
                s = dict(snippets[0]).get("snippet")
                content = s if isinstance(s, str) else ""

        if not content:
            c = doc_data.get("content")
            t = doc_data.get("text")
            if isinstance(c, str) and c:
                content = c
            elif isinstance(t, str) and t:
                content = t

        st_raw = str(doc_data.get("source_type", ""))
        source_type: Literal["book", "video", "qa", "web", "knowledge", "unknown"] = "unknown"
        for val in ("book", "video", "qa", "web", "knowledge"):
            if st_raw == val:
                source_type = val
                break

        if source_type == "unknown":
            if (
                doc_data.get("book_title")
                or doc_data.get("chapter_title")
                or doc_data.get("page_start") is not None
            ):
                source_type = "book"
            elif (
                doc_data.get("video_id") or doc_data.get("video_url") or doc_data.get("video_name")
            ):
                source_type = "video"
            elif (
                doc_data.get("session_title") or doc_data.get("question") or doc_data.get("answer")
            ):
                source_type = "qa"

        parsed = RetrievedDoc(
            content=content,
            source_type=source_type,
            relevance=float(getattr(result, "relevance_score", 0.0) or 0.0),
        )

        if source_type == "book":
            parsed.book_title = _get_str("book_title")
            parsed.chapter = _get_str("chapter_title") or _get_str("chapter")
            parsed.chapter_number = _get_int("chapter_number")
            parsed.page_start = _get_int("page_start")
            parsed.page_end = _get_int("page_end")
            parsed.keywords = _get_list("keywords")
            quote = _get_str("quote")
            if quote.strip():
                parsed.quote = quote
                parsed.content = quote
        elif source_type == "video":
            parsed.video_id = _get_str("video_id")
            parsed.video_url = _get_str("video_url")
            parsed.title = _get_str("video_name") or _get_str("title")
            parsed.timestamp = _get_str("timestamp")
            parsed.timestamp_seconds = _get_int("timestamp_seconds")
            parsed.keywords = _get_list("keywords")
            quote = _get_str("quote")
            if quote.strip():
                parsed.quote = quote
                parsed.content = quote
        elif source_type == "qa":
            parsed.session_title = _get_str("session_title")
            parsed.question = _get_str("question")
            parsed.answer = _get_str("answer")
            parsed.keywords = _get_list("keywords")

        metadata_val = coerce_struct_data(doc_data) if isinstance(doc_data, dict) else {}
        parsed.metadata = (
            {str(k): v for k, v in metadata_val.items()} if isinstance(metadata_val, dict) else {}
        )
        return parsed
    except Exception:
        return None


__all__ = ["parse_search_result"]
