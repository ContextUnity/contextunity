# Dispatcher Agent Security & Universality Improvements

Analysis of potential security and universality improvements for the Dispatcher Agent.

## Current State

### ✅ Implemented
- Service-level security (ContextUnit SecurityScopes)
- Graph-level security guard node
- Tool-level permissions (allowed/denied lists)
- Redis checkpointing
- Security violation logging

### ❌ Missing Improvements

## 1. MCP Tools Integration

### Current State
- MCP servers exist in ContextCommerce but not integrated with Dispatcher Agent
- `discover_all_tools()` already has automatic discovery pattern
- Can add MCP discovery to existing `discover_all_tools()` function

### Proposed Solution

**Add MCP discovery to existing `discover_all_tools()`** (follows same pattern as connectors, commerce, etc.)

#### 1.1 MCP Tool Discovery

```python
# contextrouter/modules/tools/mcp_discovery.py

from typing import Any
import asyncio
from langchain_core.tools import BaseTool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class MCPToolWrapper(BaseTool):
    """Wrapper for MCP tools to LangChain BaseTool."""
    
    def __init__(self, mcp_tool: Any, mcp_session: ClientSession):
        self.mcp_tool = mcp_tool
        self.mcp_session = mcp_session
        super().__init__(
            name=mcp_tool.name,
            description=mcp_tool.description,
            args_schema=mcp_tool.inputSchema,
        )
    
    async def _arun(self, **kwargs: Any) -> Any:
        """Execute MCP tool."""
        result = await self.mcp_session.call_tool(
            self.mcp_tool.name,
            arguments=kwargs,
        )
        return result.content[0].text if result.content else None

async def discover_mcp_tools(
    mcp_configs: list[dict[str, Any]]
) -> list[BaseTool]:
    """Discover tools from MCP servers.
    
    Args:
        mcp_configs: List of MCP server configs
        [
            {
                "name": "commerce",
                "command": "uv",
                "args": ["run", "python", "-m", "src.mcp.server"],
                "env": {...}
            }
        ]
    
    Returns:
        List of MCP tools wrapped as LangChain tools
    """
    tools = []
    
    for config in mcp_configs:
        try:
            server_params = StdioServerParameters(
                command=config["command"],
                args=config.get("args", []),
                env=config.get("env", {}),
            )
            
            async with stdio_client(server_params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    
                    # List tools
                    result = await session.list_tools()
                    
                    for mcp_tool in result.tools:
                        wrapper = MCPToolWrapper(mcp_tool, session)
                        tools.append(wrapper)
                        
        except Exception as e:
            logger.error(f"Failed to connect to MCP server {config['name']}: {e}")
    
    return tools
```

#### 1.2 MCP Configuration

```python
# contextrouter/core/config/providers.py

class MCPConfig(BaseModel):
    """MCP server configuration."""
    
    enabled: bool = False
    servers: list[dict[str, Any]] = Field(
        default_factory=list,
        description="List of MCP server configurations"
    )
```

#### 1.3 Integration in Tool Discovery

**Add to existing `discover_all_tools()` function**:

```python
# contextrouter/modules/tools/__init__.py

def discover_all_tools() -> list[BaseTool]:
    tools = []
    
    # ... existing discovery (connectors, commerce, news_engine, redis) ...
    
    # Discover MCP tools (NEW - follows same pattern)
    try:
        from contextrouter.modules.tools.mcp_discovery import discover_mcp_tools
        from contextrouter.core import get_core_config
        
        config = get_core_config()
        if hasattr(config, "mcp") and config.mcp.enabled:
            # Note: This is async, so we need to handle it properly
            # Options:
            # 1. Make discover_all_tools async (breaking change)
            # 2. Use asyncio.run() for MCP discovery (simpler)
            # 3. Cache MCP tools on startup (best for production)
            import asyncio
            try:
                mcp_tools = asyncio.run(discover_mcp_tools(config.mcp.servers))
                tools.extend(mcp_tools)
            except Exception as e:
                logger.warning(f"Failed to discover MCP tools: {e}")
    except ImportError:
        logger.debug("MCP tools not available (mcp package not installed)")
    
    logger.info(f"Discovered {len(tools)} tools total (including MCP)")
    return tools
```

**Note**: Since `discover_all_tools()` is synchronous but MCP discovery is async, we can:
- Use `asyncio.run()` for one-time discovery
- Cache MCP tools on service startup
- Make `discover_all_tools()` async (breaking change, but cleaner)

## 2. Tool Input/Output Validation

### Current State
- No input validation before tool execution
- No output sanitization
- No schema validation

### Proposed Solution

#### 2.1 Input Validation

