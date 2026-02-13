# Dispatcher Agent Security & Universality Improvements

Analysis of potential improvements for security and universality.

## Current State Analysis

### ✅ Implemented Security Features
- Service-level security (ContextUnit SecurityScopes)
- Graph-level security guard node
- Tool-level permissions (allowed/denied lists)
- Redis checkpointing
- Security violation logging

### ✅ Existing Infrastructure
- **Automatic Tool Discovery**: `discover_all_tools()` pattern
- **OpenTelemetry**: Already integrated via Langfuse
- **Observability Pattern**: `retrieval_span` context manager

### ❌ Missing Features

## 1. MCP Tools Integration

### Current State
- MCP servers exist in ContextCommerce (FastMCP-based)
- No MCP tool discovery in Dispatcher Agent
- `discover_all_tools()` already has automatic discovery pattern

### Integration Strategy

**Add MCP discovery to existing `discover_all_tools()` function** (follows same pattern as connectors, commerce, etc.):

```python
# contextrouter/modules/tools/__init__.py

def discover_all_tools() -> list[BaseTool]:
    tools = []
    
    # ... existing discovery ...
    
    # Discover MCP tools (NEW - same pattern)
    try:
        from contextrouter.modules.tools.mcp_discovery import discover_mcp_tools
        from contextrouter.core import get_core_config
        
        config = get_core_config()
        if hasattr(config, "mcp") and config.mcp.enabled:
            import asyncio
            mcp_tools = asyncio.run(discover_mcp_tools(config.mcp.servers))
            tools.extend(mcp_tools)
    except ImportError:
        logger.debug("MCP tools not available")
    
    return tools
```

### MCP Discovery Module

```python
# contextrouter/modules/tools/mcp_discovery.py

from langchain_core.tools import BaseTool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class MCPToolWrapper(BaseTool):
    """Wrap MCP tool as LangChain tool."""
    
    def __init__(self, mcp_tool, mcp_session):
        self.mcp_tool = mcp_tool
        self.mcp_session = mcp_session
        super().__init__(
            name=f"mcp_{mcp_tool.name}",  # Prefix to avoid conflicts
            description=mcp_tool.description,
        )
    
    async def _arun(self, **kwargs):
        result = await self.mcp_session.call_tool(
            self.mcp_tool.name,
            arguments=kwargs,
        )
        return result.content[0].text if result.content else None

async def discover_mcp_tools(mcp_configs: list[dict]) -> list[BaseTool]:
    """Discover tools from MCP servers."""
    tools = []
    for config in mcp_configs:
        # Connect to MCP server and list tools
        # Wrap each tool as LangChain BaseTool
    return tools
```

### Configuration

```toml
# config/settings.toml
[mcp]
enabled = true
servers = [
    {
        name = "commerce"
        command = "uv"
        args = ["run", "python", "-m", "src.mcp.server"]
        cwd = "/path/to/contextcommerce"
    }
]
```

## 2. Tool Input/Output Validation

### Current Gap
- No input validation before tool execution
- No output sanitization

### Proposed Solution

```python
# Validate tool inputs using Pydantic schemas
def validate_tool_input(tool: BaseTool, input_data: dict) -> dict:
    if hasattr(tool, "args_schema"):
        validated = tool.args_schema(**input_data)
        return validated.model_dump()
    return input_data

# Sanitize outputs (remove secrets, truncate)
def sanitize_tool_output(output: Any) -> Any:
    if isinstance(output, dict):
        sensitive = ["password", "token", "secret", "api_key"]
        return {
            k: "***REDACTED***" if any(s in k.lower() for s in sensitive) else v
            for k, v in output.items()
        }
    return output
```

## 3. Tool Metadata & Categorization

### Current Gap
- No tool metadata (security level, category)
- No tool versioning
- No rate limits per tool

### Proposed Solution

```python
@dataclass
class ToolMetadata:
    name: str
    category: ToolCategory  # memory, search, file, network, mcp
    security_level: SecurityLevel  # public, read_only, write, admin
    requires_scopes: list[str]  # Required SecurityScopes
    rate_limit: int | None  # Calls per minute
    timeout: int = 30  # Execution timeout
```

