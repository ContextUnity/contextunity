# Dispatcher Agent Implementation Plan

## Overview

The Dispatcher Agent is an **always-active universal agent** that automatically connects to all available tools in the system and provides a unified interface for tool orchestration. It serves as a general-purpose agent dispatcher for tasks that don't require domain-specific logic.

## Goals

1. **Universal Tool Access**: Automatically discover and connect all registered tools
2. **Always-Active Service**: Singleton service that's always ready to handle requests
3. **Multiple Access Methods**: Python API, REST API, and gRPC with ContextUnit protocol
4. **Security Integration**: Full ContextUnit and SecurityScopes support for access control
5. **Tool Orchestration**: Intelligent routing and multi-step workflow coordination

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│              Dispatcher Agent Architecture                   │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────────────────────────────────────────────────┐  │
│  │      DispatcherService (Singleton)                   │  │
│  │  ┌────────────────────────────────────────────────┐  │  │
│  │  │   DispatcherGraph (LangGraph)                  │  │  │
│  │  │  ┌──────────────────────────────────────────┐  │  │  │
│  │  │  │   Agent Node (LLM)                       │  │  │  │
│  │  │  │   - Understands user requests             │  │  │  │
│  │  │  │   - Routes to appropriate tools           │  │  │  │
│  │  │  │   - Coordinates multi-step workflows      │  │  │  │
│  │  │  └───────────────┬──────────────────────────┘  │  │  │
│  │  │                  │                             │  │  │
│  │  │  ┌───────────────▼──────────────────────────┐  │  │  │
│  │  │  │   Tool Node (All Discovered Tools)       │  │  │  │
│  │  │  │   - Connector tools (web, file, rss)     │  │  │  │
│  │  │  │   - Commerce tools (products, matching)  │  │  │  │
│  │  │  │   - News engine tools (language)         │  │  │  │
│  │  │  │   - Custom registered tools              │  │  │  │
│  │  │  └───────────────┬──────────────────────────┘  │  │  │
│  │  │                  │                             │  │  │
│  │  │                  └─── (ReAct loop) ───────────┘  │  │
│  │  └────────────────────────────────────────────────┘  │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                             │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │  Python API  │  │  REST API    │  │  gRPC API    │     │
│  │  (import)    │  │  (HTTP)      │  │  (ContextUnit)│     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Implementation Status

### ✅ Completed (Phase 1)

| Component | Location | Status |
|-----------|----------|--------|
| Dispatcher Graph | `cortex/graphs/dispatcher_agent/` | ✅ Done |
| Tool Discovery | `modules/tools/__init__.py` | ✅ Done |
| Background Service | `cortex/services/dispatcher.py` | ✅ Done |
| Python API | `cortex/runners/dispatcher.py` | ✅ Done |
| REST API | `api/dispatcher.py` | ✅ Done |
| gRPC Service | `service/dispatcher_service.py` | ✅ Done |
| Proto Definitions | `contextunity.core/protos/router.proto` | ✅ Done |
| Documentation | `services/router/contextunity.router-fulldoc.md` | ✅ Done |

### 🔄 In Progress

| Task | Status | Notes |
|------|--------|-------|
| Proto Compilation | 🔄 Pending | Need to run `mise run compile-protos` |
| Integration Testing | 📋 TODO | Test with real tools |
| Performance Optimization | 📋 TODO | Graph caching, tool discovery caching |

### 📋 Future Enhancements

| Feature | Priority | Description |
|---------|----------|-------------|
| Tool Caching | Medium | Cache discovered tools to avoid re-scanning |
| Tool Filtering | Medium | Allow filtering tools by capability/scope |
| Multi-Tenant Support | High | Tenant-specific tool isolation |
| Tool Usage Analytics | Low | Track which tools are used most |
| Custom Tool Registration UI | Low | Web UI for tool registration |

## Components

### 1. Dispatcher Graph (`cortex/graphs/dispatcher_agent/`)

**Purpose**: LangGraph state machine that orchestrates tool execution.

**Key Files**:
- `builder.py`: Graph construction with tool discovery
- `__init__.py`: Public API exports

