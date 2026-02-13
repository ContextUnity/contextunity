# Analysis: Secure Dispatcher Recommendations

Analysis of colleague's recommendations for "Secure OpenClaw" implementation and comparison with current architecture.

## Current Implementation Status

### ✅ Already Implemented

1. **gRPC Service**: `ExecuteDispatcher` and `StreamDispatcher` methods exist
2. **ContextUnit Protocol**: All requests/responses use ContextUnit
3. **SecurityScopes**: Basic scope checking at service level (`dispatcher:execute`)
4. **Tool Discovery**: Automatic tool discovery system
5. **Redis Memory**: Memory tools for caching and session management

### ❌ Missing (from recommendations)

1. **Tool-Level Security**: No per-tool permission checking in graph
2. **Security Guard Node**: No security node in graph execution flow
3. **Checkpointing**: No persistent state storage (Brain/Redis checkpointing)
4. **Tool Allowlist**: No `allowed_tools` in ContextUnit payload
5. **Security Violation Handling**: No structured security error responses

## Recommendation Analysis

### 1. Protocol Changes

**Recommendation**: New `DispatchRequest`/`DispatchResponse` messages

**Current State**: Already have `ExecuteDispatcher`/`StreamDispatcher` using ContextUnit

**Analysis**:
- ✅ **Keep ContextUnit**: Current approach is better - uses standard ContextUnit protocol
- ❌ **Don't add new messages**: Would break consistency with other services
- ✅ **Enhance payload**: Add `allowed_tools` to payload structure

**Recommendation**: Keep current proto, enhance payload models

### 2. Brain Checkpointing

**Recommendation**: `BrainCheckpointSaver` for persistent state

**Current State**: No checkpointing implemented

**Analysis**:
- ✅ **Good idea**: Needed for "always-active" agent persistence
- ✅ **Use Redis as primary**: Faster than Brain for checkpointing
- ✅ **Brain as backup**: Use Brain for long-term state storage
- ⚠️ **Implementation**: Need to check LangGraph checkpointing API

**Recommendation**: Implement Redis-based checkpointing first, add Brain later

### 3. Security Guard Node

**Recommendation**: Add `_security_guard` node in graph

**Current State**: Security checked at service level, not in graph

**Analysis**:
- ✅ **Excellent idea**: Tool-level security enforcement
- ✅ **Graph-level enforcement**: More secure than service-level only
- ⚠️ **Performance**: Adds one node to execution path
- ✅ **Better UX**: Agent can explain security violations

**Recommendation**: Implement security guard node

### 4. ContextDispatcher Class

**Recommendation**: New `ContextDispatcher` class

**Current State**: `DispatcherService` (gRPC) + `DispatcherService` (singleton)

**Analysis**:
- ⚠️ **Naming conflict**: Already have `DispatcherService`
- ✅ **Unified class**: Good idea to combine gRPC + Python API
- ✅ **Better organization**: Single entry point for all dispatcher operations

**Recommendation**: Refactor existing services into unified `SecureDispatcher` class

## Proposed Implementation Plan

### Phase 1: Tool-Level Security (High Priority)

**Goal**: Add security guard node to graph for tool-level permission checking

**Changes**:
1. Add `allowed_tools` to `DispatcherState`
2. Create `security_guard_node` function
3. Insert security node between agent and tools
4. Add tool permission metadata

**Files to modify**:
- `cortex/graphs/dispatcher_agent/builder.py` - Add security node
- `service/payloads.py` - Add `allowed_tools` to payload
- `service/dispatcher_service.py` - Extract `allowed_tools` from ContextUnit

### Phase 2: Checkpointing (Medium Priority)

**Goal**: Persistent state storage for "always-active" agent

**Changes**:
1. Create `RedisCheckpointSaver` (LangGraph checkpoint interface)
2. Add checkpointing to graph compilation
3. Support state restoration on restart

**Files to create**:
- `cortex/checkpointing/redis_saver.py` - Redis checkpoint saver
- `cortex/checkpointing/brain_saver.py` - Brain checkpoint saver (optional)

