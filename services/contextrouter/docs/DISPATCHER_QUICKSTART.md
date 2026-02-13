# Dispatcher Agent Quick Start

Quick guide to get started with the Dispatcher Agent and Redis Memory tools.

## Installation & Setup

### 1. Install Dependencies

```bash
# Redis (if not installed)
# Ubuntu/Debian:
sudo apt-get install redis-server

# macOS:
brew install redis

# Start Redis
redis-server
```

### 2. Configure Redis

```bash
# Set environment variables (or use .env file)
export REDIS_HOST=localhost
export REDIS_PORT=6379
```

## Basic Usage

### Example 1: Simple Agent Call

```python
from contextrouter import invoke_dispatcher

# Ask the agent a question
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "What tools are available?"}],
    session_id="my_session",
    platform="python",
)

print(result["messages"][-1]["content"])
```

### Example 2: Using Memory Tools Directly

```python
from contextrouter.modules.tools.redis_memory import (
    store_memory,
    retrieve_memory,
)

# Store something in memory
await store_memory(
    key="user_name",
    value="Oleksii",
    session_id="session_123",
    ttl_seconds=3600,  # 1 hour
)

# Retrieve it later
result = await retrieve_memory(
    key="user_name",
    session_id="session_123",
)
print(result["value"])  # "Oleksii"
```

### Example 3: Caching Expensive Queries

```python
from contextrouter.modules.tools.redis_memory import (
    get_cached_query,
    cache_query_result,
)

# Check cache first
cached = await get_cached_query(query="What is Python?")
if cached["found"]:
    print("Using cached result:", cached["result"])
else:
    # Execute expensive operation
    result = "Python is a programming language..."
    
    # Cache it
    await cache_query_result(
        query="What is Python?",
        result=result,
        ttl_seconds=1800,  # 30 minutes
    )
    print("Result:", result)
```

### Example 4: Agent with Memory

```python
from contextrouter import invoke_dispatcher

# Tell agent to remember something
result = await invoke_dispatcher(
    messages=[{
        "role": "user",
        "content": "Remember that I prefer dark mode and Ukrainian language"
    }],
    session_id="user_session",
    platform="python",
)

# Later, ask agent to recall
result = await invoke_dispatcher(
    messages=[{
        "role": "user",
        "content": "What are my preferences?"
    }],
    session_id="user_session",  # Same session!
    platform="python",
)
```

## Common Patterns

### Pattern 1: Cache Before Expensive Operation

```python
# Always check cache first
cached = await get_cached_query(query="expensive_query")
if cached["found"]:
    return cached["result"]

# Only execute if not cached
result = await expensive_operation()
await cache_query_result(query="expensive_query", result=result)
return result
```

### Pattern 2: Session Context

```python
# Store context at start
await store_memory(
    key="context",
    value=json.dumps({"user": "Oleksii", "topic": "Python"}),
    session_id=session_id,
)

# Retrieve in later interactions
context = await retrieve_memory(key="context", session_id=session_id)
if context["found"]:
    data = json.loads(context["value"])
    # Use data
```

### Pattern 3: Multi-Tenant Isolation

```python
# Always include tenant_id for isolation
await store_memory(
    key="data",
    value="value",
    session_id=session_id,
    tenant_id=tenant_id,  # Important!
)
```

## Available Memory Tools

| Tool | Purpose | Example |
|------|---------|---------|
| `store_memory` | Store session data | Store user preferences |
| `retrieve_memory` | Get stored data | Get user preferences |
| `cache_query_result` | Cache query results | Cache LLM responses |
| `get_cached_query` | Get cached query | Check before expensive op |
| `get_session_data` | Get all session data | Restore full context |
| `clear_memory` | Clear memory entries | Remove stale data |

## TTL Guidelines

- **5-15 min**: Real-time data, frequently changing
- **30-60 min**: Query results, API responses
- **1-24 hours**: User preferences, configuration

## Security Rules

✅ **DO**:
- Always use `tenant_id` for multi-tenant isolation
- Set appropriate TTL
- Cache non-sensitive data only

❌ **DON'T**:
- Never cache credentials, tokens, passwords
- Never cache PII without permission
- Never access other tenants' data

## Next Steps

- See `examples/dispatcher_redis_memory.py` for complete examples
- Read `docs/DISPATCHER_MEMORY_USAGE.md` for detailed guide
- Check `docs/CACHING_STRATEGIES.md` for advanced strategies