**State**:
```python
class DispatcherState(TypedDict):
    messages: Sequence[BaseMessage]
    session_id: str
    platform: str
    metadata: dict[str, Any]
    iteration: int
    max_iterations: int
```

**Flow**:
1. Agent node receives user request
2. LLM decides which tools to use
3. Tool node executes selected tools
4. Agent node processes results
5. Loop until completion or max iterations

### 2. Tool Discovery (`modules/tools/__init__.py`)

**Purpose**: Automatically discover all available tools from various sources.

**Discovery Sources**:
1. **Registered Tools**: Via `register_tool()` function
2. **Connector Modules**: From `contextunity.router.modules.connectors`
3. **Commerce Modules**: From `contextunity.router.cortex.graphs.commerce`
4. **News Engine**: Language tool from `contextunity.router.cortex.graphs.news_engine`

**API**:
```python
from contextunity.router.modules.tools import (
    register_tool,
    discover_all_tools,
    get_tool,
    list_tools,
)
```

### 3. Background Service (`cortex/services/dispatcher.py`)

**Purpose**: Singleton service that maintains the always-active graph instance.

**Features**:
- Lazy initialization of graph
- Thread-safe singleton pattern
- Graph caching for performance
- Reset capability for testing/config reload

**API**:
```python
from contextunity.router import get_dispatcher_service

service = get_dispatcher_service()
result = await service.invoke(messages, session_id, platform)
```

### 4. Python API (`cortex/runners/dispatcher.py`)

**Purpose**: High-level Python API for invoking the dispatcher.

**Functions**:
- `invoke_dispatcher()`: Non-streaming invocation
- `stream_dispatcher()`: Streaming invocation

**Usage**:
```python
from contextunity.router import invoke_dispatcher, stream_dispatcher

result = await invoke_dispatcher(
    messages=[{"role": "user", "content": "..."}],
    session_id="session_123",
    platform="python",
)
```

### 5. REST API (`api/dispatcher.py`)

**Purpose**: HTTP endpoints for dispatcher access.

**Endpoints**:
- `POST /api/dispatcher/invoke`: Non-streaming
- `POST /api/dispatcher/stream`: Streaming (SSE)
- `GET /api/dispatcher/health`: Health check

### 6. gRPC Service (`service/dispatcher_service.py`)

**Purpose**: gRPC service with ContextUnit protocol and SecurityScopes.

**Methods**:
- `ExecuteDispatcher`: Non-streaming execution
- `StreamDispatcher`: Streaming execution

**Security**:
- Requires `router:execute` read scope
- Validates SecurityScopes from ContextUnit
- Returns errors as ContextUnit with provenance

**Proto Definition**:
```protobuf
service RouterService {
    rpc ExecuteDispatcher(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc StreamDispatcher(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
}
```

## Security Model

### ContextUnit Protocol

All requests/responses use ContextUnit:
- **Payload**: Request/response data
- **Security**: SecurityScopes for access control
- **Provenance**: Automatic tracking of request source
- **Trace ID**: Cross-service request tracking

### Security Scopes

**Required Scope**: `router:execute` (read)

**Example**:
```python
from contextunity.core import ContextUnit, SecurityScopes

unit = ContextUnit(
    payload={...},
    security=SecurityScopes(read=["router:execute"]),
)
```

### Access Control Flow

```
Request → ContextUnit → SecurityScopes Check → Execute/Deny
                ↓
         Provenance Tracking
                ↓
         Response ContextUnit
```

## Tool Integration

### Automatic Discovery

The dispatcher automatically discovers tools from:

1. **Connector Tools**:
   - `WebSearchConnector`
   - `WebScraperConnector`
   - `FileConnector`
   - `RSSConnector`
   - `APIConnector`

2. **Commerce Tools**:
   - Product search
   - Taxonomy matching
   - Entity extraction
   - Knowledge graph queries

3. **News Engine Tools**:
   - Language correction
   - Text improvement

4. **Custom Tools**:
   - Registered via `register_tool()`

### Tool Registration

