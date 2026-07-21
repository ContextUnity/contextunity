"""LangChain tool lifecycle callbacks for BrainAutoTracer."""

from __future__ import annotations

import time
from uuid import UUID

from contextunity.router.modules.observability.contracts import (
    LangchainCallbackMixinHost,
    SpanDict,
    run_key,
)


class ToolCallbackMixin:
    async def on_tool_start(
        self: LangchainCallbackMixinHost,
        serialized: dict[str, object],
        input_str: str,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        """On tool start."""
        _ = kwargs
        name_raw = serialized.get("name", "tool") if serialized else "tool"
        name = str(name_raw)
        span: SpanDict = {
            "id": run_id,
            "is_group": False,
            "tool": name,
            "type": "tool_call",
            "status": "ok",
            "start_time": time.monotonic(),
            "args_json": str(input_str)[:5000],
            "result_json": "",
            "tokens": 0,
            "cost_usd": 0.0,
            "timing_ms": 0,
        }
        self.spans[run_key(run_id)] = span
        self.get_active_parent_list(parent_run_id).append(span)

    async def on_tool_end(
        self: LangchainCallbackMixinHost,
        output: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        """On tool end."""
        _ = kwargs
        span = self.spans.get(run_key(run_id))
        if not span:
            return

        start_time = span.get("start_time")
        if not isinstance(start_time, (int, float)):
            return
        timing = int((time.monotonic() - start_time) * 1000)
        span["timing_ms"] = timing
        span["result_json"] = str(output)[:10000]
        span["has_result"] = bool(output)

        # Add to parent cumulative
        parent = self.spans.get(run_key(parent_run_id))
        if parent and not parent.get("ignore"):
            _ = parent.setdefault("cumulative_ms", 0)
            parent_cumulative_ms = parent.get("cumulative_ms")
            parent["cumulative_ms"] = (
                int(parent_cumulative_ms) if isinstance(parent_cumulative_ms, (int, float)) else 0
            ) + timing
