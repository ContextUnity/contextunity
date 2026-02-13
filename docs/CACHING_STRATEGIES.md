# Caching Strategies for Dispatcher Agent

This document outlines best practices and strategies for caching in the Dispatcher Agent system.

## Overview

The Dispatcher Agent uses a multi-layer caching strategy:
1. **In-Memory Cache**: Fast access for hot data
2. **Redis Cache**: Persistent cache with TTL
3. **Query Result Cache**: Expensive operation results
4. **Session Cache**: Session-specific data
5. **Settings Cache**: Configuration values

## Cache Layers

### 1. In-Memory Cache (L1)

**Purpose**: Ultra-fast access for frequently used data

**Characteristics**:
- Size limit: 1000 entries (configurable)
- Eviction: LRU (Least Recently Used)
- Latency: <1ms
- Persistence: None (lost on restart)

**Use Cases**:
- Hot query results
- Frequently accessed settings
- Active session data
- Tool discovery results

**Implementation**:
```python
from contextrouter.cortex.services.cache import get_query_cache

cache = get_query_cache()
result = await cache.get("query_key")
await cache.set("query_key", result, ttl_seconds=1800)
```

### 2. Redis Cache (L2)

**Purpose**: Persistent cache with TTL and multi-instance support

**Characteristics**:
- Persistence: Yes (survives restarts)
- TTL: Configurable per entry
- Latency: 1-5ms (network dependent)
- Multi-instance: Shared across instances

**Use Cases**:
- Query results that should persist
- Session data across instances
- Configuration that changes infrequently
- Tool results that are expensive to compute

**Implementation**:
```python
from contextrouter.modules.tools.redis_memory import cache_query_result, get_cached_query

# Check cache
cached = await get_cached_query(query="expensive_query")
if cached["found"]:
    return cached["result"]

# Cache result
await cache_query_result(
    query="expensive_query",
    result=result,
    ttl_seconds=1800,
)
```

## Caching Strategies by Use Case

### 1. Query Result Caching

**Strategy**: Cache expensive query results with hash-based keys

**Key Generation**:
```python
query_hash = hashlib.sha256(query.encode()).hexdigest()[:16]
cache_key = f"query:{tenant_id}:{query_hash}"
```

**TTL Guidelines**:
- **Real-time data**: 5-15 minutes
- **Query results**: 30-60 minutes
- **Reference data**: 1-24 hours

**Example**:
```python
# Before expensive operation
cached = await get_cached_query(query="user_query")
if cached["found"]:
    return cached["result"]

# Execute and cache
result = await expensive_llm_call(query)
await cache_query_result(
    query="user_query",
    result=result,
    ttl_seconds=1800,  # 30 minutes
)
```

### 2. Session Memory

**Strategy**: Store session-specific data for continuity

**Key Generation**:
```python
memory_key = f"memory:{tenant_id}:{session_id}:{key}"
```

**TTL Guidelines**:
- **Temporary state**: 15 minutes
- **Session context**: 1 hour
- **User preferences**: 24 hours

**Example**:
```python
# Store user preference
await store_memory(
    key="preferred_language",
    value="uk",
    session_id=session_id,
    tenant_id=tenant_id,
    ttl_seconds=86400,  # 24 hours
)

# Retrieve in later interaction
pref = await retrieve_memory(
    key="preferred_language",
    session_id=session_id,
    tenant_id=tenant_id,
)
```

### 3. Settings Cache

**Strategy**: Cache configuration and settings

**Key Generation**:
```python
settings_key = f"settings:{tenant_id}:{setting_name}"
```

**TTL Guidelines**:
- **Stable config**: 24 hours
- **Dynamic settings**: 1 hour
- **Feature flags**: 30 minutes

**Example**:
```python
from contextrouter.cortex.services.cache import get_settings_cache

cache = get_settings_cache()
setting = await cache.get(f"settings:{tenant_id}:feature_flag")
if not setting:
    setting = await load_setting_from_db()
    await cache.set(f"settings:{tenant_id}:feature_flag", setting, ttl_seconds=3600)
```

### 4. Tool Result Caching

**Strategy**: Cache results from expensive tool calls

**Key Generation**:
```python
tool_key = f"tool:{tool_name}:{hash(tool_args)}"
```

**TTL Guidelines**:
- **API responses**: 15-30 minutes
- **LLM responses**: 30-60 minutes
- **Computed results**: 1-24 hours

**Example**:
```python
# Check cache before tool call
cache_key = f"tool:web_search:{hash(query)}"
cached = await get_cached_query(query=cache_key)
if cached["found"]:
    return cached["result"]

# Execute tool and cache
result = await web_search_tool(query)
await cache_query_result(
    query=cache_key,
    result=result,
    ttl_seconds=1800,
)
```

## Cache Key Naming Conventions

### Format

```
{namespace}:{tenant_id}:{identifier}
```

