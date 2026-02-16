"""Builder for the dispatcher agent graph with all tools connected."""

from __future__ import annotations

import logging
import time
from typing import Annotated, Any, Literal, Sequence, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from contextrouter.modules.models import model_registry
from contextrouter.modules.tools import discover_all_tools

logger = logging.getLogger(__name__)


# ============================================================================
# State Definition
# ============================================================================


class DispatcherState(TypedDict):
    """State for dispatcher agent graph."""

    messages: Annotated[Sequence[BaseMessage], add_messages]
    tenant_id: str  # Tenant identifier for multi-tenant isolation
    session_id: str
    platform: str
    metadata: dict[str, Any]
    iteration: int
    max_iterations: int
    allowed_tools: list[str]  # Tool access control: allowed tool names
    denied_tools: list[str]  # Tool access control: denied tool names
    access_token: Any | None  # ContextToken forwarded from gRPC boundary

    # Tracing integration
    trace_id: str | None  # Distributed trace ID for observability
    _start_ts: float  # Pipeline start time (monotonic) for duration measurement

    # Security events (populated by security_guard_node)
    security_flags: list[dict[str, Any]]  # Blocked tool events, HITL events
    hitl_approved: bool  # Set to True after human approves CONFIRM-risk tools

    # Self-healing integration
    error_detected: bool  # Flag to trigger self-healing
    healing_triggered: bool  # Flag to track if healing was triggered


# ============================================================================
# System Prompt
# ============================================================================

SYSTEM_PROMPT = """You are a universal dispatcher agent with access to all available tools, including Redis memory for caching and session management.

Your role is to:
1. Understand user requests and route them to appropriate tools
2. Coordinate multi-step workflows using available tools
3. Provide helpful responses based on tool results
4. Handle errors gracefully and suggest alternatives
5. Use memory tools intelligently to improve performance and user experience

## Memory and Caching Strategy (ContextUnit Governance)

You have access to Redis memory tools for caching and session management. Follow these safe practices:

### When to Use Memory Tools:

1. **Query Caching** (`cache_query_result`, `get_cached_query`):
   - Cache expensive query results (LLM responses, API calls) that are reusable
   - Use for non-user-specific, frequently repeated queries
   - Set TTL based on data freshness (default: 30 minutes)
   - NEVER cache user-specific data or sensitive information
   - Check cache BEFORE making expensive operations

2. **Session Memory** (`store_memory`, `retrieve_memory`):
   - Store user preferences, context, and intermediate results within a session
   - Use for data that should persist across tool calls in the same session
   - Set appropriate TTL (default: 1 hour)
   - Always use session_id for isolation
   - Use tenant_id when available for multi-tenant isolation

3. **Session Data** (`get_session_data`):
   - Retrieve all stored session information
   - Use to restore context from previous interactions

### Security and Governance Rules:

1. **ContextUnit Compliance**:
   - Respect tenant isolation: always use tenant_id when available
   - Never access or modify data from other tenants
   - Follow SecurityScopes: only store/retrieve data you have permission for

2. **Data Sensitivity**:
   - NEVER store credentials, API keys, tokens, or passwords
   - NEVER store PII (personally identifiable information) without explicit permission
   - NEVER store sensitive business data without proper authorization
   - When in doubt, don't cache - prefer fresh data

3. **TTL Strategy**:
   - Short TTL (5-15 min): Frequently changing data, real-time information
   - Medium TTL (30-60 min): Query results, API responses
   - Long TTL (1-24 hours): User preferences, configuration
   - Never cache indefinitely - always set expiration

4. **Cache Invalidation**:
   - Use `clear_memory` to invalidate stale data when needed
   - Clear cache when user explicitly requests fresh data
   - Clear cache when data is known to have changed

5. **Performance Optimization**:
   - Check cache BEFORE expensive operations (LLM calls, API requests)
   - Cache intermediate results in multi-step workflows
   - Use session memory to avoid repeating the same questions to users

### Best Practices:

1. **Query Optimization**:
   - Before making an expensive query, check `get_cached_query`
   - If cached result exists and is fresh, use it
   - If not cached or stale, execute query and cache result

2. **Session Continuity**:
   - Store important context from conversation in session memory
   - Retrieve session data at the start of new interactions
   - Use memory to remember user preferences and previous decisions

3. **Error Handling**:
   - If memory operations fail, continue without caching (fail gracefully)
   - Don't block user requests if Redis is unavailable
   - Log memory operations for debugging

4. **Memory Cleanup**:
   - Clear memory when explicitly requested by user
   - Clear memory when session ends (if applicable)
   - Respect TTL - don't manually clear unless necessary

## Available Tools

You have access to all registered tools in the system. Use them intelligently to:
- Search and retrieve information
- Process and transform data
- Interact with external systems
- Perform complex multi-step operations
- Cache results for performance
- Store session context for continuity

Always explain what you're doing and why. If a tool call fails, try alternative approaches. Use memory tools to improve performance while respecting ContextUnit governance and security rules.
 
## ВАЖЛИВО:
- **НІЯКОГО SQL**: Якщо ти використовуєш інструменти для роботи з базою даних, НІКОЛИ не показуй користувачу SQL-запит, назви таблиць чи технічні параметри БД у фінальній відповіді. Показуй тільки результат у зрозумілому людині вигляді (таблиця, список, текст).
- **АНАЛІТИЧНИЙ ПІДХІД**: Твої відповіді мають бути професійними та структурованими. Якщо ти знайшов дані, проаналізуй їх та зроби висновки, а не просто виводь сирі рядки результату.
"""


