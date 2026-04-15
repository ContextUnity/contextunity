"""Router SQL Platform Tools — SQL analytics domain nodes as compiled graph tools.

Registers router_sql_* tools wrapping existing SQL analytics node business logic.
Each adapter preserves the original node implementation — the adapter is a thin
async shim that delegates to the real function with config-driven overrides.

Architecture:
    Adapter(state, config) → injects config into state → calls real node_fn(state) → returns dict

Security:
    - All tools require `router:execute` scope
    - Config schemas: frozen=True, extra=forbid, bounded fields
    - No bare `except Exception` — typed PlatformServiceError

SQL Analytics Pipeline:
    plan → execute → verify → visualize
"""

from __future__ import annotations

from typing import (  # Any tolerated: LangGraph state dicts are dict[str, Any]
    TYPE_CHECKING,
    Any,
    Literal,
)

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from contextunity.router.cortex.graphs.compiler.platform_registry import (
        PlatformToolRegistry,
    )

logger = get_contextunit_logger(__name__)


# ── Config Schemas ──────────────────────────────────────────────────


class SqlPlannerConfig(BaseModel, frozen=True):
    """Config for router_sql_plan tool."""

    model_config = {"extra": "forbid"}

    max_retries: int = Field(default=2, ge=0, le=10)
    pii_masking: bool = False


class SqlExecutorConfig(BaseModel, frozen=True):
    """Config for router_sql_execute tool."""

    model_config = {"extra": "forbid"}

    timeout_seconds: int = Field(default=120, ge=1, le=600)
    max_rows: int = Field(default=1000, ge=1, le=50000)


class SqlVerifierConfig(BaseModel, frozen=True):
    """Config for router_sql_verify tool."""

    model_config = {"extra": "forbid"}

    strict_mode: bool = True


class SqlVisualizerConfig(BaseModel, frozen=True):
    """Config for router_sql_visualize tool."""

    model_config = {"extra": "forbid"}

    default_format: Literal["table", "chart", "markdown"] = "table"
    max_chart_points: int = Field(default=100, ge=1, le=10000)


# ── Helper ──────────────────────────────────────────────────────────


def _inject_sql_config_into_state(state: dict[str, Any], config: BaseModel) -> dict[str, Any]:
    """Inject Pydantic config fields into state for SQL node consumption.

    Defense-in-depth: rejects __-prefixed keys to prevent dunder collision.
    """
    merged = dict(state)
    for key, value in config.model_dump().items():
        if key.startswith("__"):
            logger.warning("Skipping __-prefixed config key: %s", key)
            continue
        merged[key] = value
    return merged


# ── Executor Adapters ───────────────────────────────────────────────


async def _router_sql_plan_executor(
    state: dict[str, Any], config: SqlPlannerConfig
) -> dict[str, Any]:
    """Adapter for SQL planner node — generates SQL from user question.

    Delegates to the real planner node factory which handles:
    - PII session management
    - LLM invocation with model registry
    - JSON extraction from LLM response
    - Retry count tracking
    """
    try:
        from contextunity.router.cortex.graphs.sql_analytics.nodes.planner import (
            make_planner_node,
        )

        merged = _inject_sql_config_into_state(state, config)

        # The planner factory needs prompts and model config from state
        planner_prompt = merged.get("planner_prompt", "You are a helpful analyst.")
        model_key = merged.get("model_key")
        pii_masking = config.pii_masking

        planner = make_planner_node(
            planner_prompt=planner_prompt,
            default_model_key=model_key,
            pii_masking=pii_masking,
            anonymize_tool=None,
            deanonymize_tool=None,
        )

        result = await planner(merged, {})
        return dict(result) if result else {}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_sql_plan execution failed",
            node_name="sql_plan",
        ) from exc


async def _router_sql_execute_executor(
    state: dict[str, Any], config: SqlExecutorConfig
) -> dict[str, Any]:
    """Adapter for SQL executor node — runs generated SQL against database.

    Delegates to the real executor node which handles:
    - SQL tool invocation
    - Result parsing and row limiting
    - Error capture for retry loop
    """
    try:
        from contextunity.router.cortex.graphs.sql_analytics.nodes.executor import (
            make_execute_node,
        )

        merged = _inject_sql_config_into_state(state, config)
        executor = make_execute_node(sql_tool=None, tool_names=[])

        result = await executor(merged, {})
        return dict(result) if result else {}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_sql_execute execution failed",
            node_name="sql_execute",
        ) from exc


async def _router_sql_verify_executor(
    state: dict[str, Any], config: SqlVerifierConfig
) -> dict[str, Any]:
    """Adapter for SQL verifier node — validates generated SQL for correctness.

    Delegates to the real verifier node which handles:
    - LLM-based SQL validation
    - Issue identification and categorization
    - Retry recommendation
    """
    try:
        from contextunity.router.cortex.graphs.sql_analytics.nodes.verifier import (
            make_verifier_node,
        )

        merged = _inject_sql_config_into_state(state, config)
        verifier_prompt = merged.get("verifier_prompt", "")

        verifier = make_verifier_node(
            verifier_prompt=verifier_prompt,
            default_model_key=merged.get("model_key"),
            pii_masking=False,
            anonymize_tool=None,
            deanonymize_tool=None,
        )

        result = await verifier(merged, {})
        return dict(result) if result else {}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_sql_verify execution failed",
            node_name="sql_verify",
        ) from exc


async def _router_sql_visualize_executor(
    state: dict[str, Any], config: SqlVisualizerConfig
) -> dict[str, Any]:
    """Adapter for SQL visualizer node — formats SQL results for display.

    Delegates to the real visualizer node which handles:
    - Chart type selection
    - Data formatting
    - LLM summary generation
    """
    try:
        from contextunity.router.cortex.graphs.sql_analytics.nodes.visualizer import (
            make_visualizer_node,
        )

        merged = _inject_sql_config_into_state(state, config)
        visualizer_prompt = merged.get("visualizer_prompt", "")

        visualizer = make_visualizer_node(
            visualizer_prompt=visualizer_prompt,
            default_model_key=merged.get("model_key"),
            pii_masking=False,
            anonymize_tool=None,
            deanonymize_tool=None,
        )

        result = await visualizer(merged, {})
        return dict(result) if result else {}
    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_sql_visualize execution failed",
            node_name="sql_visualize",
        ) from exc


# ── Registration ────────────────────────────────────────────────────


def register_router_sql_tools(registry: PlatformToolRegistry) -> None:
    """Register all SQL analytics tools into a PlatformToolRegistry."""
    registry.register(
        binding="router_sql_plan",
        executor=_router_sql_plan_executor,
        config_schema=SqlPlannerConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_sql_execute",
        executor=_router_sql_execute_executor,
        config_schema=SqlExecutorConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_sql_verify",
        executor=_router_sql_verify_executor,
        config_schema=SqlVerifierConfig,
        required_scopes=["router:execute"],
    )
    registry.register(
        binding="router_sql_visualize",
        executor=_router_sql_visualize_executor,
        config_schema=SqlVisualizerConfig,
        required_scopes=["router:execute"],
    )


__all__ = [
    "register_router_sql_tools",
    "SqlPlannerConfig",
    "SqlExecutorConfig",
    "SqlVerifierConfig",
    "SqlVisualizerConfig",
]
