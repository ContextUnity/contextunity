"""Sub-agent spawner -- instantiates child agent graphs with scoped tokens and tool subsets."""

from __future__ import annotations

import uuid
from typing import Protocol

from contextunity.core import ContextToken, WorkerClient, get_contextunit_logger
from contextunity.core.types import ContextUnitPayload

from contextunity.router.modules.grpc import get_worker_client

from .prompt_generator import SubAgentPromptGenerator
from .types import IsolationContext, SpawnTask, SubAgentConfig

logger = get_contextunit_logger(__name__)


class SubAgentManifestGenerator(Protocol):
    """Generate a resolved-tenant system prompt for a sub-agent task."""

    async def generate_manifest(
        self,
        *,
        task: SpawnTask,
        agent_type: str,
        tenant_id: str,
    ) -> str:
        """Return the generated system prompt."""
        ...


class WorkerWorkflowClient(Protocol):
    """Worker RPC surface required by sub-agent spawning."""

    async def start_workflow(
        self,
        *,
        workflow_type: str,
        wire: ContextUnitPayload,
        provenance: list[str],
        trace_id: uuid.UUID,
    ) -> ContextUnitPayload:
        """Start the sub-agent workflow through Worker."""
        ...


class WorkerClientFactory(Protocol):
    """Create a Worker workflow client for a caller token."""

    async def create(self, *, token: ContextToken | None) -> WorkerWorkflowClient:
        """Create a token-scoped Worker workflow client."""
        ...


class DefaultWorkerClientFactory:
    """Use Router's process-global Worker client resolution by default."""

    async def create(self, *, token: ContextToken | None) -> WorkerClient:
        """Resolve the default Worker client without changing its cache behavior."""

        return await get_worker_client(token=token)