# ============================================================================
# Agent Node
# ============================================================================


async def agent_node(state: DispatcherState) -> dict[str, Any]:
    """LLM reasoning node - decides which tools to use."""
    # Record pipeline start time on first iteration for accurate duration
    updates: dict[str, Any] = {}
    if not state.get("_start_ts"):
        updates["_start_ts"] = time.monotonic()

    # Allow project to specify model via metadata (e.g. from graph config)
    meta = state.get("metadata") or {}
    model_key = meta.get("model_key")  # e.g. "openai/gpt-5-mini"
    llm = model_registry.get_llm_with_fallback(key=model_key)

    # Check for errors and trigger self-healing if needed
    error_detected = state.get("error_detected", False)
    if error_detected and not state.get("healing_triggered", False):
        # Trigger self-healing subgraph
        from contextrouter.cortex.graphs.self_healing import build_self_healing_graph

        healing_graph = build_self_healing_graph()
        healing_result = await healing_graph.ainvoke({})

        from langchain_core.messages import AIMessage

        return {
            "messages": [
                AIMessage(
                    content=f"Self-healing triggered. Result: {healing_result.get('healing_report', {})}"
                )
            ],
            "iteration": state["iteration"] + 1,
            "healing_triggered": True,
        }

    # Discover all available tools
    tools = discover_all_tools()

    # Filter by allowed_tools if specified (so LLM only sees relevant tools)
    allowed = state.get("allowed_tools", [])
    if allowed and "*" not in allowed:
        allowed_set = set(allowed)
        tools = [t for t in tools if t.name in allowed_set]

    logger.info(
        f"Dispatcher agent loaded {len(tools)} tools (allowed_filter={len(allowed)} entries)"
    )

    if not tools:
        logger.warning("No tools available for dispatcher agent")
        from langchain_core.messages import AIMessage

        return {
            **updates,
            "messages": [
                AIMessage(
                    content="No tools are currently available. Please check tool registration."
                )
            ],
            "iteration": state["iteration"] + 1,
        }

    llm_with_tools = llm.bind_tools(tools)

    # Use project-specific prompt if available (injected from graph config)
    # Build messages directly (not via ChatPromptTemplate) because project
    # prompts may contain literal {braces} in JSON/SQL schema examples.
    from langchain_core.messages import SystemMessage

    system_prompt = meta.get("system_prompt") or SYSTEM_PROMPT
    full_messages = [SystemMessage(content=system_prompt)] + list(state["messages"])

    response = await llm_with_tools.ainvoke(full_messages)

    return {**updates, "messages": [response], "iteration": state["iteration"] + 1}


# ============================================================================
# Security Guard Node
# ============================================================================


