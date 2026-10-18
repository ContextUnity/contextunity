"""Cost estimation helpers for trace token usage."""

from __future__ import annotations

from contextunity.core.narrowing import as_int, as_str
from contextunity.core.types import JsonDict

try:
    from contextunity.router.modules.models.pricing import calculate_model_cost
except ImportError:
    calculate_model_cost = None  # type: ignore[assignment]

__all__ = ["estimate_cost", "estimate_trace_cost"]


def estimate_cost(model_key: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a trace based on model and token counts."""
    if not model_key or (input_tokens == 0 and output_tokens == 0):
        return 0.0
    if calculate_model_cost is None:
        return 0.0
    estimate = calculate_model_cost(
        model_key,
        input_tokens,
        output_tokens,
        phase="settlement",
    )
    if estimate is None:
        return 0.0
    return float(estimate.total_cost)


def estimate_trace_cost(trace: JsonDict) -> float:
    """Estimate USD cost for a single trace."""
    from contextunity.core.narrowing import as_json_dict

    tu = as_json_dict(trace.get("token_usage"))
    meta = as_json_dict(trace.get("metadata"))
    cost_micros_raw = tu.get("cost_micros")
    if isinstance(cost_micros_raw, int) and not isinstance(cost_micros_raw, bool):
        if cost_micros_raw >= 0:
            return cost_micros_raw / 1_000_000
    model_key = as_str(meta.get("model_key"))
    inp = as_int(tu.get("input_tokens"))
    out = as_int(tu.get("output_tokens"))
    total = as_int(tu.get("total_tokens"))
    if not inp and not out and total:
        out = total
    return estimate_cost(model_key, inp, out)
