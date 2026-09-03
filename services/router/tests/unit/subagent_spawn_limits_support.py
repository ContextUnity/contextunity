"""Typed public-boundary harness for sub-agent spawn-limit tests."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol, TypedDict, runtime_checkable
from uuid import UUID

from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload, JsonDict

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.subagents.types import SpawnTask


@dataclass(frozen=True)
class WorkerWorkflow:
    """Public Worker start-workflow payload observed at the spawner boundary."""

    workflow_type: str
    tenant_id: str | None
    session_id: str | None


class RecordingWorkerClient:
    """Typed Worker client boundary used by the real public spawner."""

    def __init__(self) -> None:
        self.workflows: list[WorkerWorkflow] = []
        self.access_tokens: list[ContextToken | None] = []

    def record_access_token(self, token: ContextToken | None) -> None:
        """Record the token supplied when the spawner resolves its Worker client."""

        self.access_tokens.append(token)

    async def start_workflow(
        self,
        *,
        workflow_type: str,
        wire: ContextUnitPayload,
        provenance: list[str],
        trace_id: UUID,
    ) -> ContextUnitPayload:
        del provenance, trace_id
        isolation_raw = wire["isolation_context"]
        match isolation_raw:
            case {"tenant_id": str() as tenant_id, "session_id": str() as session_id}:
                pass
            case {"tenant_id": str() as tenant_id, "session_id": None}:
                session_id = None
            case {"tenant_id": None, "session_id": str() as session_id}:
                tenant_id = None
            case {"tenant_id": None, "session_id": None}:
                tenant_id = None
                session_id = None
            case _:
                raise TypeError("spawner must send a string-valued tenant isolation context")
        self.workflows.append(
            WorkerWorkflow(
                workflow_type=workflow_type,
                tenant_id=tenant_id,
                session_id=session_id,
            )
        )
        return {"workflow_id": "workflow-1"}


class RecordingWorkerClientFactory:
    """Typed Worker client factory supplied through the public spawner seam."""

    def __init__(self, client: RecordingWorkerClient) -> None:
        self._client = client

    async def create(self, *, token: ContextToken | None) -> RecordingWorkerClient:
        """Return the configured client after recording its caller token."""

        self._client.record_access_token(token)
        return self._client


class StaticManifestGenerator:
    """Typed manifest generator supplied through the public spawner seam."""

    async def generate_manifest(
        self,
        *,
        task: SpawnTask,
        agent_type: str,
        tenant_id: str,
    ) -> str:
        """Return a stable prompt while validating the resolved tenant shape."""

        del task, agent_type
        if not tenant_id:
            raise ValueError("sub-agent manifest generation requires a resolved tenant")
        return "manifest"


@contextmanager
def access_token(token: ContextToken) -> Generator[None, None, None]:
    """Install and restore a caller token through the public context API."""

    token_ref = set_current_access_token(token)
    try:
        yield
    finally:
        reset_current_access_token(token_ref)


def nested_token(depth: int, *, tenant_id: str = "tenant_a") -> ContextToken:
    """Create a caller token with an explicit delegation depth."""

    return ContextToken(
        token_id=f"token-{depth}-{tenant_id}",
        permissions=("brain:read",),
        allowed_tenants=(tenant_id,),
        provenance=tuple(f">subagent:worker{index}" for index in range(depth)),
    )


@runtime_checkable
class PublicSpawnTool(Protocol):
    """Typed public invocation surface exposed by the registered tool."""

    async def ainvoke(self, input: JsonDict) -> SpawnToolResult:
        """Invoke the tool with its JSON input."""

        ...


class SpawnToolResult(TypedDict):
    """Stable public result fields returned by the registered spawn tool."""

    success: bool
    error: str | None


def spawn_input(session_id: str, *, tenant_id: str = "tenant_a") -> JsonDict:
    """Build a typed public tool input with a minimal task payload."""

    task: JsonDict = {"description": "inspect"}
    return {"task": task, "tenant_id": tenant_id, "session_id": session_id}


async def invoke_spawn_tool(tool: object, input: JsonDict) -> SpawnToolResult:
    """Use the registered public tool seam without untyped LangChain internals."""

    if not isinstance(tool, PublicSpawnTool):
        raise TypeError("registered spawn tool lacks the public async invocation surface")
    return await tool.ainvoke(input)