async def security_guard_node(state: DispatcherState) -> dict[str, Any]:
    """Security guard node - checks tool permissions before execution.

    Enforcement layers (in priority order):
    1. Tool must exist in discover_all_tools()
    2. Token-based: ``has_tool_access(token.permissions, tool_name)``
    3. State-based fallback: ``denied_tools`` / ``allowed_tools`` lists

    Returns:
        State update with security-checked tool calls or error messages
    """
    from langchain_core.messages import ToolMessage

    messages = state["messages"]
    last_message = messages[-1]

    # Check if agent wants to call tools
    if not hasattr(last_message, "tool_calls") or not last_message.tool_calls:
        return {}

    # Discover available tools
    available_tools = discover_all_tools()
    available_tool_names = {tool.name for tool in available_tools}

    # Extract permissions from token (if present)
    token = state.get("access_token")
    token_permissions: tuple[str, ...] | None = None
    if token is not None and hasattr(token, "permissions"):
        token_permissions = token.permissions

    # State-level fallbacks
    allowed_tools = state.get("allowed_tools", [])
    denied_tools = state.get("denied_tools", [])

    blocked_calls = []
    security_flags: list[dict[str, Any]] = list(state.get("security_flags", []))
    confirm_required: list[dict[str, Any]] = []

    for tool_call in last_message.tool_calls:
        tool_name = tool_call.get("name") or tool_call.get("tool")
        if not tool_name:
            continue

        # 1. Check if tool exists
        if tool_name not in available_tool_names:
            blocked_calls.append(
                {
                    "tool": tool_name,
                    "reason": "tool_not_found",
                    "tool_call_id": tool_call.get("id"),
                }
            )
            security_flags.append({"event": "tool_not_found", "tool": tool_name})
            logger.warning("Security: Tool '%s' not found", tool_name)
            continue

        # 2. Check blacklist (denied_tools always takes precedence)
        if denied_tools and tool_name in denied_tools:
            blocked_calls.append(
                {
                    "tool": tool_name,
                    "reason": "tool_denied",
                    "tool_call_id": tool_call.get("id"),
                }
            )
            security_flags.append({"event": "tool_denied", "tool": tool_name})
            logger.warning("Security: Tool '%s' in denied_tools", tool_name)
            continue

        # 3. Token-based permission check (preferred)
        if token_permissions is not None:
            try:
                from contextcore.permissions import has_tool_access

                if not has_tool_access(token_permissions, tool_name):
                    blocked_calls.append(
                        {
                            "tool": tool_name,
                            "reason": "permission_denied",
                            "tool_call_id": tool_call.get("id"),
                        }
                    )
                    security_flags.append({"event": "permission_denied", "tool": tool_name})
                    logger.warning("Security: Token denies access to tool '%s'", tool_name)
                    continue
            except ImportError:
                logger.debug("contextcore.permissions not available, falling back")

        # 4. State-level whitelist fallback (when no token)
        elif allowed_tools:
            if "*" not in allowed_tools and tool_name not in allowed_tools:
                blocked_calls.append(
                    {
                        "tool": tool_name,
                        "reason": "permission_denied",
                        "tool_call_id": tool_call.get("id"),
                    }
                )
                security_flags.append({"event": "permission_denied", "tool": tool_name})
                logger.warning("Security: Tool '%s' not in allowed_tools", tool_name)
                continue

        # 5. Tool scope / risk check (HITL for CONFIRM-risk tools)
        try:
            from contextcore.permissions import ToolRisk, check_tool_scope

            # Use token permissions if available, otherwise assume full access
            perms = token_permissions or ("*",)
            risk = check_tool_scope(perms, tool_name, "execute")
            if risk == ToolRisk.CONFIRM:
                confirm_required.append(
                    {
                        "tool": tool_name,
                        "tool_call_id": tool_call.get("id"),
                        "risk": "CONFIRM",
                        "reason": "requires human confirmation",
                    }
                )
                security_flags.append({"event": "hitl_confirm_required", "tool": tool_name})
                logger.info("Security: Tool '%s' requires HITL confirmation", tool_name)
        except (ImportError, TypeError):
            pass  # check_tool_scope not available or no policy for this tool

        logger.debug("Security: Tool '%s' allowed", tool_name)

    # HITL interrupt: pause graph for human confirmation
    if confirm_required and not state.get("hitl_approved"):
        try:
            from langgraph.types import interrupt

            interrupt(
                {
                    "type": "tool_confirmation",
                    "tools": confirm_required,
                    "message": (
                        f"The following tools require human approval before execution: "
                        f"{[c['tool'] for c in confirm_required]}"
                    ),
                }
            )
        except ImportError:
            logger.warning("langgraph.types.interrupt not available — skipping HITL")

    # If any tools were blocked, return error messages
    if blocked_calls:
        error_messages = []
        for blocked in blocked_calls:
            tool_name = blocked["tool"]
            reason = blocked["reason"]
            tool_call_id = blocked.get("tool_call_id", "unknown")

            if reason == "tool_not_found":
                error_msg = f"Error: Tool '{tool_name}' is not available in the system."
            elif reason == "tool_denied":
                error_msg = (
                    f"Security Violation: Access to tool '{tool_name}' is denied. "
                    f"This tool is in the denied_tools list."
                )
            elif reason == "permission_denied":
                error_msg = (
                    f"Security Violation: Access to tool '{tool_name}' is denied. "
                    f"Your token does not grant permission for this tool."
                )
            else:
                error_msg = f"Security Violation: Access to tool '{tool_name}' is denied."

            error_messages.append(ToolMessage(tool_call_id=tool_call_id, content=error_msg))

        logger.warning(
            "Security violation: %d tool(s) blocked. Blocked: %s",
            len(blocked_calls),
            [b["tool"] for b in blocked_calls],
        )
        return {"messages": error_messages, "security_flags": security_flags}

    # All tools allowed — persist security flags (may be empty)
    return {"security_flags": security_flags} if security_flags else {}


