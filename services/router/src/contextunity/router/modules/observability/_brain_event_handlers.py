"""BrainEvent custom event handler mixin for BrainAutoTracer.

Handles platform model registry LLM calls that bypass standard LangChain
callbacks. These come through as ``dispatch_custom_event("brain_event", ...)``.

Event types:
  - ``llm_start`` — Create child LLM span
  - ``llm_end`` — Close LLM span with tokens/cost
  - ``llm_error`` — Mark span as errored
  - ``tool_result`` — Create completed tool span from federated/platform calls
"""

from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING, Any
from uuid import UUID

from contextunity.core import get_contextunit_logger

from contextunity.router.modules.observability.contracts import TracerHost, run_key

logger = get_contextunit_logger(__name__)


class BrainEventMixin:
    """Mixin providing BrainEvent custom event handling.

    Requires the host class to provide:
      - ``self.root_spans``: list of top-level spans
      - ``self._spans``: dict mapping run_id → span
      - ``self._active_custom_spans``: dict mapping node_name → span_id
      - ``self._find_span_by_node(node_name)``: method
    """

    if TYPE_CHECKING:
        from typing import Protocol

        class BrainEventMixinHost(TracerHost, Protocol):
            def _handle_llm_start(
                self, node_name: str | None, data: dict[str, object], run_id: UUID
            ) -> None: ...
            def _handle_llm_end(
                self, node_name: str | None, data: dict[str, object], run_id: UUID
            ) -> None: ...
            def _handle_llm_error(
                self, node_name: str | None, data: dict[str, object], run_id: UUID
            ) -> None: ...
            def _handle_tool_result(
                self, node_name: str | None, data: dict[str, object], run_id: UUID
            ) -> None: ...

    async def on_custom_event(
        self: BrainEventMixinHost,
        name: str,
        data: Any,
        *,
        run_id: UUID,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """Handle BrainEvent custom events from graph node executors."""
        if name != "brain_event":
            return

        event = data.get("event") if isinstance(data, dict) else None
        if event is None:
            return

        event_type = getattr(event, "type", None) or (
            event.get("type") if isinstance(event, dict) else None
        )
        node_name = getattr(event, "node", None) or (
            event.get("node") if isinstance(event, dict) else None
        )
        event_data = getattr(event, "data", {}) or (
            event.get("data", {}) if isinstance(event, dict) else {}
        )

        if not isinstance(event_data, dict):
            return

        payload: dict[str, object] = {str(k): v for k, v in event_data.items()}

        if event_type == "llm_start":
            self._handle_llm_start(node_name, payload, run_id)
        elif event_type == "llm_end":
            self._handle_llm_end(node_name, payload, run_id)
        elif event_type == "llm_error":
            self._handle_llm_error(node_name, payload, run_id)
        elif event_type == "tool_result":
            self._handle_tool_result(node_name, payload, run_id)

    def _handle_llm_start(
        self: TracerHost, node_name: str | None, data: dict[str, object], run_id: UUID
    ) -> None:
        """Create a child LLM span under the active node group."""
        model_val = data.get("model")
        model = str(model_val) if isinstance(model_val, str) else "llm"
        span_id = str(uuid.uuid4())

        span = {
            "id": span_id,
            "is_group": False,
            "tool": model,
            "type": "assistant",
            "status": "ok",
            "start_time": time.monotonic(),
            "args_json": str(data.get("args")) if data.get("args") is not None else "",
            "result_json": "",
            "tokens": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "cost_usd": 0.0,
            "timing_ms": 0,
        }
        prompt_ver = data.get("prompt_version")
        if prompt_ver:
            span["prompt_version"] = str(prompt_ver)
        self._spans[span_id] = span

        # Map to parent: run_id from dispatch_custom_event is the node's chain run_id
        parent = self._spans.get(run_key(run_id))
        if parent and not parent.get("ignore"):
            parent.setdefault("children", []).append(span)
        else:
            # Fallback: find parent by node name
            parent = self._find_span_by_node(node_name) if node_name else None
            if parent:
                parent.setdefault("children", []).append(span)
            else:
                self.root_spans.append(span)

        # Track active span for this node so llm_end can find it
        if node_name:
            self._active_custom_spans[node_name] = span_id

    def _handle_llm_end(
        self: TracerHost, node_name: str | None, data: dict[str, object], run_id: UUID
    ) -> None:
        """Close the active LLM span with timing, tokens, and cost."""
        span_id = self._active_custom_spans.pop(node_name, None) if node_name else None
        if not span_id:
            return

        span = self._spans.get(span_id)
        if not span:
            return

        timing = int((time.monotonic() - span["start_time"]) * 1000)
        span["timing_ms"] = timing
        span["has_result"] = True

        if "result" in data:
            span["result_json"] = str(data["result"])

        # Extract token usage from BrainEvent data
        raw_in = data.get("input_tokens")
        tokens_in = int(raw_in) if isinstance(raw_in, (int, float, str)) else 0
        raw_out = data.get("output_tokens")
        tokens_out = int(raw_out) if isinstance(raw_out, (int, float, str)) else 0
        raw_cost = data.get("total_cost")
        total_cost = float(raw_cost) if isinstance(raw_cost, (int, float, str)) else 0.0
        total_tokens = tokens_in + tokens_out

        span["tokens"] = total_tokens
        span["tokens_in"] = tokens_in
        span["tokens_out"] = tokens_out

        if total_cost:
            span["cost_usd"] = total_cost
        elif total_tokens:
            model_val = data.get("model")
            model_name = str(model_val) if isinstance(model_val, str) else str(span.get("tool", ""))
            if model_name:
                try:
                    from contextunity.router.modules.models.types import UsageStats

                    est = UsageStats(
                        input_tokens=tokens_in,
                        output_tokens=tokens_out,
                        total_tokens=total_tokens,
                    ).estimate_cost(model_name)
                    if est.total_cost:
                        span["cost_usd"] = est.total_cost
                except Exception:
                    pass

        # Bubble up to parent node group
        parent = self._spans.get(run_key(run_id))
        if parent and not parent.get("ignore"):
            parent.setdefault("cumulative_tokens", 0)
            parent["cumulative_tokens"] += total_tokens
            if span.get("cost_usd"):
                parent.setdefault("cumulative_usd", 0.0)
                parent["cumulative_usd"] += span["cost_usd"]

    def _handle_llm_error(
        self: TracerHost, node_name: str | None, data: dict[str, object], run_id: UUID
    ) -> None:
        """Mark the active LLM span as errored."""
        span_id = self._active_custom_spans.pop(node_name, None) if node_name else None
        if not span_id:
            return

        span = self._spans.get(span_id)
        if not span:
            return

        timing = int((time.monotonic() - span["start_time"]) * 1000)
        span["timing_ms"] = timing
        span["status"] = "error"
        span["result_json"] = (
            str(data.get("error")) if data.get("error") is not None else "LLM error"
        )
        span["has_result"] = True

    def _handle_tool_result(
        self: TracerHost, node_name: str | None, data: dict[str, object], run_id: UUID
    ) -> None:
        """Create a completed tool span from a federated/platform tool_result event."""
        tool_binding_val = data.get("tool_binding")
        tool_binding = (
            str(tool_binding_val) if isinstance(tool_binding_val, str) else (node_name or "tool")
        )
        duration_val = data.get("duration_ms")
        duration_ms = int(duration_val) if isinstance(duration_val, (int, float, str)) else 0
        status_val = data.get("status")
        status = str(status_val) if isinstance(status_val, str) else "ok"
        error = data.get("error")
        span_id = str(uuid.uuid4())

        span = {
            "id": span_id,
            "is_group": False,
            "tool": tool_binding,
            "type": "tool_call",
            "status": status,
            "start_time": time.monotonic(),
            "args_json": str(data.get("args", "")) if data.get("args") is not None else "",
            "result_json": str(error)
            if error
            else (str(data.get("result", "")) if data.get("result") is not None else ""),
            "tokens": 0,
            "cost_usd": 0.0,
            "timing_ms": duration_ms,
            "has_result": True,
        }
        self._spans[span_id] = span

        # Map to parent node group
        parent = self._spans.get(run_key(run_id))
        if parent and not parent.get("ignore"):
            parent.setdefault("children", []).append(span)
        else:
            parent = self._find_span_by_node(node_name) if node_name else None
            if parent:
                parent.setdefault("children", []).append(span)
            else:
                self.root_spans.append(span)

        # Bubble up timing
        parent = self._spans.get(run_key(run_id))
        if parent and not parent.get("ignore"):
            parent.setdefault("cumulative_ms", 0)
            parent["cumulative_ms"] += duration_ms
