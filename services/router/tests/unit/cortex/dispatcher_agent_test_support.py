from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from contextunity.core import ContextToken
from contextunity.core.types import JsonDict
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel

from contextunity.router.cortex.dispatcher_agent.runtime_ports import (
    DispatcherModelFailure,
    DispatcherModelPort,
    DispatcherModelRequest,
    DispatcherModelResponse,
    DispatcherModelSelection,
    DispatcherToolCall,
    DispatcherToolPort,
    DispatcherToolRequest,
)
from contextunity.router.cortex.dispatcher_agent.types import (
    DispatcherState,
    make_dispatcher_state,
)
from contextunity.router.cortex.types import ExecutionMetadata


class DispatcherTestModelFailure(RuntimeError):
    """Deterministic model-port error used by the compiled graph contract test."""


@dataclass
class DeterministicModelPort(DispatcherModelPort):
    """Protocol-faithful port that observes sanitized selection metadata only."""

    responses: list[BaseMessage]
    failure: Exception | None = None
    selections: list[DispatcherModelRequest] = field(default_factory=list)

    def select(self, request: DispatcherModelRequest) -> DispatcherModelSelection:
        self.selections.append(request)
        if self.failure is not None:
            return DispatcherModelFailure(error=self.failure)
        return DispatcherModelResponse(response=self.responses.pop(0))


@dataclass(frozen=True)
class ToolInvocation:
    """Safe observation of a verified tool execution."""

    tenant_id: str
    tool_name: str
    args: JsonDict


@dataclass
class DeterministicToolPort(DispatcherToolPort):
    """Protocol-faithful tool port observing sanitized selection metadata only."""

    tools: list[BaseTool]
    invocations: list[ToolInvocation] = field(default_factory=list)
    available_requests: list[DispatcherToolRequest] = field(default_factory=list)
    executable_requests: list[DispatcherToolRequest] = field(default_factory=list)

    def all_tools(self) -> list[BaseTool]:
        return self.tools

    def available_tools(self, request: DispatcherToolRequest) -> list[BaseTool]:
        self.available_requests.append(request)
        return self.tools

    def executable_tools(self, request: DispatcherToolRequest) -> list[BaseTool]:
        self.executable_requests.append(request)
        if "*" in request.allowed_tools:
            return self.tools
        return [tool for tool in self.tools if tool.name in request.allowed_tools]

    async def invoke(
        self,
        *,
        tool: BaseTool,
        call: DispatcherToolCall,
        tenant_id: str,
        config: RunnableConfig,
    ) -> str:
        del config
        self.invocations.append(
            ToolInvocation(tenant_id=tenant_id, tool_name=tool.name, args=call.args)
        )
        return f"{tool.name}:{call.args['query']}"


def dispatcher_state(
    *,
    messages: Sequence[BaseMessage] | None = None,
    allowed_tools: list[str] | None = None,
    system_prompt: str | None = None,
) -> DispatcherState:
    metadata: ExecutionMetadata = {"project_id": "test-project"}
    if system_prompt is not None:
        metadata["system_prompt"] = system_prompt
    state = make_dispatcher_state(
        messages=[HumanMessage(content="hello")] if messages is None else messages,
        access_token=ContextToken(
            token_id="dispatcher-test",
            user_id="test-user",
            allowed_tenants=("token-tenant",),
            permissions=(
                "tool:*",
                "privacy:anonymize",
                "privacy:check_pii",
                "privacy:deanonymize",
            ),
        ),
        tenant_id="spoofed-tenant",
        session_id="session-1",
        platform="test",
        trace_id="trace-1",
        max_iterations=2,
        allowed_tools=[] if allowed_tools is None else allowed_tools,
        denied_tools=[],
        metadata=metadata,
    )
    state["__token__"] = state["access_token"]
    return state


def lookup_tool(*, name: str = "lookup") -> StructuredTool:
    def lookup(query: str) -> dict[str, str]:
        return {"result": query}

    class LookupArguments(BaseModel):
        query: str

    return StructuredTool(
        name=name,
        description="Lookup a record.",
        args_schema=LookupArguments,
        func=lookup,
    )