class SubAgentSpawner:
    """Instantiates child agent graphs with scoped tokens and tool subsets.

    Generates system prompts via Brain semantic/procedural memory, then
    delegates execution to the Worker service via gRPC ``StartWorkflow``.
    """

    _worker_client: WorkerWorkflowClient | None
    _worker_token: ContextToken | None
    prompt_generator: SubAgentManifestGenerator
    worker_client_factory: WorkerClientFactory

    def __init__(
        self,
        brain_endpoint: str | None = None,
        *,
        manifest_generator: SubAgentManifestGenerator | None = None,
        worker_client_factory: WorkerClientFactory | None = None,
    ):
        """Initialize default or injected dependencies for sub-agent spawning.

        Args:
            brain_endpoint: Optional endpoint used by the default manifest generator.
            manifest_generator: Tenant-resolved prompt generator for the spawn path.
            worker_client_factory: Token-scoped Worker client factory for the spawn path.
        """
        self._worker_client = None
        self._worker_token = None
        self.prompt_generator = (
            manifest_generator
            if manifest_generator is not None
            else SubAgentPromptGenerator(brain_endpoint=brain_endpoint)
        )
        self.worker_client_factory = (
            worker_client_factory
            if worker_client_factory is not None
            else DefaultWorkerClientFactory()
        )

    async def _get_worker_client(self, token: ContextToken | None = None) -> WorkerWorkflowClient:
        """Get Worker gRPC client.

        Args:
            token: ContextToken for authorization
        """
        if token is not None:
            if self._worker_client is None or self._worker_token != token:
                self._worker_client = await self.worker_client_factory.create(token=token)
                self._worker_token = token
            return self._worker_client

        if self._worker_client is None or self._worker_token is not None:
            self._worker_client = await self.worker_client_factory.create(token=None)
            self._worker_token = None
        return self._worker_client

    async def spawn_subagent(
        self,
        parent_agent_id: str,
        task: SpawnTask,
        tenant_id: str | None = None,
        session_id: str | None = None,
        trace_id: str | None = None,
        agent_type: str = "task_executor",
        config: SubAgentConfig | None = None,
        parent_trace_id: str | None = None,
        token: ContextToken | None = None,
    ) -> str:
        """Create a tenant-scoped sub-agent request and dispatch it to Worker.

        The explicit token or current access token authorizes the tenant
        selector. Prompt generation may fail without preventing dispatch.

        Args:
            parent_agent_id: Parent identity used to derive the child ID.
            task: Work assigned to the child.
            tenant_id: Requested tenant; omitted only for an unambiguous
                single-tenant token.
            session_id: Session identity copied to the isolation context.
            trace_id: Trace identity used when no parent trace is supplied.
            agent_type: Worker agent type for the spawn request.
            config: Mutable child configuration; a generated system prompt is
                inserted into it when available.
            parent_trace_id: Preferred parent trace identity.
            token: Explicit caller token; defaults to the current access token.

        Returns:
            Generated child ID after Worker accepts the spawn request.

        Raises:
            SecurityError: If a token is missing or the requested tenant is
                outside its scope.
        """
        from contextunity.core.authz import resolve_token_tenant

        if token is None:
            from contextunity.router.core.context import get_current_access_token

            token = get_current_access_token()
        tenant_id = resolve_token_tenant(
            token,
            requested_tenant_id=tenant_id,
            boundary="Router sub-agent spawn",
        )

        # Generate unique sub-agent ID
        subagent_id = f"{parent_agent_id}:{uuid.uuid4().hex[:8]}"

        # Use parent_trace_id if provided, otherwise use trace_id
        # This ensures sub-agents inherit the parent's trace for distributed tracing
        effective_trace_id = parent_trace_id or trace_id

        # Create isolation context
        isolation_context = IsolationContext(
            tenant_id=tenant_id,
            session_id=session_id,
            trace_id=effective_trace_id,
            parent_agent_id=parent_agent_id,
            subagent_id=subagent_id,
        )

        logger.info("Spawning sub-agent %s for parent %s", subagent_id, parent_agent_id)

        # Generate system prompt/manifest from Brain
        try:
            manifest = await self.prompt_generator.generate_manifest(
                task=task,
                agent_type=agent_type,
                tenant_id=tenant_id,
            )
            # Add manifest to config
            if config is None:
                config = {}
            config["system_prompt"] = manifest
            logger.debug(
                "Generated manifest for sub-agent %s (length=%s)", subagent_id, len(manifest)
            )
        except Exception as e:
            logger.warning("Failed to generate manifest for sub-agent %s: %s", subagent_id, e)
            # Continue without manifest - sub-agent will use default prompt

        # Send spawn request to Worker with token
        await self._send_to_worker(
            subagent_id=subagent_id,
            task=task,
            agent_type=agent_type,
            isolation_context=isolation_context,
            config=config or {},
            token=token,
        )

        return subagent_id

    async def _send_to_worker(
        self,
        subagent_id: str,
        task: SpawnTask,
        agent_type: str,
        isolation_context: IsolationContext,
        config: SubAgentConfig,
        token: ContextToken | None = None,
    ) -> None:
        """Send spawn request to Worker.

        Args:
            subagent_id: Sub-agent ID
            task: Task to execute
            agent_type: Type of agent
            isolation_context: Isolation context
            config: Agent configuration
            token: Optional ContextToken for authorization
        """
        try:
            if token is None:
                from contextunity.router.core.context import get_current_access_token

                token = get_current_access_token()

            client = await self._get_worker_client(token=token)

            response = await client.start_workflow(
                workflow_type="subagent",
                wire={
                    "subagent_id": subagent_id,
                    "task": task,
                    "agent_type": agent_type,
                    "isolation_context": isolation_context.to_dict(),
                    "config": config,
                },
                provenance=[f"router:spawn:{subagent_id}"],
                trace_id=uuid.UUID(isolation_context.trace_id),
            )

            logger.info(
                "Spawned sub-agent %s via Worker: %s",
                subagent_id,
                response.get("workflow_id"),
            )

        except Exception as e:
            logger.error("Failed to send spawn request to Worker: %s", e)
            raise
