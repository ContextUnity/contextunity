# How to Use Redis Memory Tools with Dispatcher Agent

This guide shows practical examples of using Redis memory tools in the Dispatcher Agent.

## Quick Start

### 1. Setup Redis

```bash
# Install Redis (if not already installed)
# Ubuntu/Debian:
sudo apt-get install redis-server

# macOS:
brew install redis

# Start Redis
redis-server

# Or use Docker:
docker run -d -p 6379:6379 redis:latest
```

### 2. Configure Redis Connection

```bash
# Environment variables
export REDIS_HOST=localhost
export REDIS_PORT=6379
export REDIS_DB=0
export REDIS_PASSWORD=  # Optional
```

Or in `settings.toml`:

```toml
[redis]
host = "localhost"
port = 6379
db = 0
password = ""  # Optional
```

### 3. Use Memory Tools

The memory tools are automatically available to the dispatcher agent. You can use them in two ways:

#### Option A: Direct Tool Usage (Python)

```python
from contextrouter.modules.tools.redis_memory import (
    store_memory,
    retrieve_memory,
    cache_query_result,
    get_cached_query,
)

# Store memory
await store_memory(
    key="user_preference",
    value="dark_mode",
    session_id="session_123",
    tenant_id="tenant_abc",
    ttl_seconds=3600,
)

# Retrieve memory
result = await retrieve_memory(
    key="user_preference",
    session_id="session_123",
    tenant_id="tenant_abc",
)
```

#### Option B: Through Dispatcher Agent (Natural Language)

```python
from contextrouter import invoke_dispatcher

# Ask agent to remember something
result = await invoke_dispatcher(
    messages=[{
        "role": "user",
        "content": "Remember that I prefer dark mode and Ukrainian language"
    }],
    session_id="session_123",
    platform="python",
)

# Later, ask agent to recall
result = await invoke_dispatcher(
    messages=[{
        "role": "user",
        "content": "What are my preferences?"
    }],
    session_id="session_123",
    platform="python",
)
```

## Common Use Cases

### 1. Caching Expensive Queries

**Problem**: LLM calls and API requests are expensive and slow.

**Solution**: Cache results for repeated queries.

```python
from contextrouter.modules.tools.redis_memory import get_cached_query, cache_query_result

async def get_weather(query: str) -> str:
    # Check cache first
    cached = await get_cached_query(query=query)
    
    if cached["found"]:
        print("Using cached result")
        return cached["result"]
    
    # Execute expensive operation
    result = await expensive_weather_api(query)
    
    # Cache for 30 minutes
    await cache_query_result(
        query=query,
        result=result,
        ttl_seconds=1800,
    )
    
    return result
```

### 2. Session Continuity

**Problem**: Agent forgets context between interactions.

**Solution**: Store conversation context in session memory.

```python
# First interaction
await store_memory(
    key="conversation_context",
    value=json.dumps({
        "user_name": "Oleksii",
        "topic": "Python async",
        "preferences": {"language": "uk"},
    }),
    session_id=session_id,
    ttl_seconds=3600,
)

# Later interaction - retrieve context
context = await retrieve_memory(
    key="conversation_context",
    session_id=session_id,
)

if context["found"]:
    context_data = json.loads(context["value"])
    # Use context_data to continue conversation
```

### 3. User Preferences

**Problem**: User has to repeat preferences every time.

**Solution**: Store preferences in session memory.

```python
# Store preferences
await store_memory(
    key="preferences",
    value=json.dumps({
        "language": "uk",
        "theme": "dark",
        "timezone": "Europe/Kyiv",
    }),
    session_id=session_id,
    ttl_seconds=86400,  # 24 hours
)

# Retrieve preferences
prefs = await retrieve_memory(key="preferences", session_id=session_id)
```

### 4. Multi-Step Workflow State

**Problem**: Complex workflows need to remember intermediate state.

**Solution**: Store workflow state in memory.

```python
# Step 1: Store initial state
await store_memory(
    key="workflow_state",
    value=json.dumps({
        "step": 1,
        "data": {"input": "..."},
    }),
    session_id=session_id,
    ttl_seconds=3600,
)

# Step 2: Update state
state = await retrieve_memory(key="workflow_state", session_id=session_id)
state_data = json.loads(state["value"])
state_data["step"] = 2
state_data["data"]["processed"] = "..."

await store_memory(
    key="workflow_state",
    value=json.dumps(state_data),
    session_id=session_id,
    ttl_seconds=3600,
)
```

## Using with Dispatcher Agent

The dispatcher agent automatically has access to all memory tools. You can instruct it to use them:

### Example 1: Remember User Preferences

```python
messages = [{
    "role": "user",
    "content": "Remember that I prefer dark mode, Ukrainian language, and detailed explanations. Confirm what you remembered."
}]

result = await invoke_dispatcher(
    messages=messages,
    session_id="user_session",
    platform="python",
)
```

