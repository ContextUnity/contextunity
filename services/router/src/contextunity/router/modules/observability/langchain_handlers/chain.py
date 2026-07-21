"""LangChain chain lifecycle callbacks for BrainAutoTracer."""

from __future__ import annotations

import time
from uuid import UUID

from contextunity.core import get_contextunit_logger
from contextunity.core.parsing import json_dumps
from contextunity.core.types import is_object_dict

from contextunity.router.modules.observability.contracts import (
    LangchainCallbackMixinHost,
    SpanDict,
    copy_object_dict,
    run_key,
    span_children,
)

logger = get_contextunit_logger(__name__)


def _int_field(raw: object) -> int:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    return 0


def propagate_chain_tokens_to_assistants(span: SpanDict) -> None:
    """Copy chain node token deltas onto assistant children still at zero."""
    tin = _int_field(span.get("tokens_in"))
    tout = _int_field(span.get("tokens_out"))
    total = tin + tout
    if total <= 0:
        return

    existing_cum = _int_field(span.get("cumulative_tokens"))
    span["cumulative_tokens"] = max(existing_cum, total)

    assistants = [
        child
        for child in span_children(span)
        if not child.get("is_group")
        and child.get("type") in {"assistant", "llm"}
        and _int_field(child.get("tokens_in")) == 0
        and _int_field(child.get("tokens_out")) == 0
    ]
    if len(assistants) == 1:
        child = assistants[0]
        child["tokens_in"] = tin
        child["tokens_out"] = tout
        child["tokens"] = total
        return
    if not assistants:
        return

    remaining_in = tin
    remaining_out = tout
    remaining_total = total
    for idx, child in enumerate(assistants):
        if idx == len(assistants) - 1:
            cin, cout, ct = remaining_in, remaining_out, remaining_total
        else:
            share = 1.0 / len(assistants)
            cin = int(tin * share)
            cout = int(tout * share)
            ct = int(total * share)
            remaining_in -= cin
            remaining_out -= cout
            remaining_total -= ct
        child["tokens_in"] = cin
        child["tokens_out"] = cout
        child["tokens"] = ct