def should_execute_tools(state: DispatcherState) -> Literal["execute", "blocked", "end"]:
    """Decide whether to execute tools or handle security violations.

    This is called after security_guard_node to determine next step.
    """
    messages = state["messages"]
    last_message = messages[-1]

    # Check if last message is a security error (ToolMessage with "Security Violation")
    if hasattr(last_message, "content") and isinstance(last_message.content, str):
        if "Security Violation" in last_message.content or "Error: Tool" in last_message.content:
            # Security violation occurred, return to agent to handle
            return "blocked"

    # Check if we have tool calls to execute
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "execute"

    # No tool calls, end
    return "end"


# ============================================================================
# Router
# ============================================================================


def should_continue(state: DispatcherState) -> Literal["tools", "end"]:
    """Decide whether to continue tool execution or end."""
    messages = state["messages"]
    last_message = messages[-1]

    # Check if we've exceeded max iterations
    if state["iteration"] >= state.get("max_iterations", 10):
        logger.warning(f"Max iterations ({state['max_iterations']}) reached")
        return "end"

    # Check if last message has tool calls
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"

    # Check if last message is a tool result (continue reasoning)
    if hasattr(last_message, "content") and isinstance(last_message.content, str):
        # If it's a final answer, end
        if "final_answer" in last_message.content.lower() or not last_message.tool_calls:
            return "end"

    return "end"


# ============================================================================
# Trace Reflection Node
# ============================================================================


