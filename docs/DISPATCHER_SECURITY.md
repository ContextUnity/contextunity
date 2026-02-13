# Dispatcher Agent Security

The Dispatcher Agent implements multi-layer security with tool-level access control and state persistence.

## Security Architecture

### Multi-Layer Security

1. **Service-Level**: ContextUnit SecurityScopes validation
2. **Graph-Level**: Security guard node enforces tool permissions
3. **Tool-Level**: Individual tool access control

```
Request → Service Security → Graph Security Guard → Tool Execution
           (ContextUnit)      (allowed/denied)        (if allowed)
```

## Tool-Level Access Control

### Allowed Tools (Whitelist)

Restrict agent to specific tools:

```python
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Store my preference"}],
    session_id="session_123",
    allowed_tools=["store_memory", "retrieve_memory"],  # Only these
)
```

**Behavior**:
- Empty list `[]`: All tools allowed (default)
- `["*"]`: All tools allowed (explicit)
- `["tool1", "tool2"]`: Only these tools allowed

### Denied Tools (Blacklist)

Block specific tools:

```python
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Search the web"}],
    session_id="session_123",
    denied_tools=["web_search"],  # Block this tool
)
```

**Behavior**:
- Blacklist takes precedence over whitelist
- If tool is in denied_tools, it's blocked regardless of allowed_tools

### Combined Usage

```python
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Use memory tools only"}],
    session_id="session_123",
    allowed_tools=["store_memory", "retrieve_memory", "get_cached_query"],
    denied_tools=["web_search", "file_write"],  # Extra safety
)
```

## Security Guard Node

The security guard node sits between the agent and tools, enforcing permissions:

1. **Tool Existence Check**: Verifies tool exists in system
2. **Blacklist Check**: Blocks denied tools
3. **Whitelist Check**: Verifies tool is in allowed list
4. **Error Response**: Returns security violation message if blocked

### Security Violation Handling

When a tool is blocked, the security guard returns an error message:

```
Security Violation: Access to tool 'web_search' is denied. 
Your ContextUnit does not have permission to use this tool. 
Allowed tools: ['store_memory', 'retrieve_memory'].
```

The agent receives this error and can:
- Explain the security restriction to the user
- Suggest alternative approaches
- Continue with allowed tools

## gRPC API Security

### Request Payload

```json
{
  "tenant_id": "tenant_abc",
  "messages": [{"role": "user", "content": "..."}],
  "session_id": "session_123",
  "allowed_tools": ["store_memory", "retrieve_memory"],
  "denied_tools": ["web_search"]
}
```

### Security Scopes

All requests require `dispatcher:execute` read scope:

```python
unit = ContextUnit(
    payload={...},
    security=SecurityScopes(
        read=["dispatcher:execute"]
    )
)
```

## State Persistence (Checkpointing)

### Redis Checkpointing

State is persisted in Redis for "always-active" agent behavior:

- **Key Format**: `checkpoint:dispatcher:{session_id}`
- **TTL**: 24 hours (configurable)
- **Multi-Instance**: Shared state across instances

### Session Recovery

State is automatically restored when using the same `session_id`:

```python
# First call - state saved
result1 = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Remember I like Python"}],
    session_id="user_123",
)

# Later call - state restored
result2 = await invoke_dispatcher(
    messages=[{"role": "user", "content": "What did I tell you?"}],
    session_id="user_123",  # Same session_id
)
```

## Security Best Practices

### 1. Principle of Least Privilege

Only grant access to tools that are needed:

```python
# ✅ GOOD: Minimal tool access
allowed_tools=["store_memory", "retrieve_memory"]

# ❌ BAD: Too permissive
allowed_tools=[]  # All tools (unless necessary)
```

### 2. Use Denylist for Extra Safety

Even with allowlist, use denylist for dangerous tools:

```python
allowed_tools=["store_memory", "retrieve_memory", "web_search"],
denied_tools=["file_write", "system_exec"]  # Extra safety
```

### 3. Tenant Isolation

Always use `tenant_id` for multi-tenant isolation:

```python
result = await invoke_dispatcher(
    messages=[...],
    session_id=f"{tenant_id}:{user_id}",  # Tenant-prefixed
    allowed_tools=tenant_allowed_tools[tenant_id],
)
```

### 4. Log Security Violations

Security violations are automatically logged:

```
WARNING: Security violation: 1 tool(s) blocked. Blocked: ['web_search']
```

Monitor these logs for security incidents.

## Examples

### Example 1: Read-Only Agent

```python
# Agent can only read, not write
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Get cached data"}],
    session_id="readonly_session",
    allowed_tools=[
        "get_cached_query",
        "retrieve_memory",
        "get_session_data",
    ],
)
```

### Example 2: Memory-Only Agent

```python
# Agent can only use memory tools
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Remember this"}],
    session_id="memory_session",
    allowed_tools=[
        "store_memory",
        "retrieve_memory",
        "cache_query_result",
        "get_cached_query",
    ],
    denied_tools=["web_search", "file_read", "file_write"],
)
```

### Example 3: Restricted Web Agent

```python
# Agent can search but not write files
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Search for Python"}],
    session_id="web_session",
    allowed_tools=["web_search", "get_cached_query"],
    denied_tools=["file_write", "system_exec"],
)
```

## Troubleshooting

### Tool Not Found

**Error**: `Error: Tool 'xyz' is not available in the system.`

**Solution**: Check tool name spelling, verify tool is registered

### Permission Denied

**Error**: `Security Violation: Access to tool 'xyz' is denied.`

**Solution**: 
1. Add tool to `allowed_tools` list
2. Remove tool from `denied_tools` list
3. Check if tool requires additional SecurityScopes

### State Not Persisting

**Problem**: State not restored between calls

**Solution**:
1. Verify Redis is running and accessible
2. Check Redis connection settings
3. Ensure same `session_id` is used
4. Check Redis TTL (default: 24 hours)

---

**Status**: ✅ Fully implemented with multi-layer security
