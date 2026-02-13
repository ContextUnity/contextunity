# Dispatcher Agent - Always-Active Agent with All Tools

The Dispatcher Agent is an always-active agent dispatcher that automatically connects to all available tools in the system and provides a universal interface for their use.

## Features

- **Always-Active Graph**: The graph is always ready to use, no manual startup required
- **Automatic Tool Discovery**: Automatically finds and connects all available tools
- **Multiple Access Methods**: Available via Python API, REST API, and gRPC
- **Singleton Service**: Single instance per system for efficiency
- **ContextUnit Protocol**: Full integration with ContextUnity ecosystem
- **Tool-Level Security**: Fine-grained access control with allowed/denied tools lists
- **Security Guard Node**: Graph-level security enforcement before tool execution
- **State Persistence**: Redis-based checkpointing for "always-active" agent state

## Usage

### Python API

#### Basic Usage

```python
from contextrouter import invoke_dispatcher, stream_dispatcher

# Non-streaming call
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "What tools are available?"}],
    session_id="my_session",
    platform="python",
)

# Streaming call
async for event in stream_dispatcher(
    messages=[{"role": "user", "content": "Search for Python async"}],
    session_id="my_session",
    platform="python",
):
    print(event)
```

#### With Tool Permissions

```python
# Restrict to specific tools
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Use only memory tools"}],
    session_id="my_session",
    platform="python",
    allowed_tools=["store_memory", "retrieve_memory"],  # Only these tools
)

# Blacklist specific tools
result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "Don't use web search"}],
    session_id="my_session",
    platform="python",
    denied_tools=["web_search"],  # Block this tool
)
```

#### Direct Service Access

```python
from contextrouter import get_dispatcher_service

service = get_dispatcher_service()

# Access the graph directly
graph = service.graph

# Invoke via service
result = await service.invoke(
    messages=[{"role": "user", "content": "Hello!"}],
    session_id="session_123",
    platform="api",
)
```

### REST API

#### POST /api/dispatcher/invoke

Non-streaming agent invocation.

**Request:**
```json
{
  "messages": [
    {"role": "user", "content": "What tools are available?"}
  ],
  "session_id": "my_session",
  "platform": "api",
  "max_iterations": 10
}
```

**Response:**
```json
{
  "result": {
    "messages": [...],
    "session_id": "my_session",
    ...
  },
  "session_id": "my_session"
}
```

#### POST /api/dispatcher/stream

Streaming agent invocation (Server-Sent Events).

**Request:** (same as `/invoke`)

**Response:** SSE stream with execution events

#### GET /api/dispatcher/health

Health check endpoint.

**Response:**
```json
{
  "status": "healthy",
  "service": "dispatcher"
}
```

### gRPC API

See [DISPATCHER_GRPC.md](./DISPATCHER_GRPC.md) for complete gRPC documentation.

## Tool Registration

The Dispatcher Agent automatically discovers tools from various sources:

1. **Registered Tools**: Via `register_tool()`
2. **Connector Modules**: Automatically from `contextrouter.modules.connectors`
3. **Commerce Modules**: From `contextrouter.cortex.graphs.commerce`
4. **News Engine**: Language tool from `contextrouter.cortex.graphs.news_engine`

### Registering a Custom Tool

```python
from contextrouter.modules.tools import register_tool
from langchain_core.tools import tool

@tool
def my_custom_tool(query: str) -> str:
    """My custom tool description."""
    return f"Processed: {query}"

# Register the tool
register_tool(my_custom_tool)
```

## Architecture

```
┌─────────────────────────────────────────┐
│      DispatcherService (Singleton)      │
│  ┌───────────────────────────────────┐  │
│  │   DispatcherGraph (LangGraph)     │  │
│  │  ┌─────────────────────────────┐  │  │
│  │  │   Agent Node (LLM)          │  │  │
│  │  └───────────┬─────────────────┘  │  │
│  │              │                     │  │
│  │  ┌───────────▼─────────────────┐  │  │
│  │  │  Security Guard Node        │  │  │
│  │  │  (Tool Permission Check)    │  │  │
│  │  └───────────┬─────────────────┘  │  │
│  │              │                     │  │
│  │  ┌───────────▼─────────────────┐  │  │
│  │  │   Tool Node (All Tools)     │  │  │
│  │  └───────────┬─────────────────┘  │  │
│  │              │                     │  │
│  │              └─── (loop) ──────────┘  │
│  └───────────────────────────────────┘  │
│              │                           │
│              ▼                           │
│  ┌───────────────────────────────┐      │
│  │  Redis Checkpointing          │      │
│  │  (State Persistence)          │      │
│  └───────────────────────────────┘      │
└─────────────────────────────────────────┘
              │                    │
              ▼                    ▼
    ┌─────────────────┐  ┌─────────────────┐
    │  Python API     │  │  gRPC/REST API  │
    │  (import)       │  │  (HTTP/gRPC)    │
    └─────────────────┘  └─────────────────┘
```

## Configuration

The Dispatcher Agent uses standard ContextRouter configuration:

- `CONTEXTROUTER_DEFAULT_LLM`: LLM for the agent
- `CONTEXTROUTER_FALLBACK_LLMS`: Fallback LLM providers

## Examples

- `examples/dispatcher_agent.py` - Basic dispatcher agent usage
- `examples/dispatcher_redis_memory.py` - Redis memory tools examples
- `docs/DISPATCHER_MEMORY_USAGE.md` - How to use memory tools guide

## Related Documentation

- [Security Guide](./DISPATCHER_SECURITY.md) - Security features and best practices
- [Improvements Plan](./DISPATCHER_IMPROVEMENTS.md) - Planned security and universality improvements

## Differences from Other Graphs

- **RAG Graph**: Specialized for retrieval-augmented generation
- **Commerce Graph**: Specialized for product enrichment
- **Dispatcher Graph**: Universal agent with access to all tools

The Dispatcher Agent is designed for general-purpose tasks where access to diverse tools is needed without specific domain logic.