### Example 2: Use Cached Results

```python
messages = [{
    "role": "user",
    "content": "What is the weather in Kyiv? Use cache if available to make it faster."
}]

result = await invoke_dispatcher(
    messages=messages,
    session_id="user_session",
    platform="python",
)
```

### Example 3: Continue Conversation with Context

```python
# First message
messages = [{
    "role": "user",
    "content": "I'm working on a Python project about async programming. Remember this context."
}]

result1 = await invoke_dispatcher(
    messages=messages,
    session_id="project_session",
    platform="python",
)

# Later message - agent should remember context
messages2 = [{
    "role": "user",
    "content": "What are the best practices for what I'm working on?"
}]

result2 = await invoke_dispatcher(
    messages=messages2,
    session_id="project_session",  # Same session!
    platform="python",
)
```

## Best Practices

### 1. Always Check Cache Before Expensive Operations

```python
# ✅ GOOD
cached = await get_cached_query(query)
if cached["found"]:
    return cached["result"]
result = await expensive_operation()
await cache_query_result(query, result)

# ❌ BAD
result = await expensive_operation()  # Always executes
await cache_query_result(query, result)
```

### 2. Use Appropriate TTL

```python
# Real-time data: short TTL
await cache_query_result(query, result, ttl_seconds=300)  # 5 min

# Query results: medium TTL
await cache_query_result(query, result, ttl_seconds=1800)  # 30 min

# Preferences: long TTL
await store_memory(key, value, ttl_seconds=86400)  # 24 hours
```

### 3. Always Include Tenant ID for Multi-Tenant

```python
# ✅ GOOD - tenant isolation
await store_memory(
    key="data",
    value="value",
    session_id=session_id,
    tenant_id=tenant_id,  # Important!
)

# ❌ BAD - no tenant isolation
await store_memory(key="data", value="value", session_id=session_id)
```

### 4. Never Cache Sensitive Data

```python
# ✅ GOOD - safe to cache
await cache_query_result(
    query="What is Python?",
    result="Python is a programming language...",
)

# ❌ BAD - never cache sensitive data
await cache_query_result(
    query="user_password",
    result="secret123",  # NEVER!
)
```

### 5. Clear Cache When Data Changes

```python
# User updates preference
await store_memory(
    key="preference",
    value="new_value",
    session_id=session_id,
)

# Clear related cache
await clear_memory(
    key="related_cache",
    session_id=session_id,
)
```

## Complete Example: Smart Assistant

```python
from contextrouter import invoke_dispatcher
import json

async def smart_assistant_example():
    session_id = "assistant_session"
    
    # First interaction: Learn about user
    messages1 = [{
        "role": "user",
        "content": "Hi! I'm Oleksii, I prefer dark mode, Ukrainian language, and I'm working on a Python project. Remember this."
    }]
    
    result1 = await invoke_dispatcher(
        messages=messages1,
        session_id=session_id,
        platform="python",
    )
    print("Agent:", result1["messages"][-1]["content"])
    
    # Second interaction: Agent should remember
    messages2 = [{
        "role": "user",
        "content": "What did you remember about me?"
    }]
    
    result2 = await invoke_dispatcher(
        messages=messages2,
        session_id=session_id,  # Same session!
        platform="python",
    )
    print("Agent:", result2["messages"][-1]["content"])
    
    # Third interaction: Use cached knowledge
    messages3 = [{
        "role": "user",
        "content": "What is async/await in Python? Use cache if you have this information."
    }]
    
    result3 = await invoke_dispatcher(
        messages=messages3,
        session_id=session_id,
        platform="python",
    )
    print("Agent:", result3["messages"][-1]["content"])

# Run
import asyncio
asyncio.run(smart_assistant_example())
```

## Troubleshooting

### Redis Not Connected

**Error**: `Failed to connect to Redis`

**Solution**:
```bash
# Check if Redis is running
redis-cli ping
# Should return: PONG

# Start Redis if not running
redis-server
```

### Cache Not Working

**Problem**: Cache operations return `{"success": False}`

**Solution**:
1. Check Redis connection settings
2. Verify Redis is accessible
3. Check logs for errors
4. Ensure TTL is not too short

### Memory Growing Too Fast

**Problem**: Redis memory usage increasing rapidly

**Solution**:
1. Review TTL values (may be too long)
2. Implement cache cleanup
3. Monitor cache size
4. Use appropriate TTL for each data type

## See Also

- `examples/dispatcher_redis_memory.py` - Complete working examples
- `docs/DISPATCHER_REDIS_MEMORY.md` - Detailed documentation
- `docs/CACHING_STRATEGIES.md` - Caching strategies guide
