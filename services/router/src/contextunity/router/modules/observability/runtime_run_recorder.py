"""Brain-trace migration adapter backed by the sole Router run recorder."""

from __future__ import annotations

from typing import override
from uuid import UUID

from langchain_core.messages import BaseMessage

from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder
from contextunity.router.modules.observability.run_recorder_port import (
    AttemptStatus,
)
from contextunity.router.modules.observability.runtime_recorder_port import (
    RuntimeRecorderPortMixin,
)
from contextunity.router.modules.observability.runtime_run_recorder_evidence import (
    RuntimeRunEvidenceMixin,
)


def _span_name(
    spans: dict[str, dict[str, object]],
    run_id: UUID,
    *,
    field: str,
    fallback: str,
) -> str:
    span = spans.get(str(run_id))
    if span is None:
        return fallback
    value = span.get(field)
    return value if isinstance(value, str) and value else fallback


def _span_is_ignored(spans: dict[str, dict[str, object]], run_id: UUID) -> bool:
    span = spans.get(str(run_id))
    return span is None or span.get("ignore") is True


def _bounded_model_totals(
    spans: dict[str, dict[str, object]],
    run_id: UUID,
) -> tuple[int, int, int]:
    span = spans.get(str(run_id))
    if span is None:
        return 0, 0, 0
    input_raw = span.get("tokens_in")
    output_raw = span.get("tokens_out")
    cost_raw = span.get("cost_usd")
    input_tokens = max(0, int(input_raw)) if isinstance(input_raw, (int, float)) else 0
    output_tokens = max(0, int(output_raw)) if isinstance(output_raw, (int, float)) else 0
    cost_micros = (
        max(0, int(float(cost_raw) * 1_000_000)) if isinstance(cost_raw, (int, float)) else 0
    )
    return input_tokens, output_tokens, cost_micros


def _bounded_duration_ms(spans: dict[str, dict[str, object]], run_id: UUID) -> int:
    span = spans.get(str(run_id))
    if span is None:
        return 0
    raw = span.get("timing_ms")
    return max(0, int(raw)) if isinstance(raw, (int, float)) else 0


