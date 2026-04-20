"""Adaptive output formatter — shapes final response based on data types.

Analyzes intermediate_results to determine optimal output format:
- Tabular data → structured table/chart representation
- Text content → markdown with citations
- Mixed → combined format with clear sections

This is the final output shaping step before reflect/end.
"""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from pydantic import BaseModel, Field

logger = get_contextunit_logger(__name__)


class FormatterConfig(BaseModel, frozen=True):
    """Config for the adaptive formatter node."""

    model_config = {"extra": "forbid"}

    default_format: str = Field(
        default="auto",
        pattern=r"^(auto|table|markdown|json)$",
        description="Output format: auto-detect, force table, markdown, or json",
    )
    max_table_rows: int = Field(default=50, ge=1, le=1000)
    include_citations: bool = Field(default=True)
    include_metadata: bool = Field(default=False)


def _detect_format(state: dict[str, Any], config_format: str) -> str:
    """Detect optimal format from intermediate results."""
    if config_format != "auto":
        return config_format

    results = state.get("intermediate_results", {})

    # SQL results are typically tabular
    if results.get("sql_result") or results.get("query_result"):
        return "table"

    # Check if any result looks tabular (list of dicts)
    for _key, val in results.items():
        if isinstance(val, list) and val and isinstance(val[0], dict):
            return "table"

    return "markdown"


def _format_table(data: list[dict], max_rows: int) -> str:
    """Format tabular data as markdown table."""
    if not data:
        return "_No data available._"

    truncated = data[:max_rows]
    headers = list(truncated[0].keys())

    lines = ["| " + " | ".join(str(h) for h in headers) + " |"]
    lines.append("| " + " | ".join("---" for _ in headers) + " |")

    for row in truncated:
        cells = [str(row.get(h, ""))[:100] for h in headers]
        lines.append("| " + " | ".join(cells) + " |")

    if len(data) > max_rows:
        lines.append(f"\n_Showing {max_rows} of {len(data)} rows._")

    return "\n".join(lines)


def _format_citations(sources: list[dict]) -> str:
    """Format source citations."""
    if not sources:
        return ""

    lines = ["\n---\n**Sources:**"]
    for i, src in enumerate(sources[:10], 1):
        title = src.get("title", src.get("id", f"Source {i}"))
        score = src.get("score", "")
        score_str = f" (relevance: {score:.2f})" if isinstance(score, (int, float)) else ""
        lines.append(f"{i}. {title}{score_str}")

    return "\n".join(lines)


def format_output(state: dict[str, Any]) -> dict[str, Any]:
    """Adaptive output formatter — shapes response based on content type.

    Reads from intermediate_results/final_output and produces
    a formatted final_output for the reflect node.
    """
    config = state.get("__manifest_node_config__", {})
    fmt = config.get("default_format", "auto")
    max_rows = config.get("max_table_rows", 50)
    include_citations = config.get("include_citations", True)

    detected = _detect_format(state, fmt)
    results = state.get("intermediate_results", {})
    existing_output = state.get("final_output", {})

    formatted_parts: list[str] = []

    if detected == "table":
        # Find tabular data in results
        for key, val in results.items():
            if isinstance(val, list) and val and isinstance(val[0], dict):
                formatted_parts.append(_format_table(val, max_rows))
                break
        # Fallback: format sql_result
        sql = results.get("sql_result") or results.get("query_result")
        if not formatted_parts and sql:
            if isinstance(sql, list):
                formatted_parts.append(_format_table(sql, max_rows))
            else:
                formatted_parts.append(str(sql))
    else:
        # Markdown: pass through existing content
        content = existing_output.get("content", "")
        if content:
            formatted_parts.append(content)

    # Add citations if available
    if include_citations:
        sources = results.get("sources", results.get("retrieved_documents", []))
        if isinstance(sources, list) and sources:
            formatted_parts.append(_format_citations(sources))

    formatted_content = "\n\n".join(formatted_parts) if formatted_parts else ""

    return {
        "final_output": {
            **existing_output,
            "content": formatted_content or existing_output.get("content", ""),
            "format": detected,
        },
    }


__all__ = ["format_output", "FormatterConfig"]
