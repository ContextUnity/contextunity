"""Dispatcher Agent gRPC Service.

Implements RouterService dispatcher methods with ContextUnit protocol
and SecurityScopes-based access control.

Registrations are persisted to Redis so that Router restarts
automatically restore all project tools and graphs.
"""

from __future__ import annotations

import json

import grpc
from contextcore import (
    ContextUnit,
    extract_token_from_grpc_metadata,
    get_context_unit_logger,
    router_pb2_grpc,
)
from contextcore.security import get_security_guard

from contextrouter.core import AccessManager, get_core_config
from contextrouter.core.registry import graph_registry
from contextrouter.cortex.runners.dispatcher import invoke_dispatcher, stream_dispatcher
from contextrouter.cortex.runtime_context import (
    reset_current_access_token,
    set_current_access_token,
)
from contextrouter.service.helpers import check_security_scopes, make_response, parse_unit
from contextrouter.service.payloads import (
    DeregisterToolsPayload,
    DispatcherResponsePayload,
    ExecuteAgentPayload,
    ExecuteDispatcherPayload,
    RegisterToolsPayload,
    StreamDispatcherEventPayload,
)
from contextrouter.service.tool_factory import create_tool_from_config

logger = get_context_unit_logger(__name__)


def _sanitize_for_struct(obj: object) -> object:
    """Recursively convert values to protobuf Struct-safe types.

    Struct only supports: None, bool, int, float, str, list, dict.
    Everything else is converted to str.
    """
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_struct(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_struct(v) for v in obj]
    # Pydantic models, LangChain messages, UUIDs, etc.
    if hasattr(obj, "model_dump"):
        return _sanitize_for_struct(obj.model_dump())
    if hasattr(obj, "dict"):
        return _sanitize_for_struct(obj.dict())
    return str(obj)


def _validate_dispatcher_access(
    unit: ContextUnit, context, tenant_id: str | None = None
) -> object | None:
    """Validate dispatcher access token, scopes, and tenant access."""
    token = extract_token_from_grpc_metadata(context)
    config = get_core_config()

    if not config.security.enabled:
        return token

    if token is None:
        raise PermissionError("Missing ContextToken")
    if token.is_expired():
        raise PermissionError("ContextToken expired")

    access = AccessManager.from_core_config()
    try:
        access.verify_read(token, permission="dispatcher:execute")
    except PermissionError as e:
        raise PermissionError(str(e)) from e

    # If caller provided unit scopes, enforce capability checks against unit.
    # NOTE: we use token_builder.verify_unit_access directly (not access.verify_unit_read)
    # because verify_unit_read also checks config.read_permission (brain:read by default)
    # which is irrelevant for dispatcher operations.
    if unit.security and (unit.security.read or unit.security.write):
        try:
            from contextcore import TokenBuilder

            tb = TokenBuilder(
                enabled=config.security.enabled,
                private_key_path=config.security.private_key_path,
            )
            tb.verify_unit_access(token, unit, operation="read")
        except PermissionError as e:
            raise PermissionError(str(e)) from e

    # Tenant access validation: token must be authorized for requested tenant
    if tenant_id is not None and not token.can_access_tenant(tenant_id):
        raise PermissionError(
            f"Token not authorized for tenant '{tenant_id}'. "
            f"Allowed tenants: {list(token.allowed_tenants) or 'none'}"
        )

    return token


