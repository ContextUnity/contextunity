# Dispatcher Agent Redis Memory & Caching

The Dispatcher Agent includes Redis-based memory and caching capabilities for improved performance and session continuity.

## Overview

The Redis memory system provides:
- **Query Result Caching**: Cache expensive query results for faster retrieval
- **Session Memory**: Store session-specific data that persists across tool calls
- **In-Memory Cache**: Fast in-memory cache with Redis backing for persistence
- **ContextUnit Governance**: Full compliance with security and tenant isolation

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│              Redis Memory Architecture                       │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────────────┐      ┌──────────────────┐           │
│  │  In-Memory Cache │◄────►│   Redis Store    │           │
│  │  (Fast Access)   │      │  (Persistence)   │           │
│  └──────────────────┘      └──────────────────┘           │
│         │                           │                       │
│         ▼                           ▼                       │
│  ┌──────────────────────────────────────────┐              │
│  │      Dispatcher Agent Tools              │              │
│  │  - store_memory                          │              │
│  │  - retrieve_memory                       │              │
│  │  - cache_query_result                    │              │
│  │  - get_cached_query                      │              │
│  │  - get_session_data                      │              │
│  │  - clear_memory                          │              │
│  └──────────────────────────────────────────┘              │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Memory Tools

### store_memory

Store a value in Redis memory for later retrieval within a session.

```python
result = await store_memory(
    key="user_preference",
    value="dark_mode",
    session_id="session_123",
    tenant_id="tenant_abc",  # Optional
    ttl_seconds=3600,  # 1 hour
)
```

**Use Cases**:
- User preferences
- Intermediate results
- Context from previous interactions

### retrieve_memory

Retrieve a previously stored memory value.

```python
result = await retrieve_memory(
    key="user_preference",
    session_id="session_123",
    tenant_id="tenant_abc",  # Optional
)
```

### cache_query_result

Cache expensive query results for faster future retrieval.

```python
result = await cache_query_result(
    query="What is the weather in Kyiv?",
    result="Sunny, 22°C",
    tenant_id="tenant_abc",  # Optional
    ttl_seconds=1800,  # 30 minutes
)
```

**Use Cases**:
- LLM responses
- API call results
- Expensive computations

### get_cached_query

Retrieve a cached query result.

```python
result = await get_cached_query(
    query="What is the weather in Kyiv?",
    tenant_id="tenant_abc",  # Optional
)
```

### get_session_data

Retrieve all session data.

```python
result = await get_session_data(
    session_id="session_123",
    tenant_id="tenant_abc",  # Optional
)
```

### clear_memory

Clear specific memory entries.

```python
result = await clear_memory(
    key="user_preference",
    session_id="session_123",
    tenant_id="tenant_abc",  # Optional
)
```

## Caching Strategies

### 1. Query Result Caching

**Strategy**: Cache expensive query results with appropriate TTL.

**When to Use**:
- Expensive LLM calls
- External API requests
- Complex computations
- Frequently repeated queries

**TTL Guidelines**:
- **Short (5-15 min)**: Real-time data, frequently changing
- **Medium (30-60 min)**: Query results, API responses
- **Long (1-24 hours)**: Stable reference data

**Example**:
```python
# Check cache first
cached = await get_cached_query(query="expensive_query")
if cached["found"]:
    return cached["result"]

# Execute expensive operation
result = await expensive_operation()

# Cache result
await cache_query_result(
    query="expensive_query",
    result=result,
    ttl_seconds=1800,  # 30 minutes
)
```

### 2. Session Memory

**Strategy**: Store session-specific data for continuity.

**When to Use**:
- User preferences
- Conversation context
- Intermediate workflow state
- User-specific settings

**TTL Guidelines**:
- **Default (1 hour)**: General session data
- **Long (24 hours)**: User preferences
- **Short (15 min)**: Temporary workflow state

**Example**:
```python
# Store user preference
await store_memory(
    key="preferred_language",
    value="uk",
    session_id=session_id,
    ttl_seconds=86400,  # 24 hours
)

# Retrieve later
pref = await retrieve_memory(
    key="preferred_language",
    session_id=session_id,
)
```

### 3. Settings Cache

**Strategy**: Cache configuration and settings.

**When to Use**:
- System configuration
- Tenant-specific settings
- Feature flags
- Model parameters

**TTL Guidelines**:
- **Long (1-24 hours)**: Stable configuration
- **Medium (30-60 min)**: Settings that may change

### 4. In-Memory Cache

**Strategy**: Fast in-memory cache with Redis backing.

**Benefits**:
- Ultra-fast access for hot data
- Redis persistence for durability
- Automatic eviction when full
- Redis sync for multi-instance deployments

## Security & Governance