```python
# contextrouter/modules/tools/validation.py

from pydantic import BaseModel, ValidationError
from langchain_core.tools import BaseTool
import logging

logger = logging.getLogger(__name__)

def validate_tool_input(tool: BaseTool, input_data: dict[str, Any]) -> dict[str, Any]:
    """Validate tool input against tool schema.
    
    Args:
        tool: Tool instance
        input_data: Input data to validate
        
    Returns:
        Validated input data
        
    Raises:
        ValueError: If validation fails
    """
    if hasattr(tool, "args_schema") and tool.args_schema:
        try:
            # Validate using Pydantic schema
            validated = tool.args_schema(**input_data)
            return validated.model_dump()
        except ValidationError as e:
            logger.warning(f"Tool {tool.name} input validation failed: {e}")
            raise ValueError(f"Invalid input for tool {tool.name}: {e}") from e
    
    return input_data

def sanitize_tool_output(tool: BaseTool, output: Any) -> Any:
    """Sanitize tool output.
    
    Args:
        tool: Tool instance
        output: Tool output
        
    Returns:
        Sanitized output
    """
    # Remove sensitive data
    if isinstance(output, dict):
        # Remove potential secrets
        sensitive_keys = ["password", "token", "secret", "key", "api_key"]
        sanitized = {
            k: "***REDACTED***" if any(sk in k.lower() for sk in sensitive_keys) else v
            for k, v in output.items()
        }
        return sanitized
    
    # Truncate very long outputs
    if isinstance(output, str) and len(output) > 10000:
        return output[:10000] + "... (truncated)"
    
    return output
```

#### 2.2 Integration in Security Guard

```python
# contextrouter/cortex/graphs/dispatcher_agent/builder.py

async def security_guard_node(state: DispatcherState) -> dict[str, Any]:
    # ... existing security checks ...
    
    # Validate tool inputs
    for tool_call in allowed_calls:
        tool_name = tool_call.get("name")
        tool = get_tool(tool_name)
        
        if tool:
            try:
                # Validate input
                validated_input = validate_tool_input(
                    tool,
                    tool_call.get("args", {})
                )
                tool_call["args"] = validated_input
            except ValueError as e:
                # Block tool if validation fails
                blocked_calls.append({
                    "tool": tool_name,
                    "reason": "input_validation_failed",
                    "error": str(e),
                })
```

## 3. Tool Metadata & Categorization

### Current State
- No tool metadata (security level, category, rate limits)
- No tool categorization
- No tool versioning

### Proposed Solution

#### 3.1 Tool Metadata

```python
# contextrouter/modules/tools/metadata.py

from dataclasses import dataclass
from enum import Enum
from typing import Any

class ToolSecurityLevel(str, Enum):
    """Tool security levels."""
    PUBLIC = "public"  # No restrictions
    READ_ONLY = "read_only"  # Read operations only
    WRITE = "write"  # Write operations
    ADMIN = "admin"  # Administrative operations
    DANGEROUS = "dangerous"  # Potentially dangerous operations

class ToolCategory(str, Enum):
    """Tool categories."""
    MEMORY = "memory"
    SEARCH = "search"
    FILE = "file"
    NETWORK = "network"
    SYSTEM = "system"
    DATABASE = "database"
    MCP = "mcp"

@dataclass
class ToolMetadata:
    """Metadata for a tool."""
    name: str
    category: ToolCategory
    security_level: ToolSecurityLevel
    requires_scopes: list[str] = None  # Required SecurityScopes
    rate_limit: int | None = None  # Calls per minute
    timeout: int = 30  # Execution timeout in seconds
    version: str = "1.0.0"
    description: str = ""
    
    def __post_init__(self):
        if self.requires_scopes is None:
            self.requires_scopes = []
```

#### 3.2 Tool Registry with Metadata

```python
# contextrouter/modules/tools/__init__.py

_tool_metadata: dict[str, ToolMetadata] = {}

def register_tool_with_metadata(
    tool_instance: BaseTool,
    metadata: ToolMetadata,
) -> None:
    """Register tool with metadata."""
    register_tool(tool_instance)
    _tool_metadata[tool_instance.name] = metadata

def get_tool_metadata(tool_name: str) -> ToolMetadata | None:
    """Get tool metadata."""
    return _tool_metadata.get(tool_name)
```

#### 3.3 Enhanced Security Guard with Metadata

```python
async def security_guard_node(state: DispatcherState) -> dict[str, Any]:
    # ... existing checks ...
    
    # Check tool metadata
    for tool_call in allowed_calls:
        tool_name = tool_call.get("name")
        metadata = get_tool_metadata(tool_name)
        
        if metadata:
            # Check security level
            if metadata.security_level == ToolSecurityLevel.ADMIN:
                # Require admin scopes
                if not check_security_scopes(
                    state.get("context_unit"),
                    required_read=["admin:*"],
                ):
                    blocked_calls.append({
                        "tool": tool_name,
                        "reason": "insufficient_security_level",
                    })
                    continue
            
            # Check required scopes
            if metadata.requires_scopes:
                if not check_security_scopes(
                    state.get("context_unit"),
                    required_read=metadata.requires_scopes,
                ):
                    blocked_calls.append({
                        "tool": tool_name,
                        "reason": "missing_required_scopes",
                    })
                    continue
```

## 4. Rate Limiting