### Phase 3: Enhanced Security (High Priority)

**Goal**: Tool-level permission system

**Changes**:
1. Add tool permission metadata
2. Implement tool allowlist/denylist
3. Add security violation logging
4. Structured security error responses

**Files to modify**:
- `modules/tools/__init__.py` - Add permission metadata
- `cortex/graphs/dispatcher_agent/builder.py` - Security guard logic

## Detailed Comparison

### Security Model

| Aspect | Current | Recommended | Best Approach |
|--------|---------|-------------|---------------|
| **Service-level** | ✅ Yes | ✅ Yes | ✅ Keep |
| **Graph-level** | ❌ No | ✅ Yes | ✅ Add |
| **Tool-level** | ❌ No | ✅ Yes | ✅ Add |
| **ContextUnit** | ✅ Yes | ✅ Yes | ✅ Keep |
| **SecurityScopes** | ✅ Basic | ✅ Enhanced | ✅ Enhance |

### Checkpointing

| Aspect | Current | Recommended | Best Approach |
|--------|---------|-------------|---------------|
| **State persistence** | ❌ No | ✅ Brain | ✅ Redis + Brain |
| **Session recovery** | ❌ No | ✅ Yes | ✅ Implement |
| **Multi-instance** | ❌ No | ✅ Yes | ✅ Redis |

### Architecture

| Aspect | Current | Recommended | Best Approach |
|--------|---------|-------------|---------------|
| **gRPC Service** | ✅ Separate | ✅ Unified | ✅ Refactor |
| **Python API** | ✅ Separate | ✅ Unified | ✅ Refactor |
| **Checkpointing** | ❌ No | ✅ Brain | ✅ Redis primary |

## Recommended Implementation

### 1. Enhanced Security Guard Node

```python
async def security_guard_node(state: DispatcherState) -> dict[str, Any]:
    """Security guard node - checks tool permissions before execution."""
    messages = state["messages"]
    last_message = messages[-1]
    
    # Get allowed tools from ContextUnit (passed via metadata)
    allowed_tools = state.get("metadata", {}).get("allowed_tools", [])
    security_scopes = state.get("metadata", {}).get("security_scopes", {})
    
    # Check if agent wants to call tools
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        blocked_calls = []
        allowed_calls = []
        
        for tool_call in last_message.tool_calls:
            tool_name = tool_call.get("name")
            
            # Check if tool exists
            tools = discover_all_tools()
            tool_names = [t.name for t in tools]
            if tool_name not in tool_names:
                blocked_calls.append({
                    "tool": tool_name,
                    "reason": "tool_not_found",
                })
                continue
            
            # Check permission
            if allowed_tools and tool_name not in allowed_tools and "*" not in allowed_tools:
                blocked_calls.append({
                    "tool": tool_name,
                    "reason": "permission_denied",
                })
                continue
            
            # Check SecurityScopes if tool requires specific scopes
            # (Future: tool-level scope requirements)
            
            allowed_calls.append(tool_call)
        
        # If any blocked, return error message
        if blocked_calls:
            from langchain_core.messages import ToolMessage
            
            error_messages = []
            for blocked in blocked_calls:
                error_messages.append(
                    ToolMessage(
                        tool_call_id=blocked["tool"],
                        content=f"Security Violation: Access to {blocked['tool']} denied. Reason: {blocked['reason']}",
                    )
                )
            
            return {"messages": error_messages}
    
    # All checks passed, continue
    return state
```

### 2. Enhanced Graph with Security

```python
def build_dispatcher_graph() -> StateGraph:
    """Build dispatcher graph with security guard."""
    tools = discover_all_tools()
    tool_node = ToolNode(tools) if tools else None
    
    workflow = StateGraph(DispatcherState)
    
    # Add nodes
    workflow.add_node("agent", agent_node)
    workflow.add_node("security", security_guard_node)  # NEW
    if tool_node:
        workflow.add_node("tools", tool_node)
    
    # Flow: agent -> security -> tools -> agent
    workflow.set_entry_point("agent")
    workflow.add_edge("agent", "security")
    
    if tool_node:
        workflow.add_conditional_edges(
            "security",
            should_execute_tools,  # Check if tools should execute
            {
                "execute": "tools",
                "blocked": "agent",  # Return error to agent
                "end": END,
            },
        )
        workflow.add_edge("tools", "agent")
    else:
        workflow.add_edge("security", END)
    
    return workflow
```

