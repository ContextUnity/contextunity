"""LangChain model lifecycle callbacks for BrainAutoTracer."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from langchain_core.messages import BaseMessage

from contextunity.router.modules.observability.contracts import (
    LangchainCallbackMixinHost,
    SpanDict,
    copy_object_dict,
    run_key,
)
from contextunity.router.modules.observability.langchain_usage import (
    extract_langchain_usage,
)


class ModelCallbackMixin:
    async def on_chat_model_start(
        self: LangchainCallbackMixinHost,
        serialized: dict[str, object],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        """On chat model start."""
        name_raw = serialized.get("name", "llm") if serialized else "llm"
        name = str(name_raw)

        # Product traces retain only a bounded message count. Prompt content is
        # carried by the provider boundary and must not enter Router evidence.
        message_count = sum(len(message_list) for message_list in messages)
        in_str = f"[REDACTED {message_count} MESSAGE(S)]"

        metadata = copy_object_dict(kwargs.get("metadata"))
        invocation_params = copy_object_dict(kwargs.get("invocation_params"))
        prompt_version = None
        prompt_meta = metadata.get("prompt_version")
        if prompt_meta is not None:
            prompt_version = prompt_meta
        if prompt_version is None:
            prompt_inv = invocation_params.get("prompt_version")
            if prompt_inv is not None:
                prompt_version = prompt_inv
        span: SpanDict = {
            "id": run_id,
            "is_group": False,
            "tool": name,
            "type": "assistant",
            "status": "ok",
            "start_time": time.monotonic(),
            "args_json": in_str,
            "result_json": "",
            "tokens": 0,
            "cost_usd": 0.0,
            "timing_ms": 0,
        }
        if prompt_version is not None:
            span["prompt_version"] = prompt_version
        self.spans[run_key(run_id)] = span
        self.get_active_parent_list(parent_run_id).append(span)

    async def handle_model_end(
        self: LangchainCallbackMixinHost,
        response: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        """Shared logic for LLM completion — token extraction, timing, cost.

        Args:
            response: The response payload containing results.
            run_id: Completed model run whose active span is updated.
            parent_run_id: Optional parent span that receives cumulative usage.
            kwargs: Optional invocation parameters used to identify the model
                when estimating cost from token usage.
        """
        span = self.spans.get(run_key(run_id))
        if not span:
            return

        start_time = span.get("start_time")
        if not isinstance(start_time, (int, float)):
            return
        timing = int((time.monotonic() - start_time) * 1000)
        span["timing_ms"] = timing
        # Keep the completion marker without serializing provider output into
        # the graph-native trace. Usage and cost below remain the product
        # accounting authority.
        span["result_json"] = ""
        span["has_result"] = response is not None

        usage = extract_langchain_usage(response)

        total_tokens = int(usage.get("total_tokens", 0))
        span["tokens"] = total_tokens
        span["tokens_in"] = int(usage.get("prompt_tokens", 0))
        span["tokens_out"] = int(usage.get("completion_tokens", 0))

        # ── Cost estimation for ChatModel span ──
        total_cost = usage.get("total_cost")
        if total_cost is not None:
            span["cost_usd"] = total_cost
        elif total_tokens:
            model_name = span.get("tool", "")
            invocation_params = copy_object_dict(kwargs.get("invocation_params"))
            model_inv = invocation_params.get("model")
            actual_model = (
                str(model_inv) if isinstance(model_inv, str) and model_inv else str(model_name)
            )
            if actual_model:
                from contextunity.router.modules.models.types import UsageStats

                est = UsageStats(
                    input_tokens=span["tokens_in"],
                    output_tokens=span["tokens_out"],
                    total_tokens=total_tokens,
                ).estimate_cost(actual_model)
                if est.total_cost:
                    span["cost_usd"] = est.total_cost

        # Bubble up tracking values to parent
        parent = self.spans.get(run_key(parent_run_id))
        if parent and not parent.get("ignore"):
            _ = parent.setdefault("cumulative_ms", 0)
            parent_cumulative_ms = parent.get("cumulative_ms")
            parent["cumulative_ms"] = (
                int(parent_cumulative_ms) if isinstance(parent_cumulative_ms, (int, float)) else 0
            ) + timing
            _ = parent.setdefault("cumulative_tokens", 0)
            parent_cumulative_tokens = parent.get("cumulative_tokens")
            span_tokens = span.get("tokens")
            parent["cumulative_tokens"] = (
                int(parent_cumulative_tokens)
                if isinstance(parent_cumulative_tokens, (int, float))
                else 0
            ) + (int(span_tokens) if isinstance(span_tokens, (int, float)) else 0)
            span_cost = span.get("cost_usd")
            if span_cost:
                _ = parent.setdefault("cumulative_usd", 0.0)
                parent_cumulative_usd = parent.get("cumulative_usd")
                parent["cumulative_usd"] = (
                    float(parent_cumulative_usd)
                    if isinstance(parent_cumulative_usd, (int, float))
                    else 0.0
                ) + (float(span_cost) if isinstance(span_cost, (int, float)) else 0.0)

    async def on_chat_model_end(
        self: LangchainCallbackMixinHost,
        response: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        """On chat model end."""
        await self.handle_model_end(response, run_id=run_id, parent_run_id=parent_run_id, **kwargs)

    async def on_llm_end(
        self: LangchainCallbackMixinHost,
        response: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        """On llm end."""
        await self.handle_model_end(response, run_id=run_id, parent_run_id=parent_run_id, **kwargs)