### ContextUnit Compliance

All memory operations respect ContextUnit governance:

1. **Tenant Isolation**: Always use `tenant_id` when available
2. **Security Scopes**: Respect permission boundaries
3. **Provenance Tracking**: All operations tracked
4. **Data Sensitivity**: Never store sensitive data

### Data Sensitivity Rules

**NEVER Store**:
- Credentials, API keys, tokens
- Passwords or authentication data
- PII without explicit permission
- Sensitive business data without authorization

**Safe to Store**:
- User preferences (non-sensitive)
- Query results (non-sensitive)
- Configuration values
- Session context (non-sensitive)

### TTL Strategy

Always set appropriate TTL:
- Prevents stale data accumulation
- Respects data freshness requirements
- Reduces memory usage
- Improves cache hit rates

## Best Practices

### 1. Check Cache Before Expensive Operations

```python
# Always check cache first
cached = await get_cached_query(query)
if cached["found"]:
    return cached["result"]

# Only execute if not cached
result = await expensive_operation()
await cache_query_result(query, result)
```

### 2. Use Session Memory for Continuity

```python
# Store context at conversation start
await store_memory(
    key="conversation_context",
    value=json.dumps(context),
    session_id=session_id,
)

# Retrieve in later interactions
context_data = await retrieve_memory(
    key="conversation_context",
    session_id=session_id,
)
```

### 3. Set Appropriate TTL

```python
# Real-time data: short TTL
await cache_query_result(query, result, ttl_seconds=300)  # 5 min

# Query results: medium TTL
await cache_query_result(query, result, ttl_seconds=1800)  # 30 min

# Preferences: long TTL
await store_memory(key, value, ttl_seconds=86400)  # 24 hours
```

### 4. Clear Stale Data

```python
# Clear when data changes
await clear_memory(key="stale_data", session_id=session_id)

# Clear when user requests fresh data
if user_wants_fresh:
    await clear_memory(key="cached_result", session_id=session_id)
```

### 5. Handle Errors Gracefully

```python
try:
    cached = await get_cached_query(query)
    if cached["found"]:
        return cached["result"]
except Exception as e:
    logger.warning(f"Cache check failed: {e}")
    # Continue without cache - fail gracefully
```

## Configuration

### Redis Connection

Configure Redis in environment or config:

```bash
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=  # Optional
```

Or in `settings.toml`:

```toml
[redis]
host = "localhost"
port = 6379
db = 0
password = ""  # Optional
```

### Cache Limits

In-memory cache limits:
- Maximum entries: 1000 (configurable)
- Automatic eviction: LRU (Least Recently Used)
- Redis backing: Unlimited (subject to Redis limits)

## Integration with Other Tools

Redis memory tools work seamlessly with other dispatcher tools:

1. **Query Tools**: Cache query results
2. **API Tools**: Cache API responses
3. **LLM Tools**: Cache LLM responses
4. **Session Tools**: Store session state

## Performance Considerations

### Cache Hit Rates

Monitor cache hit rates:
- High hit rate (>80%): Good caching strategy
- Low hit rate (<50%): Review TTL and cache keys

### Memory Usage

- In-memory cache: Limited to 1000 entries
- Redis: Subject to Redis memory limits
- TTL: Prevents unbounded growth

### Latency

- In-memory: <1ms
- Redis: 1-5ms (network dependent)
- Fallback: Continue without cache if Redis unavailable

## Examples

### Complete Workflow

```python
# 1. Check cache for query
cached = await get_cached_query(query="user_query")
if cached["found"]:
    return cached["result"]

# 2. Check session memory for context
context = await retrieve_memory(
    key="conversation_context",
    session_id=session_id,
)

# 3. Execute query with context
result = await execute_query(query, context=context)

# 4. Cache result
await cache_query_result(
    query="user_query",
    result=result,
    ttl_seconds=1800,
)

# 5. Store context for next interaction
await store_memory(
    key="conversation_context",
    value=json.dumps(updated_context),
    session_id=session_id,
    ttl_seconds=3600,
)
```

## Troubleshooting

### Cache Not Working

1. Check Redis connection: `REDIS_HOST`, `REDIS_PORT`
2. Verify Redis is running: `redis-cli ping`
3. Check logs for connection errors
4. Verify TTL is not too short

### Memory Growing Too Fast

1. Review TTL values (may be too long)
2. Check for missing cache cleanup
3. Monitor Redis memory usage
4. Consider reducing cache size limits

### Stale Data

1. Reduce TTL for frequently changing data
2. Implement cache invalidation on data updates
3. Use versioned cache keys
4. Clear cache when data changes

---

**Status**: ✅ Fully implemented and integrated with Dispatcher Agent.