class RuntimeRunRecorder(RuntimeRunEvidenceMixin, RuntimeRecorderPortMixin, BrainAutoTracer):
    """Sole callback owning bounded evidence and the Brain trace projection."""

    def __init__(self, identity: ExecutionIdentity, correlation: CorrelationContext) -> None:
        super().__init__()
        self._run_recorder = InMemoryRunRecorder(identity, correlation)
        self._recorded_attempts: set[UUID] = set()
        self._recorded_cycles: set[UUID] = set()
        self._initialize_runtime_evidence()

    def _parent_attempt_id(self, parent_run_id: UUID | None) -> UUID | None:
        """Resolve callback parents to the active secured Task-DAG node attempt."""
        from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
            get_active_secured_node_attempt,
            task_dag_lifecycle_enabled,
        )

        if task_dag_lifecycle_enabled():
            return get_active_secured_node_attempt()
        return parent_run_id if parent_run_id in self._recorded_attempts else None

    @override
    async def on_chain_start(
        self,
        serialized: dict[str, object],
        inputs: dict[str, object],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        **kwargs: object,
    ) -> None:
        await super().on_chain_start(
            serialized,
            inputs,
            run_id=run_id,
            parent_run_id=parent_run_id,
            tags=tags,
            **kwargs,
        )
        if _span_is_ignored(self.spans, run_id):
            from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
                get_active_router_chronos,
            )

            if get_active_router_chronos() is None and run_id not in self._recorded_cycles:
                self._run_recorder.record_graph_cycle(cycle_id=run_id)
                self._recorded_cycles.add(run_id)
            return
        from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
            task_dag_lifecycle_enabled,
        )

        if task_dag_lifecycle_enabled():
            return
        self._run_recorder.record_node_start(
            run_id,
            node_name=_span_name(self.spans, run_id, field="node", fallback="chain"),
            parent_attempt_id=self._parent_attempt_id(parent_run_id),
        )
        self._recorded_attempts.add(run_id)

    @override
    async def on_chain_end(
        self,
        outputs: dict[str, object],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        ignored = _span_is_ignored(self.spans, run_id)
        await super().on_chain_end(
            outputs,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
            task_dag_lifecycle_enabled,
        )

        if not ignored and not task_dag_lifecycle_enabled():
            self._run_recorder.record_node_end(
                run_id,
                status="succeeded",
                duration_ms=_bounded_duration_ms(self.spans, run_id),
            )

    @override
    async def on_chain_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        ignored = _span_is_ignored(self.spans, run_id)
        await super().on_chain_error(
            error,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
            task_dag_lifecycle_enabled,
        )

        if not ignored and not task_dag_lifecycle_enabled():
            self._run_recorder.record_node_end(
                run_id,
                status="failed",
                duration_ms=_bounded_duration_ms(self.spans, run_id),
            )

    @override
    async def on_tool_start(
        self,
        serialized: dict[str, object],
        input_str: str,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        await super().on_tool_start(
            serialized,
            input_str,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        self._run_recorder.record_tool_start(
            run_id,
            tool_name=_span_name(self.spans, run_id, field="tool", fallback="tool"),
            parent_attempt_id=self._parent_attempt_id(parent_run_id),
        )
        self._recorded_attempts.add(run_id)

    @override
    async def on_tool_end(
        self,
        output: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        await super().on_tool_end(
            output,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        self._run_recorder.record_tool_end(
            run_id,
            status="succeeded",
            duration_ms=_bounded_duration_ms(self.spans, run_id),
        )

    @override
    async def on_tool_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        await super().on_tool_error(
            error,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        self._run_recorder.record_tool_end(
            run_id,
            status="failed",
            duration_ms=_bounded_duration_ms(self.spans, run_id),
        )

    @override
    async def on_chat_model_start(
        self,
        serialized: dict[str, object],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        await super().on_chat_model_start(
            serialized,
            messages,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        self._record_system_prompt_identity(kwargs)
        self._run_recorder.record_model_start(
            run_id,
            operation_name=_span_name(self.spans, run_id, field="tool", fallback="model"),
            parent_attempt_id=self._parent_attempt_id(parent_run_id),
            guidance_evidence=self._callback_guidance_evidence(kwargs),
        )
        self._recorded_attempts.add(run_id)

    @override
    async def on_llm_start(
        self,
        serialized: dict[str, object],
        prompts: list[str],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        **kwargs: object,
    ) -> None:
        _ = prompts, tags
        self._record_system_prompt_identity(kwargs)
        name_raw = serialized.get("name")
        operation_name = name_raw if isinstance(name_raw, str) and name_raw else "model"
        self._run_recorder.record_model_start(
            run_id,
            operation_name=operation_name,
            parent_attempt_id=self._parent_attempt_id(parent_run_id),
            guidance_evidence=self._callback_guidance_evidence(kwargs),
        )
        self._recorded_attempts.add(run_id)

    async def _record_model_end(
        self,
        response: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None,
        status: AttemptStatus,
        kwargs: dict[str, object],
    ) -> None:
        await super().handle_model_end(
            response,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        input_tokens, output_tokens, cost_micros = _bounded_model_totals(
            self.spans,
            run_id,
        )
        self._run_recorder.record_model_end(
            run_id,
            status=status,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_micros=cost_micros,
            duration_ms=_bounded_duration_ms(self.spans, run_id),
        )

    @override
    async def on_llm_end(
        self,
        response: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        await self._record_model_end(
            response,
            run_id=run_id,
            parent_run_id=parent_run_id,
            status="succeeded",
            kwargs=kwargs,
        )

    async def on_chat_model_end(
        self,
        response: object,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        await self._record_model_end(
            response,
            run_id=run_id,
            parent_run_id=parent_run_id,
            status="succeeded",
            kwargs=kwargs,
        )

    @override
    async def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: object,
    ) -> None:
        await super().on_chat_model_error(
            error,
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
        self._run_recorder.record_model_end(
            run_id,
            status="failed",
            duration_ms=_bounded_duration_ms(self.spans, run_id),
        )

    on_chat_model_error = on_llm_error


__all__ = ["RuntimeRunRecorder"]