### Namespaces

- `query:` - Query results
- `session:` - Session data
- `memory:` - Session memory
- `settings:` - Configuration
- `tool:` - Tool results
- `cache:` - General cache

### Examples

```
query:tenant_abc:abc123def456
session:tenant_abc:session_123
memory:tenant_abc:session_123:user_pref
settings:tenant_abc:feature_flag
tool:web_search:hash123
```

## TTL Strategy Matrix

| Data Type | TTL | Reason |
|-----------|-----|--------|
| Real-time data | 5-15 min | Changes frequently |
| Query results | 30-60 min | Balance freshness/performance |
| API responses | 15-30 min | External data may change |
| LLM responses | 30-60 min | Expensive to regenerate |
| User preferences | 24 hours | Changes infrequently |
| Configuration | 1-24 hours | Depends on change frequency |
| Session context | 1 hour | Active session duration |
| Tool results | 15-60 min | Depends on tool type |

## Cache Invalidation Strategies

### 1. Time-Based (TTL)

**When**: Automatic expiration based on TTL

**Implementation**: Built into Redis and in-memory cache

**Use Cases**: Most cache entries

### 2. Event-Based

**When**: Data changes trigger cache invalidation

**Implementation**:
```python
# On data update
await clear_memory(key="stale_data", session_id=session_id)
```

**Use Cases**: User preferences, settings updates

### 3. Version-Based

**When**: Cache version changes

**Implementation**:
```python
cache_key = f"query:{version}:{query_hash}"
```

**Use Cases**: Schema changes, model updates

### 4. Manual Invalidation

**When**: User requests fresh data

**Implementation**:
```python
if user_wants_fresh:
    await clear_memory(key="cached_result", session_id=session_id)
```

**Use Cases**: User-initiated refresh

## Multi-Instance Considerations

### Redis as Shared Cache

**Benefit**: All instances share the same cache

**Strategy**:
- Use Redis for all persistent cache
- In-memory cache for hot data only
- Redis sync ensures consistency

### Cache Warming

**Strategy**: Pre-populate cache on startup

**Implementation**:
```python
# On service startup
async def warm_cache():
    common_queries = ["frequent_query_1", "frequent_query_2"]
    for query in common_queries:
        if not await get_cached_query(query):
            result = await execute_query(query)
            await cache_query_result(query, result)
```

## Performance Optimization

### 1. Cache Hit Rate Monitoring

**Target**: >80% hit rate for query cache

**Monitoring**:
```python
cache_hits = 0
cache_misses = 0

# Track in tool calls
if cached["found"]:
    cache_hits += 1
else:
    cache_misses += 1

hit_rate = cache_hits / (cache_hits + cache_misses)
```

### 2. Cache Size Management

**In-Memory**:
- Limit: 1000 entries
- Eviction: LRU
- Monitor memory usage

**Redis**:
- Monitor Redis memory
- Set maxmemory policy
- Use TTL to prevent unbounded growth

### 3. Latency Optimization

**Strategy**: Multi-layer cache

1. Check in-memory first (<1ms)
2. Check Redis second (1-5ms)
3. Execute operation if not cached

## Security Considerations

### Tenant Isolation

**Requirement**: Always include tenant_id in cache keys

**Implementation**:
```python
cache_key = f"query:{tenant_id}:{query_hash}"
```

### Data Sensitivity

**Never Cache**:
- Credentials, tokens, passwords
- PII without permission
- Sensitive business data

**Safe to Cache**:
- Query results (non-sensitive)
- User preferences (non-sensitive)
- Configuration values
- Tool results (non-sensitive)

### Access Control

**Requirement**: Respect SecurityScopes

**Implementation**:
- Check permissions before caching
- Include tenant_id for isolation
- Use ContextUnit provenance tracking

## Best Practices Summary

1. **Always check cache before expensive operations**
2. **Use appropriate TTL based on data freshness**
3. **Include tenant_id in all cache keys**
4. **Never cache sensitive data**
5. **Monitor cache hit rates**
6. **Clear cache when data changes**
7. **Use multi-layer caching (memory + Redis)**
8. **Fail gracefully if cache unavailable**
9. **Log cache operations for debugging**
10. **Respect ContextUnit governance**

## Monitoring & Debugging

### Cache Metrics

- Hit rate: `cache_hits / (cache_hits + cache_misses)`
- Average latency: `total_latency / total_requests`
- Cache size: `len(cache._cache)`
- Redis memory: `redis.info()['used_memory']`

### Debugging

```python
# Enable debug logging
import logging
logging.getLogger("contextrouter.modules.tools.redis_memory").setLevel(logging.DEBUG)

# Check cache status
cache = get_query_cache()
print(f"Cache size: {len(cache._cache)}")
print(f"Cache keys: {list(cache._cache.keys())[:10]}")
```

---

**Status**: ✅ Implemented and ready for use.
