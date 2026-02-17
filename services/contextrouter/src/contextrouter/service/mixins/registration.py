"""Registration mixin — RegisterTools, DeregisterTools, graph registration."""

from __future__ import annotations

from contextcore import get_context_unit_logger

from contextrouter.core import get_core_config
from contextrouter.service.decorators import grpc_error_handler
from contextrouter.service.helpers import check_security_scopes, make_response, parse_unit
from contextrouter.service.payloads import DeregisterToolsPayload, RegisterToolsPayload
from contextrouter.service.tool_factory import create_tool_from_config

logger = get_context_unit_logger(__name__)


class RegistrationMixin:
    """Mixin providing RegisterTools, DeregisterTools, and graph management."""

    @grpc_error_handler
    async def RegisterTools(self, request, context):
        """Register project tools and graph in Router.

        Creates real BaseTool instances in Router's process.
        DB URLs are stored securely in closure scope.

        Security: Requires 'tools:register' write scope.
        """
        unit = parse_unit(request)

        if not check_security_scopes(unit, required_write=["tools:register"]):
            config = get_core_config()
            if config.security.enabled:
                raise PermissionError("Missing 'tools:register' write scope")

        try:
            params = RegisterToolsPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid RegisterTools payload: {e}") from e

        # Idempotent re-registration
        if params.project_id in self._project_tools:
            self._deregister_project(params.project_id)

        registered_tools: list[str] = []

        for tool_def in params.tools:
            try:
                tools = create_tool_from_config(
                    name=tool_def.name,
                    tool_type=tool_def.type,
                    description=tool_def.description,
                    config=tool_def.config,
                )
                from contextrouter.modules.tools import register_tool

                for tool_instance in tools:
                    register_tool(tool_instance)
                    registered_tools.append(tool_instance.name)
                    logger.info(
                        "Registered tool '%s' for project '%s'",
                        tool_instance.name,
                        params.project_id,
                    )
            except Exception as e:
                logger.error(
                    "Failed to create tool '%s' for project '%s': %s",
                    tool_def.name,
                    params.project_id,
                    e,
                )
                raise ValueError(f"Failed to create tool '{tool_def.name}': {e}") from e

        self._project_tools[params.project_id] = registered_tools

        graph_name = None
        if params.graph:
            graph_name = self._register_graph(params.project_id, params.graph)

        await self._persist_registration(params.project_id, unit.payload)

        logger.info(
            "Project '%s' registered: %d tools, graph=%s",
            params.project_id,
            len(registered_tools),
            graph_name or "none",
        )

        return make_response(
            payload={
                "registered_tools": registered_tools,
                "graph": graph_name,
                "status": "ok",
            },
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + ["router:register_tools"],
            security=unit.security,
        )

    @grpc_error_handler
    async def DeregisterTools(self, request, context):
        """Deregister project tools and graph."""
        unit = parse_unit(request)

        if not check_security_scopes(unit, required_write=["tools:register"]):
            config = get_core_config()
            if config.security.enabled:
                raise PermissionError("Missing 'tools:register' write scope")

        try:
            params = DeregisterToolsPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid DeregisterTools payload: {e}") from e

        deregistered = self._deregister_project(params.project_id)
        await self._remove_persisted_registration(params.project_id)

        return make_response(
            payload={"deregistered": deregistered, "status": "ok"},
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + ["router:deregister_tools"],
            security=unit.security,
        )

    def _register_graph(self, project_id: str, graph_config: object) -> str:
        """Register a graph from config.

        Currently supports template-based graphs (Option A).
        Declarative graphs (Option B) are a future extension.
        """
        from contextrouter.core.registry import graph_registry

        name = graph_config.name

        if graph_config.template:
            template = graph_config.template
            config = graph_config.config

            if template == "sql_analytics":
                builder = self._build_sql_analytics_graph_factory(config)
            elif template == "dispatcher":
                from contextrouter.cortex.graphs.dispatcher_agent import (
                    build_dispatcher_graph,
                )

                builder = build_dispatcher_graph
            elif template == "rag_retrieval":
                from contextrouter.cortex.graphs.rag_retrieval.graph import (
                    build_graph as build_rag_graph,
                )

                builder = build_rag_graph
            else:
                raise ValueError(
                    f"Unknown graph template: {template}. "
                    f"Available: sql_analytics, dispatcher, rag_retrieval"
                )

            graph_registry.register(name, builder, overwrite=True)
            self._project_graphs[project_id] = name
            if isinstance(config, dict):
                self._project_configs[project_id] = config
            logger.info(
                "Registered graph '%s' (template=%s) for project '%s'",
                name,
                template,
                project_id,
            )
            return name

        elif graph_config.nodes and graph_config.edges:
            raise ValueError(
                "Declarative graph registration is not yet implemented. "
                "Use template-based registration (Option A)."
            )
        else:
            raise ValueError("Graph config must have either 'template' or 'nodes'+'edges'")

    def _build_sql_analytics_graph_factory(self, config: dict):
        """Create a graph builder function for sql_analytics template."""

        def builder():
            from contextrouter.cortex.graphs.sql_analytics.builder import (
                build_sql_analytics_graph,
            )

            return build_sql_analytics_graph(config)

        return builder

    def _deregister_project(self, project_id: str) -> list[str]:
        """Remove all tools and graph for a project."""
        from contextrouter.modules.tools import _tool_registry

        deregistered: list[str] = []

        tool_names = self._project_tools.pop(project_id, [])
        for name in tool_names:
            if name in _tool_registry:
                del _tool_registry[name]
                deregistered.append(name)
                logger.info("Deregistered tool '%s' (project '%s')", name, project_id)

        graph_name = self._project_graphs.pop(project_id, None)
        if graph_name:
            logger.info("Deregistered graph '%s' (project '%s')", graph_name, project_id)
            deregistered.append(f"graph:{graph_name}")

        return deregistered


__all__ = ["RegistrationMixin"]