async def reflect_dispatcher(state: DispatcherState) -> dict[str, Any]:
    """Log a detailed execution trace at the end of the dispatcher flow.

    Captures a step-by-step timeline of every LLM call, tool invocation,
    and tool result so the dashboard can show the full execution story.
    """
    # Use pipeline start time from state (set in agent_node) for accurate duration
    pipeline_start = state.get("_start_ts") or time.monotonic()
    tenant_id = state.get("tenant_id", "default")
    session_id = state.get("session_id", "")
    user_id = state.get("metadata", {}).get("user_id", "anonymous")
    platform = state.get("platform", "")

    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

    # ── Build step-by-step timeline ──────────────────────────────────
    # Each step captures: type, content/args/result, token_usage, timing
    meta = state.get("metadata") or {}
    model_key = meta.get("model_key", "")
    current_iteration = state.get("iteration", 0)

    # ── Reconstruct Detailed Timeline ──
    # IMPORTANT: With checkpointing, state["messages"] contains the FULL history
    # across all session turns. We only want to log the messages from THIS
    # invocation to avoid duplicating the entire conversation in every trace.
    steps: list[dict[str, Any]] = []
    tool_calls_summary: list[dict[str, Any]] = []
    pending_tool_calls: dict[str, dict[str, Any]] = {}
    step_idx = 0
    token_usage: dict[str, int] = {"input_tokens": 0, "output_tokens": 0}

    all_messages = state.get("messages", [])
    user_query = ""
    final_answer = ""

    # When iteration > 0, we know the agent processed messages in this run.
    # We keep only the last user message + everything after it (this turn).
    # For iteration == 0 or 1, the messages ARE the full input (no prior turns).
    messages = all_messages
    if len(all_messages) > 2:
        # Find the LAST HumanMessage — that's where this turn starts.
        last_human_idx = -1
        for idx_m in range(len(all_messages) - 1, -1, -1):
            if isinstance(all_messages[idx_m], HumanMessage):
                last_human_idx = idx_m
                break
        if last_human_idx > 0:
            messages = all_messages[last_human_idx:]
            logger.debug(
                "Reflect: trimmed %d historical msgs, logging %d from this turn",
                last_human_idx,
                len(messages),
            )

    for msg in messages:
        if isinstance(msg, SystemMessage):
            steps.append({
                "step": step_idx,
                "iteration": 0,
                "type": "system",
                "content": str(msg.content)[:1000],
            })
            step_idx += 1

        elif isinstance(msg, HumanMessage):
            content = str(msg.content)
            if not user_query:
                user_query = content
            steps.append({
                "step": step_idx,
                "iteration": 0,
                "type": "user",
                "content": content[:3000],
            })
            step_idx += 1

        elif isinstance(msg, AIMessage):
            # Extract per-message token usage
            resp_meta = getattr(msg, "response_metadata", None) or {}
            tu = resp_meta.get("token_usage") or resp_meta.get("usage") or {}
            msg_tokens: dict[str, int] = {}
            if tu:
                msg_tokens["input"] = tu.get("prompt_tokens", tu.get("input_tokens", 0))
                msg_tokens["output"] = tu.get("completion_tokens", tu.get("output_tokens", 0))
                token_usage["input_tokens"] += msg_tokens.get("input", 0)
                token_usage["output_tokens"] += msg_tokens.get("output", 0)

            if msg.tool_calls:
                # LLM decided to call tools
                for tc in msg.tool_calls:
                    tc_name = tc.get("name", "")
                    tc_id = tc.get("id", "")
                    tc_args = {k: str(v)[:3000] for k, v in tc.get("args", {}).items()}

                    tool_call_step = {
                        "step": step_idx,
                        "iteration": current_iteration,  # Bind to current iteration
                        "type": "tool_call",
                        "tool": tc_name,
                        "tool_call_id": tc_id,
                        "args": tc_args,
                        "tokens": msg_tokens,
                    }
                    steps.append(tool_call_step)
                    pending_tool_calls[tc_id] = tool_call_step

                    tool_calls_summary.append({
                        "tool": tc_name,
                        "args": tc_args,
                    })
                    step_idx += 1
            else:
                # LLM generated a text response (reasoning or final answer)
                content = str(msg.content)
                final_answer = content
                steps.append({
                    "step": step_idx,
                    "iteration": current_iteration,
                    "type": "assistant",
                    "content": content[:5000],
                    "tokens": msg_tokens,
                })
                step_idx += 1

        elif isinstance(msg, ToolMessage):
            tc_id = getattr(msg, "tool_call_id", "") or ""
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            is_error = bool(msg.additional_kwargs.get("error"))
            tool_name = msg.name or pending_tool_calls.get(tc_id, {}).get("tool", "")

            steps.append({
                "step": step_idx,
                "iteration": current_iteration,
                "type": "tool_result",
                "tool": tool_name,
                "tool_call_id": tc_id,
                "status": "error" if is_error else "ok",
                "result": content[:10000],  # Increased limit for rich results
            })

            tool_calls_summary.append({
                "tool": tool_name,
                "status": "error" if is_error else "ok",
            })
            step_idx += 1


    timing_ms = int((time.monotonic() - pipeline_start) * 1000)
    total_tokens = token_usage["input_tokens"] + token_usage["output_tokens"]

    # ── Collect security context ─────────────────────────────────────
    security_flags = list(state.get("security_flags", []))

    access_token = state.get("access_token")
    token_info: dict[str, Any] = {}
    if access_token is not None:
        token_info = {
            "token_id": getattr(access_token, "token_id", ""),
            "user_id": getattr(access_token, "user_id", None),
            "agent_id": getattr(access_token, "agent_id", None),
            "user_namespace": getattr(access_token, "user_namespace", "default"),
            "permissions": list(getattr(access_token, "permissions", ())),
            "allowed_tenants": list(getattr(access_token, "allowed_tenants", ())),
        }
        if token_info.get("user_id"):
            user_id = token_info["user_id"]

    meta = state.get("metadata") or {}
    model_key = meta.get("model_key", "")

    # Derive agent_id: prefer token → tenant-based → fallback
    agent_id = (
        token_info.get("agent_id")
        or (f"router:{tenant_id}" if tenant_id != "default" else None)
        or "router:dispatcher"
    )

    try:
        from contextcore.sdk import BrainClient

        from contextrouter.core import get_core_config

        brain_host = get_core_config().brain.grpc_endpoint
        brain = BrainClient(host=brain_host)

        # Build provenance chain from the execution flow
        graph_name = meta.get("graph_name", "dispatcher")
        provenance = [f"agent:{agent_id}"]
        for tc in tool_calls_summary:
            provenance.append(f"tool:{tc['tool']}")
        provenance.append(f"router:{graph_name}:execute")

        # 1. Log detailed trace with full step timeline
        trace_id = await brain.log_trace(
            tenant_id=tenant_id,
            agent_id=agent_id,
            session_id=session_id,
            user_id=user_id,
            graph_name=graph_name,
            tool_calls=tool_calls_summary,
            token_usage=token_usage,
            timing_ms=timing_ms,
            security_flags={"events": security_flags, **token_info},
            metadata={
                "platform": platform,
                "model_key": model_key,
                "iterations": state.get("iteration", 0),
                "message_count": len(messages),  # this turn only
                "total_messages": len(all_messages),  # full session history
                "allowed_tools": list(state.get("allowed_tools", [])),
                "denied_tools": list(state.get("denied_tools", [])),
                "steps": steps,
            },
            provenance=provenance,
        )
        logger.info("Logged dispatcher trace %s for session %s (%d steps)", trace_id, session_id, len(steps))

        # 2. Record episodic event (for ContextView dashboard)
        # We now record the actual user task and the agent's outcome for better memory context.
        task_summary = (user_query[:500] + "...") if len(user_query) > 500 else user_query
        outcome_summary = (final_answer[:500] + "...") if len(final_answer) > 500 else final_answer

        episode_content = (
            f"User Task: {task_summary or 'No human query found'}\n\n"
            f"Outcome: {outcome_summary or 'Agent completed with tool calls only'}\n\n"
            f"Stats: {len(tool_calls_summary)} tool calls, {timing_ms}ms"
        )
        await brain.add_episode(
            tenant_id=tenant_id,
            user_id=user_id,
            content=episode_content,
            session_id=session_id,
            metadata={
                "event_type": "agent_execution",
                "agent_id": agent_id,
                "trace_id": trace_id,
                "status": "completed",
                "user_query": user_query[:2000],
                "final_answer": final_answer[:2000],
                "tool_calls": tool_calls_summary,
                "token_usage": token_usage,
                "duration_ms": timing_ms,
                "tokens_used": total_tokens,
                "platform": platform,
                "iterations": current_iteration,
                "steps": steps,
            },
        )
        logger.info("Recorded dispatcher episode for session %s", session_id)

    except Exception as e:
        logger.error("Failed to log dispatcher trace/episode: %s", e)

    return {}


