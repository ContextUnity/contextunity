"""LangChain compatibility adapter for ``ModelInvocationGateway``.

LangChain callback and message types stop at this adapter.  Router-owned
invocation contracts and future exporter handoffs use closed model-boundary
types instead.
"""

from __future__ import annotations

import asyncio
import math
from typing import Protocol, runtime_checkable
from uuid import UUID

from contextunity.core.types import is_json_dict, is_object_dict, is_object_list
from langchain_core.callbacks.manager import AsyncCallbackManagerForLLMRun
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.runnables.config import RunnableConfig, get_async_callback_manager_for_config

from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_run_recorder,
)

from .invocation_gateway import (
    FallbackProviderAttemptObserver,
    InvocationAttempt,
    ModelInvocationContext,
    ModelInvocationGateway,
    ModelInvocationObserver,
    SafeModelTelemetryRecord,
    ToolBoundModelAdapter,
)
from .provider_usage import langchain_provider_usage_details
from .types import (
    ModelError,
    ModelPart,
    ModelRequest,
    ModelResponse,
    ProviderInfo,
    TextPart,
    UsageStats,
    VisibleToolCall,
)


class LangchainModelInvocationObserver(ModelInvocationObserver, FallbackProviderAttemptObserver):
    """Project one gateway attempt into the existing callback consumer."""

    def __init__(
        self,
        config: RunnableConfig | None,
        *,
        display_name: str,
        trace_messages: list[BaseMessage] | None = None,
    ) -> None:
        self._config = config
        self._display_name = display_name
        # Compatibility-only argument: raw request/tool messages must never be
        # projected into an external callback.
        _ = trace_messages
        self._run_managers: dict[UUID, AsyncCallbackManagerForLLMRun] = {}

    @staticmethod
    def _redacted_messages() -> list[BaseMessage]:
        """Return a constant callback placeholder unrelated to request content."""
        return [HumanMessage(content="[REDACTED]")]

    @staticmethod
    def _invocation_params(attempt: InvocationAttempt) -> dict[str, str] | None:
        if attempt.prompt_version is None:
            return None
        params = {"prompt_version": attempt.prompt_version}
        if attempt.prompt_ref is not None:
            params["prompt_ref"] = attempt.prompt_ref
        return params

    async def on_started(self, attempt: InvocationAttempt, request: ModelRequest) -> None:
        callback_manager = get_async_callback_manager_for_config(self._config or RunnableConfig())
        _ = request
        trace_messages = self._redacted_messages()
        run_managers = await callback_manager.on_chat_model_start(
            serialized={"name": self._display_name},
            messages=[trace_messages],
            invocation_params=self._invocation_params(attempt),
        )
        if run_managers:
            self._run_managers[attempt.attempt_id] = run_managers[0]

    async def on_succeeded(
        self,
        record: SafeModelTelemetryRecord,
        response: ModelResponse,
    ) -> None:
        run_manager = self._run_managers.pop(record.attempt_id, None)
        if run_manager is None:
            return
        is_logical_fallback = record.record_scope == "logical_invocation"
        input_tokens = 0 if is_logical_fallback else record.input_tokens
        output_tokens = 0 if is_logical_fallback else record.output_tokens
        total_tokens = 0 if is_logical_fallback else record.total_tokens
        cost_micros = 0 if is_logical_fallback else record.cost_micros
        usage_metadata = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
        }
        _ = response
        generation = ChatGeneration(
            message=AIMessage(content="[REDACTED]", usage_metadata=usage_metadata),
            text="[REDACTED]",
        )
        llm_output: dict[str, object] = {
            "token_usage": {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": total_tokens,
                "total_cost": cost_micros / 1_000_000,
            },
            "model_name": record.model_name,
        }
        if record.provider_details is not None and not is_logical_fallback:
            llm_output["provider_usage_details"] = {
                "schema_id": record.provider_details.schema_id,
                "values": dict(record.provider_details.values),
            }
        result = LLMResult(
            generations=[[generation]],
            llm_output=llm_output,
        )
        await run_manager.on_llm_end(result)

    async def on_failed(self, record: SafeModelTelemetryRecord) -> None:
        run_manager = self._run_managers.pop(record.attempt_id, None)
        if run_manager is None:
            return
        error: BaseException = (
            asyncio.CancelledError()
            if record.status == "cancelled"
            else RuntimeError("Model invocation failed")
        )
        await run_manager.on_llm_error(error)

    def fallback_provider_attempt_observer(self) -> ModelInvocationObserver:
        """Project fallback child attempts into the same redacted callback boundary."""
        return self