### Current State
- No rate limiting for tools
- No per-tool rate limits
- No per-tenant rate limits

### Proposed Solution

```python
# contextrouter/modules/tools/rate_limiter.py

from contextrouter.modules.providers.redis import RedisProvider
from contextrouter.modules.providers.rate_limiter import RateLimiter
import time

class ToolRateLimiter:
    """Rate limiter for tool execution."""
    
    def __init__(self, redis: RedisProvider):
        self.redis = redis
        self.rate_limiter = RateLimiter(redis)
    
    async def check_rate_limit(
        self,
        tool_name: str,
        tenant_id: str | None = None,
        limit: int | None = None,
    ) -> bool:
        """Check if tool can be executed.
        
        Args:
            tool_name: Tool name
            tenant_id: Tenant identifier
            limit: Rate limit (calls per minute)
            
        Returns:
            True if allowed, False if rate limited
        """
        if limit is None:
            # Get limit from metadata
            metadata = get_tool_metadata(tool_name)
            if metadata and metadata.rate_limit:
                limit = metadata.rate_limit
            else:
                # Default: no limit
                return True
        
        identifier = f"{tenant_id}:{tool_name}" if tenant_id else tool_name
        return await self.rate_limiter.is_allowed(
            identifier=identifier,
            limit=limit,
            window_seconds=60,  # Per minute
        )
```

## 5. Tool Execution Timeout

### Current State
- No timeout for tool execution
- Long-running tools can block agent

### Proposed Solution

```python
# contextrouter/cortex/graphs/dispatcher_agent/builder.py

import asyncio
from contextrouter.modules.tools.metadata import get_tool_metadata

async def execute_tool_with_timeout(
    tool: BaseTool,
    input_data: dict[str, Any],
    timeout: int | None = None,
) -> Any:
    """Execute tool with timeout.
    
    Args:
        tool: Tool instance
        input_data: Tool input
        timeout: Timeout in seconds (from metadata if None)
        
    Returns:
        Tool output
        
    Raises:
        TimeoutError: If tool execution exceeds timeout
    """
    if timeout is None:
        metadata = get_tool_metadata(tool.name)
        timeout = metadata.timeout if metadata else 30
    
    try:
        result = await asyncio.wait_for(
            tool.ainvoke(input_data),
            timeout=timeout,
        )
        return result
    except asyncio.TimeoutError:
        raise TimeoutError(
            f"Tool {tool.name} execution exceeded timeout of {timeout}s"
        )
```

## 6. Tool Execution Audit Logging via OpenTelemetry

### Current State
- OpenTelemetry already available in project
- Langfuse uses OpenTelemetry for tracing
- `retrieval_span` pattern exists for observability
- Can use same pattern for tool audit logging

### Proposed Solution

**Use OpenTelemetry spans for audit logging** (consistent with existing observability pattern):

```python
# contextrouter/modules/tools/audit.py

from contextlib import contextmanager
from typing import Any, Generator
from contextcore import ContextUnit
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
    
    Usage:
        with tool_execution_span("tool_name", input_data, context_unit) as span_ctx:
            result = await tool.ainvoke(input_data)
            span_ctx["output"] = result
            span_ctx["success"] = True
    """
    span_ctx: dict[str, Any] = {
        "output": None,
        "success": False,
        "error": None,
    }
    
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
        
        # Add input as span event
        span.add_event("tool.input", attributes={"input": str(input_data)[:500]})
        
        try:
            yield span_ctx
            
            # Add output as span event
            if span_ctx.get("success"):
                span.set_status(Status(StatusCode.OK))
                span.add_event(
                    "tool.output",
                    attributes={"output": str(span_ctx.get("output"))[:500]}
                )
            else:
                span.set_status(Status(StatusCode.ERROR))
                if span_ctx.get("error"):
                    span.record_exception(Exception(span_ctx["error"]))
                    
        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.record_exception(e)
            span_ctx["error"] = str(e)
            raise
```

**Benefits**:
- ✅ Consistent with existing `retrieval_span` pattern
- ✅ Automatic trace correlation via OpenTelemetry
- ✅ Exportable to any OTel-compatible backend (Jaeger, Tempo, etc.)
- ✅ Langfuse already uses OTel, so spans appear there too
- ✅ Structured attributes for filtering/querying

## Implementation Priority

### 🔴 High Priority

1. **MCP Tools Integration** - Universal tool access
2. **Input Validation** - Security critical
3. **Tool Metadata** - Foundation for other improvements

### 🟡 Medium Priority

4. **Rate Limiting** - Performance and abuse prevention
5. **Execution Timeout** - Stability
6. **Output Sanitization** - Security

### 🟢 Low Priority

7. **Audit Logging** - Compliance and debugging
8. **Tool Versioning** - Long-term maintenance

## Summary

These improvements will make the Dispatcher Agent:
- **More Universal**: MCP tools integration
- **More Secure**: Input validation, metadata-based security, rate limiting
- **More Reliable**: Timeouts, output sanitization
- **More Observable**: Audit logging, metadata