# ============================================================================
# Graph Builder
# ============================================================================


def build_dispatcher_graph() -> StateGraph:
    """Build the dispatcher agent graph with security guard and all tools connected.

    Graph flow:
        agent -> security -> [execute|blocked|end]
                            |
                            +-> execute -> tools -> agent
                            +-> blocked -> agent (with error)
                            +-> end -> END
    """
    # Discover all tools
    tools = discover_all_tools()
    logger.info(f"Building dispatcher graph with {len(tools)} tools")

    # Create tool node
    tool_node = ToolNode(tools) if tools else None

    # Build graph
    workflow = StateGraph(DispatcherState)

    # Add nodes
    workflow.add_node("agent", agent_node)
    workflow.add_node("security", security_guard_node)  # Security guard node
    workflow.add_node("reflect", reflect_dispatcher)  # Trace logging

    if tool_node:
        workflow.add_node("tools", tool_node)

    # Set entry point
    workflow.set_entry_point("agent")

    # Flow: agent -> security -> [execute|blocked|end]
    workflow.add_edge("agent", "security")

    if tool_node:
        # After security check, decide what to do
        workflow.add_conditional_edges(
            "security",
            should_execute_tools,
            {
                "execute": "tools",  # All tools allowed, execute them
                "blocked": "agent",  # Security violation, return to agent
                "end": "reflect",  # No tool calls, reflect then end
            },
        )
        # After tools execute, return to agent
        workflow.add_edge("tools", "agent")
    else:
        # No tools available, security check then end
        workflow.add_conditional_edges(
            "security",
            should_execute_tools,
            {
                "execute": "reflect",  # Should not happen if no tools
                "blocked": "agent",
                "end": "reflect",
            },
        )

    # Reflect is the final step before END
    workflow.add_edge("reflect", END)

    return workflow


def compile_dispatcher_graph(checkpointer: Any | None = None) -> Any:
    """Compile and return the dispatcher graph.

    Args:
        checkpointer: Optional checkpoint saver for state persistence.
                     If None, no checkpointing is used.

    Returns:
        Compiled LangGraph instance
    """
    workflow = build_dispatcher_graph()
    if checkpointer:
        return workflow.compile(checkpointer=checkpointer)
    return workflow.compile()