## 4. Rate Limiting

### Current Gap
- No per-tool rate limiting
- No per-tenant rate limiting

### Proposed Solution

```python
# Use existing Redis rate limiter
class ToolRateLimiter:
    async def check_rate_limit(
        self,
        tool_name: str,
        tenant_id: str | None = None,
        limit: int | None = None,
    ) -> bool:
        identifier = f"{tenant_id}:{tool_name}" if tenant_id else tool_name
        return await self.rate_limiter.is_allowed(
            identifier=identifier,
            limit=limit or get_tool_metadata(tool_name).rate_limit,
            window_seconds=60,
        )
```

## 5. Tool Execution Timeout

### Current Gap
- No timeout for tool execution
- Long-running tools can block agent

### Proposed Solution

```python
async def execute_tool_with_timeout(
    tool: BaseTool,
    input_data: dict,
    timeout: int | None = None,
) -> Any:
    timeout = timeout or get_tool_metadata(tool.name).timeout or 30
    return await asyncio.wait_for(
        tool.ainvoke(input_data),
        timeout=timeout,
    )
```

## 6. Tool Execution Audit Logging via OpenTelemetry

### Current State
- OpenTelemetry already available in project
- Langfuse uses OpenTelemetry for tracing
- `retrieval_span` pattern exists for observability

### Proposed Solution

**Use OpenTelemetry spans for audit logging** (consistent with existing pattern):

```python
# contextrouter/modules/tools/audit.py

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

tracer = trace.get_tracer(__name__)

@contextmanager
def tool_execution_span(
    tool_name: str,
    input_data: dict[str, Any],
    context_unit: ContextUnit | None = None,
) -> Generator[dict[str, Any], None, None]:
    """Create OpenTelemetry span for tool execution audit.
    
    Follows same pattern as `retrieval_span` from observability module.
    """
    span_ctx: dict[str, Any] = {"output": None, "success": False, "error": None}
    
    with tracer.start_as_current_span(
        f"tool.{tool_name}",
        attributes={
            "tool.name": tool_name,
            "tool.type": "dispatcher_tool",
        }
    ) as span:
        # Add trace context from ContextUnit
        if context_unit:
            span.set_attribute("trace_id", str(context_unit.trace_id))
            tenant_id = context_unit.payload.get("tenant_id")
            if tenant_id:
                span.set_attribute("tenant_id", tenant_id)
        
        # Add input/output as span events
        span.add_event("tool.input", attributes={"input": str(input_data)[:500]})
        
        try:
            yield span_ctx
            
            if span_ctx.get("success"):
                span.set_status(Status(StatusCode.OK))
                span.add_event("tool.output", attributes={"output": str(span_ctx.get("output"))[:500]})
            else:
                span.set_status(Status(StatusCode.ERROR))
                if span_ctx.get("error"):
                    span.record_exception(Exception(span_ctx["error"]))
        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.record_exception(e)
            raise
```

**Benefits**:
- ✅ Consistent with existing `retrieval_span` pattern
- ✅ Automatic trace correlation via OpenTelemetry
- ✅ Exportable to any OTel backend (Jaeger, Tempo, etc.)
- ✅ Langfuse already uses OTel, so spans appear there
- ✅ Structured attributes for filtering/querying

## Implementation Priority

### 🔴 High Priority

1. **MCP Tools Integration** - Add to `discover_all_tools()` (follows existing pattern)
2. **Input Validation** - Security critical
3. **OpenTelemetry Audit Logging** - Use existing infrastructure

### 🟡 Medium Priority

4. **Tool Metadata** - Foundation for other improvements
5. **Rate Limiting** - Performance and abuse prevention
6. **Execution Timeout** - Stability

### 🟢 Low Priority

7. **Output Sanitization** - Security
8. **Tool Versioning** - Long-term maintenance

## Summary

These improvements leverage existing infrastructure:
- **MCP Integration**: Add to existing `discover_all_tools()` pattern
- **Audit Logging**: Use OpenTelemetry (already in project) via `tool_execution_span` pattern
- **Consistency**: Follow existing observability patterns (`retrieval_span`)

See `plans/router/dispatcher-security-improvements.md` for detailed implementation plan.
