"""Cost estimation helpers for trace token usage (ported from view helpers)."""

from __future__ import annotations

from contextunity.core.narrowing import as_int, as_str
from contextunity.core.types import JsonDict

__all__ = ["_COST_TABLE", "estimate_cost", "estimate_trace_cost"]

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


def estimate_cost(model_key: str, input_tokens: int, output_tokens: int) -> float:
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


def estimate_trace_cost(trace: JsonDict) -> float:
    """Estimate USD cost for a single trace."""
    from contextunity.core.narrowing import as_json_dict

    tu = as_json_dict(trace.get("token_usage"))
    meta = as_json_dict(trace.get("metadata"))
    model_key = as_str(meta.get("model_key"))
    inp = as_int(tu.get("input_tokens"))
    out = as_int(tu.get("output_tokens"))
    total = as_int(tu.get("total_tokens"))
    if not inp and not out and total:
        out = total
    return estimate_cost(model_key, inp, out)