class ChainCallbackMixin:
    last_token_usage: dict[str, int | float]

    def __init__(self) -> None:
        """Initialize per-tracer token delta tracking."""
        self.last_token_usage = {}

    @staticmethod
    def read_token_delta(outputs: object) -> tuple[int, int, float] | None:
        """Read cumulative token usage from ``outputs`` (or its ``update`` envelope).

        Returns ``(input_tokens, output_tokens, total_cost)`` or ``None`` when
        ``_token_usage`` is absent.
        """
        if not is_object_dict(outputs):
            return None
        candidate: object = outputs.get("_token_usage")
        if not is_object_dict(candidate):
            update_obj: object = outputs.get("update")
            if is_object_dict(update_obj):
                candidate = update_obj.get("_token_usage")
        if not is_object_dict(candidate):
            return None
        in_raw = candidate.get("input_tokens")
        out_raw = candidate.get("output_tokens")
        cost_raw = candidate.get("total_cost")
        in_v = int(in_raw) if isinstance(in_raw, (int, float)) else 0
        out_v = int(out_raw) if isinstance(out_raw, (int, float)) else 0
        cost_v = float(cost_raw) if isinstance(cost_raw, (int, float)) else 0.0
        return in_v, out_v, cost_v

    async def on_chain_start(
        self: LangchainCallbackMixinHost,
        serialized: dict[str, object],
        inputs: dict[str, object],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        **kwargs: object,
    ) -> None:
        """On chain start."""
        # LangGraph nodes pass node names in kwargs["name"], serialized is often None
        name_raw = kwargs.get("name")
        name = (
            str(name_raw)
            if name_raw is not None
            else (serialized.get("name") if serialized else None) or "chain"
        )

        metadata = copy_object_dict(kwargs.get("metadata"))
        if "langgraph_node" in metadata:
            name = str(metadata["langgraph_node"])
        elif tags:
            for tag in tags:
                if tag.startswith("graph:node:"):
                    name = tag.split(":")[-1]
                    break

        # We model LangGraph nodes as our visualizer "group" elements
        is_group = True
        step_type = "chain"

        # Small hack: if it's the top level LangGraph, skip creating a ui block
        # but keep track of it so children map to root.
        if name == "LangGraph":
            self.spans[run_key(run_id)] = {"children": self.root_spans, "ignore": True}
            return

        child_spans: list[SpanDict] = []
        span: SpanDict = {
            "id": run_id,
            "is_group": is_group,
            "node": name,
            "type": step_type,
            "status": "ok",
            "start_time": time.monotonic(),
            "args_json": str(inputs)[:10000] if inputs else "",
            "children": child_spans,
            "cumulative_ms": 0,
            "cumulative_usd": 0.0,
            "cumulative_tokens": 0,
            "timing_ms": 0,
            "has_result": False,
        }
        self.spans[run_key(run_id)] = span
        self.get_active_parent_list(parent_run_id).append(span)

    async def on_chain_end(
        self: LangchainCallbackMixinHost,
        outputs: dict[str, object],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        """On chain end."""
        _ = kwargs
        span = self.spans.get(run_key(run_id))
        if not span or span.get("ignore"):
            return

        start_time = span.get("start_time")
        if not isinstance(start_time, (int, float)):
            return
        timing = int((time.monotonic() - start_time) * 1000)
        span["timing_ms"] = timing
        cumulative_ms = span.get("cumulative_ms")
        span["cumulative_ms"] = (
            int(cumulative_ms) if isinstance(cumulative_ms, (int, float)) else 0
        ) + timing
        # Safely convert outputs to string
        try:
            span["result_json"] = (
                json_dumps(outputs, default=str, ensure_ascii=False) if outputs else ""
            )
        except Exception:  # graceful-degrade: JSON dump failure must not break tracing
            span["result_json"] = str(outputs)[:10000] if outputs else ""

        span["has_result"] = bool(outputs)

        # Bubble up cumulative values to parent
        parent = self.spans.get(run_key(parent_run_id))
        if parent and not parent.get("ignore"):
            _ = parent.setdefault("cumulative_ms", 0)
            child_cumulative_ms = span.get("cumulative_ms")
            if isinstance(child_cumulative_ms, (int, float)):
                parent_cumulative_ms = parent.get("cumulative_ms")
                parent["cumulative_ms"] = (
                    int(parent_cumulative_ms)
                    if isinstance(parent_cumulative_ms, (int, float))
                    else 0
                ) + int(child_cumulative_ms)
            _ = parent.setdefault("cumulative_usd", 0.0)
            child_cumulative_usd = span.get("cumulative_usd")
            if isinstance(child_cumulative_usd, (int, float)):
                parent_cumulative_usd = parent.get("cumulative_usd")
                parent["cumulative_usd"] = (
                    float(parent_cumulative_usd)
                    if isinstance(parent_cumulative_usd, (int, float))
                    else 0.0
                ) + float(child_cumulative_usd)
            _ = parent.setdefault("cumulative_tokens", 0)
            child_cumulative_tokens = span.get("cumulative_tokens")
            if isinstance(child_cumulative_tokens, (int, float)):
                parent_cumulative_tokens = parent.get("cumulative_tokens")
                parent["cumulative_tokens"] = (
                    int(parent_cumulative_tokens)
                    if isinstance(parent_cumulative_tokens, (int, float))
                    else 0
                ) + int(child_cumulative_tokens)

        # Per-node token-usage delta. ``acc_tokens()`` accumulates across
        # nodes, so the running total grows monotonically. Compare against
        # ``last_token_usage`` to derive this node's contribution and record it
        # on the span. The running total stays on the tracer for the next end.
        token_delta = self.read_token_delta(outputs)
        if token_delta is not None:
            current_in, current_out, current_cost = token_delta
            last = self.last_token_usage
            last_in_raw = last.get("input_tokens")
            last_out_raw = last.get("output_tokens")
            last_cost_raw = last.get("total_cost")
            last_in = int(last_in_raw) if isinstance(last_in_raw, (int, float)) else 0
            last_out = int(last_out_raw) if isinstance(last_out_raw, (int, float)) else 0
            last_cost = float(last_cost_raw) if isinstance(last_cost_raw, (int, float)) else 0.0
            span["tokens_in"] = max(0, current_in - last_in)
            span["tokens_out"] = max(0, current_out - last_out)
            span["cost_usd"] = max(0.0, current_cost - last_cost)
            self.last_token_usage = {
                "input_tokens": current_in,
                "output_tokens": current_out,
                "total_cost": current_cost,
            }
            propagate_chain_tokens_to_assistants(span)
