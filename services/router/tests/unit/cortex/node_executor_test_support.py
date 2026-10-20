from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Coroutine
from uuid import UUID

import pytest
from contextunity.core.sdk.conversation import ConversationRecordRef
from contextunity.core.tokens import ContextToken
from langchain_core.callbacks.manager import CallbackManagerForLLMRun
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable

from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.memory.auto_extract_runtime import (
    AutoExtractRuntimePorts,
    default_auto_extract_runtime_ports,
    drain_auto_extract_background_tasks,
)
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.modules.models.registry.main import ModelRegistry
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    ProviderInfo,
)

_REPO_ROOT = Path(__file__).resolve().parents[5]
CATALOG_PATH = _REPO_ROOT / "tests" / "fixtures" / "phase3" / "models.yml"


def make_state(**overrides: object) -> GraphState:
    """Fixture to generate generic state for testing node executors."""
    state: dict[str, object] = {
        "tenant_id": "test_tenant",
        "messages": [],
        "__token__": ContextToken(
            token_id="test-executor",
            user_id="test-user",
            allowed_tenants=("test_tenant",),
            permissions=("tool:*",),
        ),
        "metadata": {
            "project_id": "test_project",
            "project_config": {"project_id": "test_project"},
        },
    }
    state.update(overrides)
    return require_graph_state(state)


_make_state = make_state


@dataclass
class AgentChatProbe:
    """Capture observable bound-chat inputs for agent-node assertions."""

    responses: list[AIMessage]
    requests: list[list[BaseMessage]] = field(default_factory=list)
    bound_tool_names: list[str] = field(default_factory=list)

    def next_response(self) -> AIMessage:
        """Return the next configured response or fail on unexpected model work."""
        if not self.responses:
            raise AssertionError("agent chat model received an unexpected invocation")
        return self.responses.pop(0)


class AgentChatModel(BaseChatModel):
    """Minimal typed chat model supplied through ModelRegistry's public API."""

    probe: AgentChatProbe

    @property
    def _llm_type(self) -> str:
        return "agent-test-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: object,
    ) -> ChatResult:
        _ = stop, run_manager, kwargs
        self.probe.requests.append(messages)
        return ChatResult(generations=[ChatGeneration(message=self.probe.next_response())])

    def bind_tools(
        self,
        tools: Sequence[object],
        *,
        tool_choice: str | None = None,
        **kwargs: object,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        _ = tool_choice, kwargs
        self.probe.bound_tool_names = [str(getattr(tool, "name", "")) for tool in tools]
        return self


def agent_chat_registry(*responses: AIMessage) -> tuple[ModelRegistry, AgentChatProbe]:
    """Register a deterministic typed chat model through the production registry API."""
    probe = AgentChatProbe(responses=list(responses))
    registry = ModelRegistry()
    provider, model_name = get_default_model().split("/", 1)

    @registry.register_chat_model(provider, model_name)
    def create_chat_model(config: RouterConfig, **kwargs: object) -> BaseChatModel:
        _ = config, kwargs
        return AgentChatModel(probe=probe)

    _ = create_chat_model
    return registry, probe


def message_text(message: BaseMessage) -> str:
    """Return text-only content for assertions at the LangChain boundary."""
    return message.text


class AutoExtractRuntimeProbe:
    """Public runtime port that tracks detached work without persistence."""

    def __init__(self) -> None:
        self.scheduled = 0
        self.completed = 0
        self.append_port_calls = 0
        self.persistence_calls = 0

    def schedule_through_production_tracker(self, coro: Coroutine[object, object, object]) -> None:
        """Give work to the production tracker and observe deterministic completion."""
        self.scheduled += 1

        async def await_scheduled_work() -> None:
            try:
                await coro
            finally:
                self.completed += 1

        default_auto_extract_runtime_ports().schedule_background(await_scheduled_work())

    async def no_persistence_append(self, **kwargs: object) -> ConversationRecordRef:
        """Return a content-free reference without invoking a persistence client."""
        _ = kwargs
        self.append_port_calls += 1
        return ConversationRecordRef(
            record_id=UUID(int=1),
            tenant_id="test_tenant",
            source_hash="sha256:" + "0" * 64,
            idempotency_key="test-auto-extract",
        )

    def build_ports(self) -> AutoExtractRuntimePorts:
        """Preserve production collaborators except detached scheduling and append."""
        return replace(
            default_auto_extract_runtime_ports(),
            schedule_background=self.schedule_through_production_tracker,
            append_conversation=self.no_persistence_append,
        )

    async def drain(self) -> None:
        """Drain the public production tracker before asserting isolated completion."""
        await drain_auto_extract_background_tasks()


def install_auto_extract_runtime_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> AutoExtractRuntimeProbe:
    """Route LLM-triggered user-turn scheduling through an isolated public port."""
    from contextunity.router.cortex.memory import auto_extract_user_turn

    probe = AutoExtractRuntimeProbe()
    monkeypatch.setattr(
        auto_extract_user_turn, "default_auto_extract_runtime_ports", probe.build_ports
    )
    return probe


def model_response(text: str, *, model_key: str = "fixture/llm") -> ModelResponse:
    """Build a typed provider result for the public registry seam."""
    provider, model_name = model_key.split("/", 1)
    return ModelResponse(
        text=text,
        raw_provider=ProviderInfo(
            provider=provider,
            model_name=model_name,
            model_key=model_key,
        ),
    )


def model_registry_for(
    model_keys: tuple[str, ...],
    *,
    response: ModelResponse | None = None,
    failure: Exception | None = None,
    requests: list[ModelRequest] | None = None,
    creation_calls: list[str] | None = None,
) -> ModelRegistry:
    """Register a disposable typed provider through ModelRegistry's public API."""
    if (response is None) == (failure is None):
        raise ValueError("provide exactly one response or failure")

    async def empty_stream() -> AsyncIterator[ModelStreamEvent]:
        yield FinalTextEvent(text="")

    class FixtureLLM(BaseLLM):
        def __init__(
            self,
            config: RouterConfig,
            *,
            model_name: str,
            **kwargs: object,
        ) -> None:
            """Accept ModelRegistry's provider constructor contract."""
            _ = config, kwargs
            if creation_calls is not None:
                creation_calls.append(model_name)
            super().__init__(provider=provider, model_name=model_name)

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            if requests is not None:
                requests.append(request)
            if failure is not None:
                raise failure
            assert response is not None
            return response

        def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            _ = request
            return empty_stream()

    registry = ModelRegistry()
    for model_key in model_keys:
        provider, model_name = model_key.split("/", 1)
        registry.register_llm(provider, model_name)(FixtureLLM)
    return registry