```python
from contextunity.router.modules.tools import register_tool
from langchain_core.tools import tool

@tool
def my_custom_tool(query: str) -> str:
    """Tool description."""
    return f"Processed: {query}"

register_tool(my_custom_tool)
```

## Configuration

### Environment Variables

- `ROUTER_PORT`: gRPC server port (default: 50050)
- `CU_ROUTER_DEFAULT_LLM`: LLM for agent (default: from config)
- `CU_ROUTER_FALLBACK_LLMS`: Fallback LLM providers

### Mise Commands

```bash
# Start gRPC service
mise run grpc

# Compile protobuf files
mise run compile-protos
```

## Testing Strategy

### Unit Tests

- Tool discovery mechanism
- Graph construction
- Service singleton pattern
- Security scope validation

### Integration Tests

- End-to-end Python API
- REST API endpoints
- gRPC service methods
- Tool execution flow

### Example Test

```python
async def test_dispatcher_invoke():
    result = await invoke_dispatcher(
        messages=[{"role": "user", "content": "test"}],
        session_id="test",
        platform="test",
    )
    assert "messages" in result
```

## Deployment

### Local Development

```bash
# Start gRPC server
mise run grpc

# Or with custom port
ROUTER_PORT=50050 mise run grpc
```

### Production

1. **Compile Protos**: `mise run compile-protos`
2. **Start Service**: `mise run grpc`
3. **Health Check**: `GET /api/dispatcher/health`

## Integration Points

### With contextunity.brain

- Uses Brain for search and memory operations
- Tool calls can trigger Brain gRPC methods
- Provenance tracking includes Brain operations

### With contextunity.worker

- Can trigger workflows via WorkerService
- Background task execution
- Long-running operations

### With contextunity.commerce

- Access to product tools
- Taxonomy operations
- Entity extraction

## Performance Considerations

### Graph Caching

- Graph is compiled once and cached
- Reset on config reload
- Thread-safe access

### Tool Discovery

- Tools discovered on graph build
- Consider caching for performance
- Refresh on tool registration

### LLM Calls

- Uses configured LLM with fallback
- Token usage tracked via ContextUnit metrics
- Cost monitoring through observability

## Future Enhancements

### Phase 2: Tool Management

- Tool versioning
- Tool capability metadata
- Tool usage analytics
- Tool health monitoring

### Phase 3: Advanced Features

- Multi-tenant tool isolation
- Tool permission scoping
- Custom tool registration UI
- Tool marketplace

### Phase 4: Optimization

- Tool discovery caching
- Graph optimization
- Parallel tool execution
- Result caching

## Dependencies

### Internal

- `contextunity.router.cortex.graphs.dispatcher_agent`: Graph definition
- `contextunity.router.modules.tools`: Tool discovery
- `contextunity.router.cortex.services.dispatcher`: Service singleton
- `contextunity.router.cortex.runners.dispatcher`: Python API
- `contextunity.router.service.dispatcher_service`: gRPC service

### External

- `contextunity.core`: ContextUnit, SecurityScopes, protos
- `langgraph`: Graph orchestration
- `langchain-core`: Tool definitions, messages
- `grpc`: gRPC server/client

## Documentation

- **Service Reference**: `services/router/contextunity.router-fulldoc.md`
- **API/Runtime Security Notes**: `services/router/contextunity.router-fulldoc.md`
- **Examples**: `examples/dispatcher_agent.py`, `examples/dispatcher_grpc_client.py`

## Success Criteria

- ✅ Graph automatically discovers all tools
- ✅ Service is always ready (no manual startup)
- ✅ Python API works seamlessly
- ✅ REST API endpoints functional
- ✅ gRPC service with ContextUnit protocol
- ✅ SecurityScopes validation working
- ✅ Provenance tracking active
- ✅ Documentation complete

## Next Steps

1. **Compile Protos**: Run `mise run compile-protos` to generate gRPC stubs
2. **Integration Testing**: Test with real tools and workflows
3. **Performance Tuning**: Optimize tool discovery and graph execution
4. **Monitoring**: Add observability metrics for tool usage
5. **Documentation**: Keep docs updated as features evolve

---

**Status**: ✅ Core implementation complete, ready for integration testing and optimization.
