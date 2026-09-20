"""Resolve authoritative token counts from canonical terminal trace v1 rows."""

from __future__ import annotations

from contextunity.core.narrowing import as_int, as_json_dict, as_str
from contextunity.core.sdk.execution_trace import TERMINAL_TRACE_SCHEMA_V1
from contextunity.core.types import JsonDict

__all__ = [
    "resolve_trace_token_totals",
    "apply_resolved_tokens_to_trace",
    "format_tokens_display",
]


def resolve_trace_token_totals(trace: JsonDict) -> tuple[int, int, int]:
    """Return ``(input_tokens, output_tokens, total_tokens)`` for a trace row."""
    if as_str(trace.get("trace_schema_version")) != TERMINAL_TRACE_SCHEMA_V1:
        raise ValueError("Forge accepts only canonical execution-trace/v1 rows")
    tu = as_json_dict(trace.get("token_usage"))
    inp = as_int(tu.get("input_tokens"))
    out = as_int(tu.get("output_tokens"))
    total = inp + out

    return inp, out, total


def format_tokens_display(inp: int, out: int, total: int) -> tuple[str, str]:
    """Build list-cell display strings ``(primary, detail)``."""
    if total <= 0:
        return "", ""
    primary = f"{total:,}"
    if inp or out:
        detail = f"{inp:,} in / {out:,} out"
    else:
        detail = ""
    return primary, detail


def apply_resolved_tokens_to_trace(trace: JsonDict) -> tuple[int, int, int]:
    """Normalize ``token_usage`` + display fields on ``trace``; return token triple."""
    inp, out, total = resolve_trace_token_totals(trace)
    tu = as_json_dict(trace.get("token_usage"))
    if inp or out:
        tu["input_tokens"] = inp
        tu["output_tokens"] = out
    if total:
        tu["total_tokens"] = total
        trace["token_usage"] = tu
    primary, detail = format_tokens_display(inp, out, total)
    trace["tokens_display"] = primary
    trace["tokens_detail"] = detail
    trace["total_tokens"] = total
    return inp, out, total
