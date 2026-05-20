"""Universal automatic LangGraph tracer for contextunity.brain.
This AsyncCallbackHandler builds a hierarchical ''steps'' tree compatible
with the contextunity.view ``nested_steps`` dashboard architecture.
Tracing sources (provider-agnostic):
  • **Tools** — captured via LangChain on_tool_start/end (tools ARE BaseTool).
  • **Token usage** — extracted from node output ``_token_usage`` in
    on_chain_end, populated by ``invoke_model() → acc_tokens()``.
    Works for ANY LLM provider (OpenAI, Anthropic, Vertex, Ollama, etc.).
  • **ChatModel spans** — bonus detail when the provider uses a LangChain
    ChatModel internally.  Not required for correct token accounting.
  • **Custom BrainEvents** — captured via on_custom_event from graph node
    executors (LLM, Federated, Platform) that use the platform model
    registry instead of LangChain ChatModel directly.
"""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from contextunity.core import get_contextunit_logger
from langchain_core.callbacks import AsyncCallbackHandler

from contextunity.router.modules.observability.brain_event_handlers import BrainEventMixin
from contextunity.router.modules.observability.langchain_handlers import LangchainCallbackMixin
from contextunity.router.modules.tools.schemas import ToolCallSummary, TraceStep

logger = get_contextunit_logger(__name__)


class BrainAutoTracer(LangchainCallbackMixin, BrainEventMixin, AsyncCallbackHandler):
    """Automatically records all Langchain/LangGraph execution steps into a hierarchical
    tree structure that maps perfectly to contextunity.view's Graph Journey."""

    def __init__(self) -> None:
        """Initialize the hierarchical span tree and per-node token-usage delta tracker."""
        super().__init__()
        self.root_spans: list[dict[str, Any]] = []  # Top-level spans (usually the outer graph)
        self._spans: dict[str, dict[str, Any]] = {}  # Map run_id -> span dictionary
        # Track cumulative _token_usage from graph state to compute per-node deltas.
        # acc_tokens() accumulates across nodes, so each node's output has the
        # running total — we need the DELTA for per-node display.
        self._last_token_usage: dict[str, int | float] = {}
        # Track active custom event spans (llm_start without llm_end yet).
        # Maps node_name -> span_id for in-flight LLM calls.
        self._active_custom_spans: dict[str, str] = {}

    def get_nested_steps(self) -> list[TraceStep]:
        """Return the fully built hierarchical steps tree."""
        return cast(list[TraceStep], self.root_spans)

    def get_tool_calls_summary(self) -> list[ToolCallSummary]:
        """Return a flat list of executed tool calls for summary."""

        def walk(spans, acc):
            """Walk."""
            for s in spans:
                if s.get("type") == "tool_call" and not s.get("node", "").startswith("__"):
                    acc.append({"tool": s.get("tool", "unknown"), "status": s.get("status", "ok")})
                if s.get("children"):
                    walk(s["children"], acc)

        summary = []
        walk(self.root_spans, summary)
        return summary

    def get_token_usage(self) -> dict[str, float]:
        """Aggregate token usage and cost across all llm spans."""
        input_tokens = 0
        output_tokens = 0
        total_cost = 0.0

        def walk(spans):
            """Walk."""
            nonlocal input_tokens, output_tokens, total_cost
            for s in spans:
                if "tokens_in" in s:
                    input_tokens += s["tokens_in"]
                if "tokens_out" in s:
                    output_tokens += s["tokens_out"]
                if "cost_usd" in s:
                    total_cost += s["cost_usd"]
                if s.get("children"):
                    walk(s["children"])

        walk(self.root_spans)
        return {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_cost": round(total_cost, 8),
        }

    def _get_active_parent_list(self, parent_run_id: UUID | None) -> list[dict[str, Any]]:
        """Resolve the active parent span's children list for nesting."""
        parent_key = str(parent_run_id) if parent_run_id is not None else ""
        if not parent_key or parent_key not in self._spans:
            return self.root_spans
        return self._spans[parent_key].setdefault("children", [])

    def _find_span_by_node(self, node_name: str) -> dict[str, Any] | None:
        """Find an active group span by its node name."""
        for span in reversed(list(self._spans.values())):
            if span.get("node") == node_name and span.get("is_group") and not span.get("ignore"):
                return span
        return None

    # ── Error handlers ──────────────────────────────────────────────

    async def on_tool_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """On tool error."""
        run_key = str(run_id)
        parent_key = str(parent_run_id) if parent_run_id is not None else ""
        span = self._spans.get(run_key)
        if span:
            span["status"] = "error"
            span["result_json"] = str(error)
            span["has_result"] = True
            parent = self._spans.get(parent_key)
            if parent and not parent.get("ignore"):
                parent["status"] = "error"

    async def on_chain_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """On chain error."""
        run_key = str(run_id)
        parent_key = str(parent_run_id) if parent_run_id is not None else ""
        span = self._spans.get(run_key)
        if span and not span.get("ignore"):
            span["status"] = "error"
            parent = self._spans.get(parent_key)
            if parent and not parent.get("ignore"):
                parent["status"] = "error"

    async def on_chat_model_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """On chat model error."""
        run_key = str(run_id)
        parent_key = str(parent_run_id) if parent_run_id is not None else ""
        span = self._spans.get(run_key)
        if span:
            span["status"] = "error"
            span["result_json"] = str(error)
            span["has_result"] = True
            parent = self._spans.get(parent_key)
            if parent and not parent.get("ignore"):
                parent["status"] = "error"