### 3. Enhanced Payload with Tool Permissions

```python
class ExecuteDispatcherPayload(BaseModel):
    """Enhanced payload with tool permissions."""
    
    tenant_id: str
    messages: list[MessagePayload]
    session_id: str = "default"
    platform: str = "grpc"
    max_iterations: int = 10
    metadata: dict[str, Any] = Field(default_factory=dict)
    
    # NEW: Tool permissions
    allowed_tools: list[str] = Field(
        default_factory=list,
        description="List of allowed tool names. Empty = all tools, ['*'] = all tools",
    )
    denied_tools: list[str] = Field(
        default_factory=list,
        description="List of denied tool names (blacklist)",
    )
```

### 4. Checkpointing Integration

```python
from langgraph.checkpoint.base import BaseCheckpointSaver
from contextrouter.modules.providers.redis import RedisProvider

class RedisCheckpointSaver(BaseCheckpointSaver):
    """Redis-based checkpoint saver for LangGraph."""
    
    def __init__(self, redis: RedisProvider):
        self.redis = redis
    
    async def put(self, config, checkpoint, metadata):
        """Save checkpoint to Redis."""
        thread_id = config["configurable"]["thread_id"]
        key = f"checkpoint:dispatcher:{thread_id}"
        
        # Serialize checkpoint
        import json
        data = json.dumps({
            "checkpoint": checkpoint,
            "metadata": metadata,
        })
        
        await self.redis.set(key, data, ex=86400)  # 24 hours
    
    async def get(self, config):
        """Get checkpoint from Redis."""
        thread_id = config["configurable"]["thread_id"]
        key = f"checkpoint:dispatcher:{thread_id}"
        
        data_str = await self.redis.get(key)
        if not data_str:
            return None
        
        import json
        data = json.loads(data_str)
        return data["checkpoint"]
```

## Key Differences from Recommendations

### 1. Protocol: Keep ContextUnit

**Recommendation**: New `DispatchRequest`/`DispatchResponse`

**Our Approach**: ✅ Keep ContextUnit, enhance payload

**Reason**: Consistency with ContextUnity ecosystem, already implemented

### 2. Checkpointing: Redis First

**Recommendation**: Brain checkpointing

**Our Approach**: ✅ Redis primary, Brain optional

**Reason**: 
- Redis is faster for checkpointing
- Already have Redis infrastructure
- Brain can be used for long-term storage

### 3. Security: Multi-Layer

**Recommendation**: Security guard node

**Our Approach**: ✅ Service-level + Graph-level + Tool-level

**Reason**: Defense in depth, better security

## Implementation Priority

### 🔴 High Priority (Security)

1. **Security Guard Node**: Add to graph immediately
2. **Tool Permissions**: Add `allowed_tools` to payload
3. **Security Violation Handling**: Structured error responses

### 🟡 Medium Priority (Persistence)

4. **Redis Checkpointing**: For state persistence
5. **Session Recovery**: Restore state on restart

### 🟢 Low Priority (Enhancement)

6. **Brain Checkpointing**: Long-term storage
7. **Tool Metadata**: Permission requirements per tool

## Conclusion

**Recommendations are excellent** but need adaptation:

1. ✅ **Keep ContextUnit protocol** (don't add new messages)
2. ✅ **Add security guard node** (excellent idea)
3. ✅ **Use Redis for checkpointing** (faster than Brain)
4. ✅ **Enhance payload models** (add tool permissions)
5. ✅ **Multi-layer security** (service + graph + tool level)

**Next Steps**: Implement security guard node and tool-level permissions as highest priority.