def grpc_error_handler(func):
    """Decorator for gRPC error handling."""

    async def wrapper(self, request, context):
        try:
            return await func(self, request, context)
        except ValueError as e:
            logger.error(f"Validation error in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            context.set_details(str(e))
            # Return error response as ContextUnit
            unit = parse_unit(request)
            return make_response(
                payload={"error": str(e), "error_type": "validation"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )
        except PermissionError as e:
            logger.warning(f"Permission denied in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(str(e))
            unit = parse_unit(request)
            return make_response(
                payload={"error": str(e), "error_type": "permission_denied"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:permission_denied"],
                security=unit.security,
            )
        except Exception as e:
            err_msg = str(e) or repr(e)
            logger.error(f"Unexpected error in {func.__name__}: {err_msg}", exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Internal error: {err_msg}")
            unit = parse_unit(request)
            return make_response(
                payload={"error": err_msg, "error_type": type(e).__name__},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )

    return wrapper


def grpc_stream_error_handler(func):
    """Decorator for gRPC streaming error handling."""

    async def wrapper(self, request, context):
        try:
            async for item in func(self, request, context):
                yield item
        except ValueError as e:
            logger.error(f"Validation error in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            context.set_details(str(e))
            unit = parse_unit(request)
            yield make_response(
                payload={"error": str(e), "error_type": "validation"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )
        except PermissionError as e:
            logger.warning(f"Permission denied in {func.__name__}: {e}")
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(str(e))
            unit = parse_unit(request)
            yield make_response(
                payload={"error": str(e), "error_type": "permission_denied"},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:permission_denied"],
                security=unit.security,
            )
        except Exception as e:
            err_msg = str(e) or repr(e)
            logger.error(f"Unexpected error in {func.__name__}: {err_msg}", exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Internal error: {err_msg}")
            unit = parse_unit(request)
            yield make_response(
                payload={"error": err_msg, "error_type": type(e).__name__},
                trace_id=str(unit.trace_id),
                provenance=list(unit.provenance) + [f"router:{func.__name__}:error"],
                security=unit.security,
            )

    return wrapper


# Redis key prefix for persisted registrations
_REDIS_PREFIX = "router:registrations"


class DispatcherService(router_pb2_grpc.RouterServiceServicer):
    """Dispatcher Agent gRPC Service implementation."""

    def __init__(self) -> None:
        self._guard = get_security_guard()
        # Track registered tools per project for cleanup
        self._project_tools: dict[str, list[str]] = {}
        self._project_graphs: dict[str, str] = {}
        self._project_configs: dict[str, dict] = {}  # project_id -> graph config

    @grpc_error_handler
    async def ExecuteAgent(self, request, context):
        """Execute a specific named agent/graph.

        Request payload: ExecuteAgentPayload (tenant_id, agent_id, input, config)
        """
        unit = parse_unit(request)

        # Parse payload first to get tenant_id for access validation
        try:
            params = ExecuteAgentPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        # Validate token + tenant access
        token = _validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        graph_name = params.agent_id

        # Check if graph exists in registry
        if not graph_registry.has(graph_name):
            # Check if it's a project ID that maps to a graph
            mapped_name = self._project_graphs.get(params.tenant_id)
            if mapped_name and mapped_name == graph_name:
                # Good
                pass
            elif project_graph := self._project_graphs.get(graph_name):
                # Maybe user passed project_id as agent_id?
                graph_name = project_graph
            else:
                # Check if the registry has a graph with this name directly
                if not graph_registry.has(graph_name):
                    # Fallback: check if tenant has a default graph
                    default_graph = self._project_graphs.get(params.tenant_id)
                    if default_graph:
                        logger.info(
                            f"Using default graph '{default_graph}' for tenant '{params.tenant_id}'"
                        )
                        graph_name = default_graph
                    else:
                        raise ValueError(f"Graph '{graph_name}' not found")

        builder = graph_registry.get(graph_name)
        graph = builder()

        # Inject project config if available to preserve agent persona
        # (e.g. inject planner_prompt as system_prompt)
        project_config = self._project_configs.get(params.tenant_id, {})

        execution_input = params.input.copy()

        # Ensure metadata exists
        metadata = execution_input.get("metadata", {})
        if not isinstance(metadata, dict):
            metadata = {}

        # Inject planner_prompt as system_prompt if not already present
        if not metadata.get("system_prompt") and project_config.get("planner_prompt"):
            metadata["system_prompt"] = project_config["planner_prompt"]

        execution_input["metadata"] = metadata

        # Set context token for tools
        token_ref = set_current_access_token(token)
        try:
            # Invoke graph
            # We assume input is a dict matching the graph state schema
            result = await graph.ainvoke(execution_input, config=params.config)

            # Serialize messages manually since protobuf doesn't like objects
            if isinstance(result, dict) and "messages" in result:
                serialized = []
                for m in result["messages"]:
                    if hasattr(m, "model_dump"):  # Pydantic V2
                        serialized.append(m.model_dump())
                    elif hasattr(m, "dict"):
                        serialized.append(m.dict())
                    else:
                        serialized.append(m)
                result["messages"] = serialized
        finally:
            reset_current_access_token(token_ref)

        # Deep-sanitize for protobuf Struct compatibility
        if isinstance(result, dict):
            result = _sanitize_for_struct(result)

        return make_response(
            payload=result if isinstance(result, dict) else {"output": result},
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + [f"router:agent:{graph_name}"],
            security=unit.security,
        )

    @grpc_error_handler
    async def ExecuteDispatcher(self, request, context):
        """Execute dispatcher agent (non-streaming).

        Request payload:
        {
            "tenant_id": "abc",
            "messages": [{"role": "user", "content": "..."}],
            "session_id": "optional",
            "platform": "grpc",
            "max_iterations": 10
        }

        Security: Requires "dispatcher:execute" read scope.
        """
        unit = parse_unit(request)

        token = _validate_dispatcher_access(unit, context)

        # Parse payload
        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        # Validate tenant access (token must be authorized for this tenant)
        token = _validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        # Convert messages to format expected by dispatcher
        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]

        # Shield firewall check — pre-LLM guard (auto-activates if contextshield installed)
        last_user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last_user_msg:
            guard_result = await self._guard.check_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=params.tenant_id or "",
            )
            if guard_result.blocked:
                raise PermissionError(f"Shield blocked: {guard_result.reason}")

        # Invoke dispatcher with tool permissions
        # Inject model_key and project prompt into metadata
        dispatch_metadata = dict(params.metadata)
        if params.model_key:
            dispatch_metadata["model_key"] = params.model_key

        # Inject project-specific system prompt from graph config
        project_config = self._project_configs.get(params.tenant_id, {})
        if project_config.get("planner_prompt"):
            dispatch_metadata["system_prompt"] = project_config["planner_prompt"]

        token_ref = set_current_access_token(token)
        try:
            result = await invoke_dispatcher(
                messages=messages,
                tenant_id=params.tenant_id,
                session_id=params.session_id,
                platform=params.platform,
                metadata=dispatch_metadata,
                max_iterations=params.max_iterations,
                allowed_tools=params.allowed_tools,
                denied_tools=params.denied_tools,
                access_token=token,
            )
        finally:
            reset_current_access_token(token_ref)

        # Extract messages from result
        response_messages = []
        if "messages" in result:
            for msg in result["messages"]:
                # 1. Handle LangChain message objects (preferred)
                if hasattr(msg, "type"):
                    role = "assistant"
                    if msg.type == "human":
                        role = "user"
                    elif msg.type == "system":
                        role = "system"
                    elif msg.type == "tool":
                        role = "tool"

                    # Extraction: only string or list. Never repr() of the object.
                    content = getattr(msg, "content", "")
                    if not isinstance(content, (str, list)):
                        content = str(content)

                    response_messages.append({"role": role, "content": content})

                # 2. Handle dicts (fallback)
                elif isinstance(msg, dict):
                    response_messages.append(
                        {
                            "role": msg.get("role") or msg.get("type") or "assistant",
                            "content": msg.get("content") or "",
                        }
                    )

        # Build response payload
        response_payload = DispatcherResponsePayload(
            messages=response_messages,
            session_id=params.session_id,
            metadata={
                "iteration": result.get("iteration", 0),
                "platform": params.platform,
                **result.get("metadata", {}),
            },
        )

        # Return as ContextUnit
        return make_response(
            payload=response_payload.model_dump(),
            trace_id=str(unit.trace_id),
            provenance=list(unit.provenance) + ["router:dispatcher:execute"],
            security=unit.security,
        )

    @grpc_stream_error_handler
    async def StreamDispatcher(self, request, context):
        """Stream dispatcher agent execution.

        Request payload: Same as ExecuteDispatcher

        Security: Requires "dispatcher:execute" read scope.

        Yields: ContextUnit events with event_type and data.
        """
        unit = parse_unit(request)

        token = _validate_dispatcher_access(unit, context)

        # Parse payload
        try:
            params = ExecuteDispatcherPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid payload: {e}") from e

        # Validate tenant access (token must be authorized for this tenant)
        token = _validate_dispatcher_access(unit, context, tenant_id=params.tenant_id)

        # Convert messages
        messages = [{"role": msg.role, "content": msg.content} for msg in params.messages]

        # Shield firewall check — pre-LLM guard
        last_user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        if last_user_msg:
            guard_result = await self._guard.check_input(
                last_user_msg,
                request_id=str(unit.trace_id),
                tenant=params.tenant_id or "",
            )
            if guard_result.blocked:
                raise PermissionError(f"Shield blocked: {guard_result.reason}")

        # Stream dispatcher events with tool permissions
        token_ref = set_current_access_token(token)
        try:
            async for event in stream_dispatcher(
                messages=messages,
                tenant_id=params.tenant_id,
                session_id=params.session_id,
                platform=params.platform,
                metadata=params.metadata,
                max_iterations=params.max_iterations,
                allowed_tools=params.allowed_tools,
                denied_tools=params.denied_tools,
                access_token=token,
            ):
                # Convert event to ContextUnit
                event_payload = StreamDispatcherEventPayload(
                    event_type=event.get("event_type", "unknown"),
                    data=event.get("data", event),
                )

                yield make_response(
                    payload=event_payload.model_dump(),
                    trace_id=str(unit.trace_id),
                    provenance=list(unit.provenance) + ["router:dispatcher:stream"],
                    security=unit.security,
                )
        finally:
            reset_current_access_token(token_ref)

    # ================================================================
    # Project Tool & Graph Registration
    # ================================================================

    @grpc_error_handler
    async def RegisterTools(self, request, context):
        """Register project tools and graph in Router.

        Creates real BaseTool instances in Router's process.
        DB URLs are stored securely in closure scope.

        Security: Requires 'tools:register' write scope.
        """
        unit = parse_unit(request)

        # Security check
        if not check_security_scopes(unit, required_write=["tools:register"]):
            config = get_core_config()
            if config.security.enabled:
                raise PermissionError("Missing 'tools:register' write scope")

        # Parse payload
        try:
            params = RegisterToolsPayload(**unit.payload)
        except Exception as e:
            raise ValueError(f"Invalid RegisterTools payload: {e}") from e

        # Deregister previous tools for this project (idempotent re-registration)
        if params.project_id in self._project_tools:
            self._deregister_project(params.project_id)

        registered_tools: list[str] = []

        # Create and register tools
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

        # Track tools for this project
        self._project_tools[params.project_id] = registered_tools

        # Register graph (if provided)
        graph_name = None
        if params.graph:
            graph_name = self._register_graph(params.project_id, params.graph)

        # Persist to Redis for restart recovery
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
            payload={
                "deregistered": deregistered,
                "status": "ok",
            },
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
            # Option A: Built-in template with project config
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
            # Store graph config for prompt injection during dispatch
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
            # Option B: Declarative — future extension
            raise ValueError(
                "Declarative graph registration is not yet implemented. "
                "Use template-based registration (Option A)."
            )
        else:
            raise ValueError("Graph config must have either 'template' or 'nodes'+'edges'")

    def _build_sql_analytics_graph_factory(self, config: dict):
        """Create a graph builder function for sql_analytics template.

        The builder captures template config (prompts, tool_bindings)
        and returns a configured StateGraph when called.
        """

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

        # Remove tools
        tool_names = self._project_tools.pop(project_id, [])
        for name in tool_names:
            if name in _tool_registry:
                del _tool_registry[name]
                deregistered.append(name)
                logger.info("Deregistered tool '%s' (project '%s')", name, project_id)

        # Remove graph
        graph_name = self._project_graphs.pop(project_id, None)
        if graph_name:
            logger.info("Deregistered graph '%s' (project '%s')", graph_name, project_id)
            deregistered.append(f"graph:{graph_name}")

        return deregistered

    # ================================================================
    # Redis Persistence
    # ================================================================

    async def _get_redis(self):
        """Get async Redis client from Router config."""
        try:
            import os

            import redis.asyncio as aioredis

            # Prefer explicit REDIS_URL env (always available in systemd .env)
            url = os.environ.get("REDIS_URL")
            if not url:
                config = get_core_config()
                url = config.redis.url
            return aioredis.from_url(url, decode_responses=True)
        except Exception as e:
            logger.warning("Redis not available for persistence: %s", e)
            return None

    async def _persist_registration(self, project_id: str, payload: dict):
        """Save registration payload to Redis for restart recovery."""
        r = await self._get_redis()
        if not r:
            return
        try:
            key = f"{_REDIS_PREFIX}:{project_id}"
            await r.set(key, json.dumps(payload, default=str))
            logger.debug("Persisted registration for '%s' to Redis", project_id)
        except Exception as e:
            logger.warning("Failed to persist registration to Redis: %s", e)
        finally:
            await r.aclose()

    async def _remove_persisted_registration(self, project_id: str):
        """Remove persisted registration from Redis."""
        r = await self._get_redis()
        if not r:
            return
        try:
            await r.delete(f"{_REDIS_PREFIX}:{project_id}")
            logger.debug("Removed persisted registration for '%s'", project_id)
        except Exception as e:
            logger.warning("Failed to remove registration from Redis: %s", e)
        finally:
            await r.aclose()

    async def restore_registrations(self):
        """Restore all project registrations from Redis.

        Called once during server startup to recover state after restart.
        """
        r = await self._get_redis()
        if not r:
            logger.warning("Redis not available — no registrations to restore")
            return

        try:
            keys = []
            async for key in r.scan_iter(f"{_REDIS_PREFIX}:*"):
                keys.append(key)

            if not keys:
                logger.info("No persisted registrations found in Redis")
                return

            logger.info("Restoring %d project registration(s) from Redis...", len(keys))

            for key in keys:
                project_id = key.split(":", 2)[-1]
                try:
                    raw = await r.get(key)
                    if not raw:
                        continue
                    payload = json.loads(raw)
                    params = RegisterToolsPayload(**payload)

                    # Deregister previous (idempotent)
                    if params.project_id in self._project_tools:
                        self._deregister_project(params.project_id)

                    # Re-create tools
                    registered_tools: list[str] = []
                    for tool_def in params.tools:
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

                    self._project_tools[params.project_id] = registered_tools

                    # Re-register graph
                    graph_name = None
                    if params.graph:
                        graph_name = self._register_graph(params.project_id, params.graph)

                    logger.info(
                        "Restored project '%s': %d tools, graph=%s",
                        project_id,
                        len(registered_tools),
                        graph_name or "none",
                    )
                except Exception as e:
                    logger.warning(
                        "Skipped restoring project '%s' (secrets may not be available yet): %s",
                        project_id,
                        e,
                    )
        except Exception as e:
            logger.error("Failed to scan Redis for registrations: %s", e)
        finally:
            await r.aclose()


__all__ = ["DispatcherService"]
