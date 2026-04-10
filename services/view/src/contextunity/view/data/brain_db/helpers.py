"""Helpers for direct DB reading from Brain schema."""

import json
from contextlib import contextmanager
from typing import Any, Iterator

from django.db import connection

# JSONB columns that Django's cursor returns as raw strings
_JSONB_FIELDS = frozenset(
    {
        "tool_calls",
        "token_usage",
        "security_flags",
        "metadata",
        "struct_data",
    }
)

# ── Cost estimation (USD per 1M tokens, Feb 2026) ──
_COST_TABLE: dict[str, dict[str, float]] = {
    # OpenAI GPT-5 family
    "gpt-5-nano": {"input": 0.05, "output": 0.40},
    "gpt-5-mini": {"input": 0.25, "output": 2.00},
    "gpt-5": {"input": 1.25, "output": 10.00},
    # Anthropic Claude 4.x
    "claude-4.5-haiku": {"input": 1.00, "output": 5.00},
    "claude-4.5-sonnet": {"input": 3.00, "output": 15.00},
    "claude-4.6-sonnet": {"input": 3.00, "output": 15.00},
    # Google Gemini 2.5
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
}


@contextmanager
def get_db_cursor() -> Iterator[Any]:
    """Get DB cursor and bypass RLS to see all tenants/users in the dashboard admin view."""
    with connection.cursor() as cur:
        cur.execute("SELECT set_config('app.current_tenant', '*', false);")
        cur.execute("SELECT set_config('app.current_user', '*', false);")
        yield cur


def _parse_jsonb(d: dict[str, Any]) -> dict[str, Any]:
    """Ensure all JSONB fields are Python objects, not raw JSON strings."""
    for key in _JSONB_FIELDS:
        val = d.get(key)
        if isinstance(val, str):
            try:
                d[key] = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                pass
    return d


def _estimate_cost(model_key: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a trace based on model and token counts."""
    if not model_key or (input_tokens == 0 and output_tokens == 0):
        return 0.0
    # Normalize model key: "openai/gpt-4o" → "gpt-4o"
    model_name = model_key.split("/")[-1] if "/" in model_key else model_key
    rates = _COST_TABLE.get(model_name, {})
    if not rates:
        # Try partial match
        for key, val in _COST_TABLE.items():
            if key in model_name:
                rates = val
                break
    if not rates:
        return 0.0
    cost = (input_tokens / 1_000_000) * rates.get("input", 0) + (
        output_tokens / 1_000_000
    ) * rates.get("output", 0)
    return round(cost, 6)


def _hours_to_interval(time_range: str) -> str | None:
    """Convert time range string to Postgres interval."""
    mapping = {"1h": "1 hour", "6h": "6 hours", "24h": "1 day", "7d": "7 days", "30d": "30 days"}
    return mapping.get(time_range)


def _format_row(row: tuple, columns: list[str]) -> dict[str, Any]:
    """Convert a DB row to dict with JSONB parsing."""
    d = dict(zip(columns, row))
    if "id" in d:
        d["id"] = str(d["id"])
    if d.get("created_at"):
        d["created_at"] = d["created_at"].isoformat()
    _parse_jsonb(d)
    return d
