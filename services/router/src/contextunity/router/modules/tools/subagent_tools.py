"""Sub-agent spawning tools for Dispatcher Agent."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.types import JsonDict

from contextunity.router.cortex.subagents.spawner import (
    SubAgentManifestGenerator,
    SubAgentSpawner,
    WorkerClientFactory,
)
from contextunity.router.langchain_boundaries import tool
from contextunity.router.modules.tools import register_tool
from contextunity.router.modules.tools.schemas import SubAgentResult

logger = get_contextunit_logger(__name__)

# Spawn limits — prevent runaway recursive delegation and per-session spawn floods.
MAX_SUBAGENT_DEPTH = 3
MAX_SPAWNS_PER_SESSION = 20

# Per-(tenant, session) spawn counters for the budget check.
_spawn_counts: dict[tuple[str, str], int] = {}

# Global spawner instance
_spawner: SubAgentSpawner | None = None


def _subagent_depth(provenance: tuple[str, ...]) -> int:
    """Count delegation hops already taken through subagent spawning.

    TokenBuilder.attenuate appends ``>subagent:{type}`` to provenance on each
    spawn, so the count is the nesting depth of the caller.
    """
    return sum(1 for entry in provenance if entry.lstrip(">").startswith("subagent:"))


def _get_spawner() -> SubAgentSpawner:
    """Get or create spawner instance."""
    global _spawner
    if _spawner is None:
        _spawner = SubAgentSpawner()
    return _spawner


def configure_subagent_spawner(
    *,
    manifest_generator: SubAgentManifestGenerator | None = None,
    worker_client_factory: WorkerClientFactory | None = None,
) -> None:
    """Configure dependencies for the process-global registered sub-agent tool.

    Passing neither dependency restores the production defaults while retaining
    the registered tool's public input and result API.
    """
    global _spawner
    _spawner = SubAgentSpawner(
        manifest_generator=manifest_generator,
        worker_client_factory=worker_client_factory,
    )


def _tenant_denied(message: str) -> SubAgentResult:
    return SubAgentResult(
        success=False,
        subagent_id=None,
        status="error",
        message=message,
        error="tenant_access_denied",
    )


def _resolve_spawn_tenant(
    tenant_id: str | None, current_token: object | None
) -> str | SubAgentResult:
    """Resolve tenant from caller token; never trust tool args alone."""
    requested = tenant_id.strip() if isinstance(tenant_id, str) and tenant_id.strip() else None
    from contextunity.core.tokens import ContextToken

    if not isinstance(current_token, ContextToken):
        return _tenant_denied("Spawn refused: missing caller token for tenant-scoped sub-agent")

    from contextunity.core.authz import resolve_token_tenant
    from contextunity.core.exceptions import SecurityError

    try:
        return resolve_token_tenant(
            current_token,
            requested_tenant_id=requested,
            boundary="Sub-agent spawn",
        )
    except SecurityError as exc:
        return _tenant_denied(f"Spawn refused: {exc}")


@tool
async def spawn_subagent(
    task: JsonDict,
    agent_type: str = "task_executor",
    strategy: str = "sequential",
    tenant_id: str | None = None,
    session_id: str | None = None,
) -> SubAgentResult:
    """Spawn a sub-agent to handle a specific task.

    Use this tool when:
    - A task requires specialized processing that would benefit from isolation
    - A task can be parallelized with other tasks
    - A task needs to run independently from the main agent flow
    - You need to delegate work to a specialized agent type

    Args:
        task: Task description and parameters (dict with task details)
        agent_type: Type of agent to spawn (default: "task_executor")
            - "task_executor": General purpose task executor
            - "parallel_worker": For parallel processing
            - "specialized_agent": For domain-specific tasks
        strategy: Execution strategy (default: "sequential")
            - "sequential": Execute tasks one after another
            - "parallel": Execute tasks in parallel
            - "map_reduce": Map tasks, then reduce results
        tenant_id: Tenant ID for multi-tenant isolation (optional)
        session_id: Session ID for session isolation (optional)

    Returns:
        Dictionary with:
        - subagent_id: ID of the spawned sub-agent
        - status: "spawned" or "error"
        - message: Status message

    Example:
        {
            "task": {
                "description": "Process user data",
                "data": {...}
            },
            "agent_type": "task_executor",
            "strategy": "sequential"
        }
    """
    try:
        spawner = _get_spawner()

        # Extract trace_id from current context if available
        # Note: This will be automatically passed from DispatcherState
        # when the tool is called from within the dispatcher graph
        trace_id = None  # Will be set by dispatcher graph integration
        from contextunity.core.tokens import TokenBuilder

        from contextunity.router.core.context import get_current_access_token

        current_token = get_current_access_token()
        resolved_tenant = _resolve_spawn_tenant(tenant_id, current_token)
        if not isinstance(resolved_tenant, str):
            return resolved_tenant
        tenant_id = resolved_tenant

        # Depth limit: refuse spawns from callers already nested too deep.
        if current_token is not None:
            depth = _subagent_depth(current_token.provenance)
            if depth >= MAX_SUBAGENT_DEPTH:
                return SubAgentResult(
                    success=False,
                    subagent_id=None,
                    status="error",
                    message=f"Spawn refused: max sub-agent nesting depth {MAX_SUBAGENT_DEPTH} reached",
                    error="max_depth_exceeded",
                )

        # Per-session budget: bound total spawns per (tenant, session).
        budget_key = (tenant_id, session_id or "default")
        spawned = _spawn_counts.get(budget_key, 0)
        if spawned >= MAX_SPAWNS_PER_SESSION:
            return SubAgentResult(
                success=False,
                subagent_id=None,
                status="error",
                message=f"Spawn refused: session budget of {MAX_SPAWNS_PER_SESSION} sub-agents exhausted",
                error="spawn_budget_exhausted",
            )
        _spawn_counts[budget_key] = spawned + 1

        attenuated_token = None
        if current_token:
            attenuated_token = TokenBuilder().attenuate(
                current_token,
                permissions=None,
                agent_id=f"subagent:{agent_type}",
            )

        from contextunity.router.cortex.subagents.types import (
            SpawnTask,
        )
        from contextunity.router.cortex.subagents.types import (
            SubAgentConfig as SubAgentConfigSpec,
        )

        description_raw = task.get("description", "")
        description = str(description_raw) if description_raw is not None else ""
        context_raw = task.get("context", "")
        context = str(context_raw) if context_raw is not None else ""

        subagent_id = await spawner.spawn_subagent(
            parent_agent_id="dispatcher",
            task=SpawnTask(description=description, context=context),
            tenant_id=tenant_id,
            session_id=session_id,
            trace_id=trace_id,
            agent_type=agent_type,
            config=SubAgentConfigSpec(strategy=strategy),
            token=attenuated_token,
        )

        task_label = description or "unknown"
        logger.info("Spawned sub-agent %s for task: %s", subagent_id, task_label)

        return SubAgentResult(
            success=True,
            subagent_id=subagent_id,
            status="spawned",
            message=f"Sub-agent {subagent_id} spawned successfully",
            agent_type=agent_type,
            strategy=strategy,
        )

    except Exception as e:
        logger.exception("Failed to spawn sub-agent: %s", e)
        return SubAgentResult(
            success=False,
            subagent_id=None,
            status="error",
            message=f"Failed to spawn sub-agent: {e!s}",
            error=str(e),
        )


# Auto-register the tool when module is imported
_spawn_subagent_tool = spawn_subagent
register_tool(_spawn_subagent_tool)