def create_langchain_model_invocation_gateway(
    config: RunnableConfig | None,
    *,
    display_name: str,
    trace_messages: list[BaseMessage] | None = None,
) -> ModelInvocationGateway:
    """Use the sole runtime recorder when active, else retain the callback projection."""
    if get_active_run_recorder() is not None:
        from .runtime_gateway import create_runtime_model_invocation_gateway

        return create_runtime_model_invocation_gateway()
    from .agentic_guidance import create_agentic_guidance_policy

    return ModelInvocationGateway(
        create_agentic_guidance_policy(),
        LangchainModelInvocationObserver(
            config,
            display_name=display_name,
            trace_messages=trace_messages,
        ),
    )


@runtime_checkable
class LangchainToolBoundRunnable(Protocol):
    """Minimal bound LangChain surface retained inside the adapter boundary."""

    async def ainvoke(self, input: list[BaseMessage]) -> BaseMessage:
        """Invoke the bound model with ordered messages."""
        ...


def _provider_info_for_model_key(model_key: str) -> ProviderInfo:
    provider, separator, model_name = model_key.partition("/")
    if not separator or not provider or not model_name:
        raise ModelError("Tool-bound model identity is invalid", provider_info=None)
    return ProviderInfo(
        provider=provider,
        model_name=model_name,
        model_key=model_key,
    )


