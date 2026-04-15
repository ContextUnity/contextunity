"""Tests for Router SQL platform tools — router_sql_* capability registration.

TDD RED: Phase 5.6 — SQL analytics domain nodes as platform tools.
Each router_sql_* tool wraps existing SQL node business logic
with validated config and router:execute scope.
"""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import PlatformServiceError

from contextunity.router.cortex.graphs.compiler.platform_registry import (
    PlatformToolRegistry,
)

# ── 5.6: SQL tool configs ──────────────────────────────────────────


class TestSqlToolConfigs:
    """Config schemas for router_sql_* tools must be frozen+forbid."""

    def test_sql_planner_config_defaults(self):
        """SqlPlannerConfig has sensible defaults."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            SqlPlannerConfig,
        )

        config = SqlPlannerConfig()
        assert isinstance(config, SqlPlannerConfig)

    def test_sql_planner_config_frozen(self):
        """SqlPlannerConfig is frozen — cannot mutate."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            SqlPlannerConfig,
        )

        config = SqlPlannerConfig()
        with pytest.raises(Exception):
            config.max_retries = 99  # type: ignore[misc]

    def test_sql_executor_config_forbid_extra(self):
        """SqlExecutorConfig rejects unknown fields."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            SqlExecutorConfig,
        )

        with pytest.raises(Exception):
            SqlExecutorConfig(unknown_field="bad")  # type: ignore[call-arg]

    def test_sql_executor_config_timeout_bounds(self):
        """SqlExecutorConfig validates timeout bounds."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            SqlExecutorConfig,
        )

        config = SqlExecutorConfig(timeout_seconds=30)
        assert config.timeout_seconds == 30

        with pytest.raises(Exception):
            SqlExecutorConfig(timeout_seconds=0)  # ge=1

        with pytest.raises(Exception):
            SqlExecutorConfig(timeout_seconds=601)  # le=600


# ── 5.6: SQL tool registration ──────────────────────────────────────


class TestSqlToolRegistration:
    """All 4 SQL tools must register successfully."""

    def test_register_all_sql_tools(self):
        """register_router_sql_tools populates registry with 4 SQL tools."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            register_router_sql_tools,
        )

        registry = PlatformToolRegistry()
        register_router_sql_tools(registry)

        expected_sql = [
            "router_sql_plan",
            "router_sql_execute",
            "router_sql_verify",
            "router_sql_visualize",
        ]
        for binding in expected_sql:
            assert registry.has(binding), f"Missing: {binding}"

    def test_all_sql_tools_have_execute_scope(self):
        """Every router_sql_* tool requires router:execute scope."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            register_router_sql_tools,
        )

        registry = PlatformToolRegistry()
        register_router_sql_tools(registry)

        for binding in registry.list_bindings():
            if binding.startswith("router_sql_"):
                reg = registry.get(binding)
                assert "router:execute" in reg.required_scopes, f"{binding} missing router:execute"

    def test_duplicate_registration_rejected(self):
        """Cannot register same SQL tool twice."""
        from contextunity.router.cortex.graphs.compiler.platform_tools.router_sql import (
            register_router_sql_tools,
        )

        registry = PlatformToolRegistry()
        register_router_sql_tools(registry)

        with pytest.raises(PlatformServiceError, match="already registered"):
            register_router_sql_tools(registry)