def _usage_from_message(message: BaseMessage, *, provider: str = "unknown") -> UsageStats | None:
    if not isinstance(message, AIMessage):
        raise ModelError("Tool-bound model response is invalid", provider_info=None)
    usage_metadata = message.usage_metadata
    if usage_metadata is None:
        return None

    def optional_token_count(value: object) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ModelError("Tool-bound model usage is invalid", provider_info=None)
        return value

    input_tokens = optional_token_count(usage_metadata.get("input_tokens"))
    output_tokens = optional_token_count(usage_metadata.get("output_tokens"))
    total_tokens = optional_token_count(usage_metadata.get("total_tokens"))
    if input_tokens is None and output_tokens is None and total_tokens is None:
        return None
    if input_tokens is None or output_tokens is None:
        raise ModelError("Tool-bound model usage is invalid", provider_info=None)
    total = input_tokens + output_tokens
    if total_tokens is not None and total_tokens != total:
        raise ModelError("Tool-bound model usage is invalid", provider_info=None)
    response_metadata: object = getattr(message, "response_metadata", {})
    total_cost: float | None = None
    if not is_object_dict(response_metadata):
        raise ModelError("Tool-bound model usage is invalid", provider_info=None)
    raw_cost = response_metadata.get("total_cost")
    if raw_cost is not None:
        if (
            isinstance(raw_cost, bool)
            or not isinstance(raw_cost, (int, float))
            or raw_cost < 0
            or not math.isfinite(float(raw_cost))
        ):
            raise ModelError("Tool-bound model usage is invalid", provider_info=None)
        total_cost = float(raw_cost)
    try:
        provider_details = langchain_provider_usage_details(
            provider=provider,
            usage_metadata=usage_metadata,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    except ValueError as exc:
        raise ModelError("Tool-bound model usage is invalid", provider_info=None) from exc
    return UsageStats(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total,
        total_cost=total_cost,
        provider_details=provider_details,
    )


_MAX_MESSAGE_PAYLOAD_DEPTH = 32
_MAX_MESSAGE_TEXT_VALUES = 4096
_STRUCTURAL_MESSAGE_FIELDS = frozenset({"id", "type"})


def _collect_message_texts(
    value: object,
    *,
    depth: int,
    texts: list[str],
    structural_texts: list[str],
    text_count: list[int],
) -> None:
    """Collect bounded payload text while deferring structural values."""
    if depth > _MAX_MESSAGE_PAYLOAD_DEPTH:
        raise ValueError("tool-bound message exceeds guidance scan bounds")
    if isinstance(value, str):
        if text_count[0] >= _MAX_MESSAGE_TEXT_VALUES:
            raise ValueError("tool-bound message exceeds guidance scan bounds")
        text_count[0] += 1
        texts.append(value)
        return
    if is_object_dict(value):
        for key, nested in value.items():
            target = structural_texts if key in _STRUCTURAL_MESSAGE_FIELDS else texts
            _collect_message_texts(
                nested,
                depth=depth + 1,
                texts=target,
                structural_texts=structural_texts,
                text_count=text_count,
            )
        return
    if is_object_list(value):
        for nested in value:
            _collect_message_texts(
                nested,
                depth=depth + 1,
                texts=texts,
                structural_texts=structural_texts,
                text_count=text_count,
            )


class _ToolBoundVisibleCallValidationError(ModelError):
    """Internal signal preserving a visible message for caller-side correction."""


class LangchainToolBoundInvocationAdapter(ToolBoundModelAdapter):
    """Convert one bound LangChain call into a typed Router model response."""

    def __init__(
        self,
        bound_model: LangchainToolBoundRunnable,
        messages: list[BaseMessage],
        *,
        model_key: str,
    ) -> None:
        self._bound_model = bound_model
        self._messages = messages
        self._provider_info = _provider_info_for_model_key(model_key)
        self._response_message: BaseMessage | None = None

    @property
    def model_key(self) -> str:
        return self._provider_info.model_key

    @property
    def provider_info(self) -> ProviderInfo:
        return self._provider_info

    @property
    def response_message(self) -> BaseMessage:
        if self._response_message is None:
            raise ModelError("Tool-bound model did not return a response", provider_info=None)
        return self._response_message

    def input_texts(self) -> tuple[str, ...]:
        """Expose bounded text from content, metadata, and tool-call payloads."""
        texts: list[str] = []
        structural_texts: list[str] = []
        text_count = [0]
        for message in self._messages:
            # LangChain's tool-call dictionaries are intentionally open. Its
            # JSON projection removes SDK objects before strict recursive narrowing.
            payload: object = message.model_dump(mode="json", serialize_as_any=True)
            _collect_message_texts(
                payload,
                depth=0,
                texts=texts,
                structural_texts=structural_texts,
                text_count=text_count,
            )
        return tuple((*texts, *structural_texts))

    def input_policy_keys(self) -> tuple[str, ...]:
        """Expose bounded message metadata keys without forwarding their values."""
        keys: list[str] = []
        for message in self._messages:
            additional_kwargs: object = getattr(message, "additional_kwargs", None)
            if is_object_dict(additional_kwargs):
                keys.extend(additional_kwargs)
        return tuple(keys)

    def capture_request(self, *, guidance: str | None) -> ModelRequest:
        """Mirror the exact visible message order sent to the bound provider."""
        messages = self._messages
        if guidance is not None:
            messages = [SystemMessage(content=guidance), *messages]
        parts: list[ModelPart] = []
        for message in messages:
            content: object = getattr(message, "content", None)
            if not isinstance(content, str):
                raise ModelError(
                    "Tool-bound capture rejects non-text message content",
                    provider_info=None,
                )
            if isinstance(message, SystemMessage):
                role = "system"
            elif isinstance(message, AIMessage):
                role = "assistant"
            elif isinstance(message, ToolMessage):
                role = "tool"
            else:
                role = "user"
            parts.append(TextPart(role=role, text=content))
        return ModelRequest(parts=parts)

    async def invoke_model_response(self, *, guidance: str | None) -> ModelResponse:
        """Prepend verified guidance once before invoking the bound model."""
        messages = self._messages
        if guidance is not None:
            messages = [SystemMessage(content=guidance), *messages]
        message = await self._bound_model.ainvoke(messages)
        if not isinstance(message, AIMessage):
            raise ModelError("Tool-bound model response is invalid", provider_info=None)
        content: object = getattr(message, "content", None)
        self._response_message = message
        visible_tool_calls: list[VisibleToolCall] = []
        for call in message.tool_calls:
            name = call.get("name")
            call_id = call.get("id")
            arguments = call.get("args")
            if not is_json_dict(arguments):
                raise _ToolBoundVisibleCallValidationError(
                    "Tool-bound model tool call is invalid",
                    provider_info=None,
                )
            visible_tool_calls.append(
                VisibleToolCall(
                    call_id=call_id,
                    name=name,
                    arguments=arguments,
                )
            )
        return ModelResponse(
            text=content if isinstance(content, str) else "",
            visible_tool_calls=visible_tool_calls,
            usage=_usage_from_message(message, provider=self._provider_info.provider),
            raw_provider=self._provider_info,
        )


async def invoke_langchain_tool_bound_model(
    bound_model: LangchainToolBoundRunnable,
    messages: list[BaseMessage],
    *,
    config: RunnableConfig | None,
    model_key: str,
    context: ModelInvocationContext,
) -> BaseMessage:
    """Require a registered caller context before a bound model may run."""
    adapter = LangchainToolBoundInvocationAdapter(
        bound_model,
        messages,
        model_key=model_key,
    )
    gateway = create_langchain_model_invocation_gateway(
        config,
        display_name=model_key,
        trace_messages=messages,
    )
    try:
        _ = await gateway.invoke_tool_bound(adapter, context=context)
    except _ToolBoundVisibleCallValidationError:
        # The gateway has closed the provider attempt as failed. Preserve the
        # exact visible message for the graph's bounded no-execution correction loop.
        return adapter.response_message
    return adapter.response_message


__all__ = [
    "LangchainToolBoundInvocationAdapter",
    "LangchainToolBoundRunnable",
    "LangchainModelInvocationObserver",
    "create_langchain_model_invocation_gateway",
    "invoke_langchain_tool_bound_model",
]
