# OpenFang A2A Bridge Plugin for ContextRouter

## source

Agent-to-Agent (A2A) integration between OpenFang (Rust-based Agent OS) and ContextRouter (AI Gateway).

## summary

Implement a ContextRouter plugin (`openfang-bridge`) that exposes a lightweight HTTP endpoint within the Router process, allowing OpenFang to delegate cognitive workloads. OpenFang manages all external I/O (Telegram, Slack, webhooks, autonomous tasks); ContextRouter acts as a stateless brain — receives structured A2A envelopes, wraps them in `ContextUnit`, routes through the existing `Dispatcher` graph, and returns results.

**Separation of concerns:**
- OpenFang owns: transport, authentication, session management, messenger connectors, background scheduling.
- ContextRouter owns: LLM orchestration, RAG, tool execution, observability, tenant isolation.
- The bridge owns: protocol translation (OpenFang ↔ ContextUnit), provenance tagging, error mapping.

## architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  OpenFang (Agent OS, Rust)                                      │
│  ┌────────┐ ┌────────┐ ┌──────────┐ ┌────────────────────────┐  │
│  │Telegram│ │ Slack  │ │ Webhooks │ │ Autonomous Scheduler   │  │
│  └───┬────┘ └───┬────┘ └────┬─────┘ └───────────┬────────────┘  │
│      └──────────┴───────────┴───────────────────┘               │
│                        │                                         │
│                HTTP POST (JSON)                                  │
│         ┌──────────────▼──────────────┐                         │
└─────────┤  /v1/openfang/invoke        ├─────────────────────────┘
          └──────────────┬──────────────┘
                         │
┌────────────────────────▼────────────────────────────────────────┐
│  ContextRouter Process                                          │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  openfang-bridge plugin (loaded via plugin.yaml)         │   │
│  │                                                          │   │
│  │  1. Parse OpenFangPayload                                │   │
│  │  2. Wrap in ContextUnit(provenance=["connector:openfang"])│   │
│  │  3. Build LangChain messages from payload                │   │
│  │  4. Call invoke_dispatcher() / stream_dispatcher()       │   │
│  │  5. Map result → OpenFang response format                │   │
│  └────────────────────────┬─────────────────────────────────┘   │
│                           │                                      │
│  ┌────────────────────────▼─────────────────────────────────┐   │
│  │  Dispatcher Graph (LangGraph)                            │   │
│  │  ┌──────────┐  ┌──────────┐  ┌───────────────────────┐  │   │
│  │  │ Classify  │→│ Route    │→│ Tool Execution / LLM  │  │   │
│  │  └──────────┘  └──────────┘  └───────────────────────┘  │   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  Supporting services (via gRPC)                          │   │
│  │  Brain (vector store) · Shield (policy) · Zero (PII)    │   │
│  └──────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────┘
```

### Key architectural constraints

1. **Plugin is process-local.** The bridge runs inside the ContextRouter process using `asyncio.create_task`. No separate container required.
2. **No messenger secrets in Router.** All auth tokens, API keys, and session state remain inside OpenFang's process. The bridge receives pre-authenticated, structured data only.
3. **Stateless bridge.** Conversation state is managed via ContextRouter's Redis-backed checkpointing (keyed by `tenant_id:session_id`). The plugin itself stores nothing.
4. **Standard ContextUnit protocol.** All data flowing through the Dispatcher is wrapped in `ContextUnit`. The `provenance` chain marks origin as `connector:openfang` for observability and policy routing.

## file structure

```
plugins/openfang-bridge/
├── plugin.yaml           # Manifest: name, version, capabilities
├── plugin.py             # Entry point: on_load(ctx), server lifecycle
├── server.py             # FastAPI app with /v1/openfang/* endpoints
├── models.py             # Pydantic request/response schemas
├── bridge.py             # Core logic: payload → ContextUnit → Dispatcher
└── tests/
    ├── __init__.py
    ├── test_models.py    # Schema validation tests
    ├── test_bridge.py    # Unit tests for ContextUnit wrapping
    └── test_server.py    # Integration tests (TestClient)
```

## plugin manifest (`plugin.yaml`)

```yaml
name: openfang-bridge
version: 1.0.0
description: "Agent-to-Agent bridge between OpenFang Agent OS and ContextRouter Dispatcher."
author: ContextUnity
requires:
  contextrouter: ">=0.9.0"
capabilities:
  - connectors
  - tools
entry_point: plugin.py
enabled: true
```

**Manifest validation rules** (enforced by `PluginManifest` in `contextrouter.core.plugins`):
- `name`: lowercase alphanumeric + dashes, matches `^[a-z0-9][a-z0-9._-]*$`
- `version`: semver `^\d+\.\d+\.\d+`
- `entry_point`: must be `.py`, no path traversal (`..`, `/`, `\`)
- `capabilities`: enum subset of `tools | graphs | connectors | providers | transformers`

## implementation details

### `models.py` — Request/Response schemas

```python
"""Pydantic models for OpenFang ↔ Bridge communication."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class OpenFangRequest(BaseModel):
    """Inbound request from OpenFang Agent OS.

    Maps to the minimal A2A invoke contract:
    - session_id: OpenFang's conversation/session identifier
    - tenant_id: ContextUnity tenant for multi-tenant isolation
    - message: User-facing text content
    - platform: Origin messenger (telegram, slack, webhook, autonomous)
    - metadata: Arbitrary KV pairs (user_id, language, attachments, etc.)
    """

    session_id: str = Field(..., min_length=1, max_length=256)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=32_000)
    platform: str = Field(default="openfang")
    metadata: dict[str, Any] = Field(default_factory=dict)
    # Optional: streaming mode (future — SSE/WebSocket)
    stream: bool = Field(default=False)


class OpenFangResponse(BaseModel):
    """Response returned to OpenFang Agent OS."""

    status: str = "success"
    trace_id: str
    output: str  # Final text response from Dispatcher
    metadata: dict[str, Any] = Field(default_factory=dict)


class OpenFangError(BaseModel):
    """Error response returned on failure."""

    status: str = "error"
    error: str
    error_code: str = "INTERNAL_ERROR"
    trace_id: str | None = None
```

### `bridge.py` — Core orchestration logic

```python
"""Core bridge logic: OpenFang payload → ContextUnit → Dispatcher → response."""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.router.cortex.runners.dispatcher import invoke_dispatcher

from .models import OpenFangRequest, OpenFangResponse

logger = get_contextunit_logger(__name__)


async def handle_invoke(request: OpenFangRequest) -> OpenFangResponse:
    """Process an OpenFang A2A invoke request.

    Steps:
    1. Create ContextUnit with provenance marker
    2. Convert message to LangChain message format
    3. Delegate to Dispatcher graph via standard runner
    4. Extract final AI message from graph state
    5. Return structured response
    """
    # 1. Create ContextUnit for protocol compliance and tracing
    unit = ContextUnit(
        payload={
            "message": request.message,
            "session_id": request.session_id,
            "platform": request.platform,
        },
        provenance=["connector:openfang"],
    )

    trace_id = str(unit.trace_id)
    logger.info(
        "OpenFang invoke: tenant=%s session=%s trace=%s platform=%s",
        request.tenant_id,
        request.session_id,
        trace_id,
        request.platform,
    )

    # 2. Build LangChain messages
    messages = [{"role": "user", "content": request.message}]

    # 3. Merge metadata, inject openfang-specific fields
    metadata = {
        **request.metadata,
        "openfang_trace": trace_id,
        "connector": "openfang",
        "platform": request.platform,
    }

    # 4. Invoke the existing Dispatcher graph
    result = await invoke_dispatcher(
        messages=messages,
        tenant_id=request.tenant_id,
        session_id=request.session_id,
        platform=request.platform,
        metadata=metadata,
        trace_id=trace_id,
    )

    # 5. Extract final response text
    output_text = _extract_response_text(result)

    return OpenFangResponse(
        trace_id=trace_id,
        output=output_text,
        metadata={"graph_iterations": result.get("iteration", 0)},
    )


def _extract_response_text(result: dict[str, Any]) -> str:
    """Extract the final AI message text from Dispatcher graph state.

    The Dispatcher graph returns state with a 'messages' list.
    The last AI message contains the final response.
    """
    messages = result.get("messages", [])
    if not messages:
        return ""

    last_msg = messages[-1]

    # LangChain BaseMessage
    if hasattr(last_msg, "content"):
        return str(last_msg.content)

    # Dict format
    if isinstance(last_msg, dict):
        return last_msg.get("content", "")

    return str(last_msg)
```

### `server.py` — FastAPI endpoint

```python
"""Lightweight HTTP server for OpenFang A2A bridge.

Runs inside the ContextRouter process as an async background task.
Default bind: 127.0.0.1:8999 (localhost only — OpenFang connects locally
or via an SSH tunnel / internal network).
"""

from __future__ import annotations

import os

from contextunity.core import get_contextunit_logger
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from .bridge import handle_invoke
from .models import OpenFangError, OpenFangRequest

logger = get_contextunit_logger(__name__)

app = FastAPI(
    title="OpenFang Bridge",
    description="A2A bridge endpoint for OpenFang → ContextRouter Dispatcher",
    version="1.0.0",
    docs_url="/v1/openfang/docs",
    redoc_url=None,
)


@app.post("/v1/openfang/invoke", response_model=None)
async def invoke(request: OpenFangRequest):
    """Handle an invoke request from OpenFang.

    Translates the payload into a ContextUnit, runs it through the
    Dispatcher graph, and returns the final AI response.
    """
    try:
        response = await handle_invoke(request)
        return response.model_dump()
    except Exception as e:
        logger.exception("OpenFang invoke failed: %s", e)
        error = OpenFangError(
            error="Internal dispatcher error",
            error_code="DISPATCHER_ERROR",
        )
        raise HTTPException(status_code=500, detail=error.model_dump()) from e


@app.get("/v1/openfang/health")
async def health():
    """Health check endpoint for OpenFang connectivity verification."""
    return {"status": "ok", "plugin": "openfang-bridge", "version": "1.0.0"}


def get_bind_host() -> str:
    """Resolve bind host from environment."""
    return os.environ.get("OPENFANG_BRIDGE_HOST", "127.0.0.1")


def get_bind_port() -> int:
    """Resolve bind port from environment."""
    return int(os.environ.get("OPENFANG_BRIDGE_PORT", "8999"))
```

### `plugin.py` — Entry point

```python
"""OpenFang Bridge plugin entry point.

Loaded by ContextRouter's plugin scanner when the plugin directory
is discovered under a configured plugins path.

Lifecycle:
1. ContextRouter scans plugin dirs → finds plugin.yaml
2. Parses manifest → validates capabilities (connectors, tools)
3. Imports this module → calls on_load(ctx: PluginContext)
4. on_load registers the connector marker and starts the HTTP server
"""

from __future__ import annotations

import asyncio

from contextunity.core import get_contextunit_logger
from contextunity.router.core.plugins import PluginContext

logger = get_contextunit_logger(__name__)


def on_load(ctx: PluginContext) -> None:
    """Standard ContextUnity plugin entry point.

    Args:
        ctx: Capability-gated plugin context. Provides access to
             register_connector, register_tool, etc.
    """
    logger.info("Loading plugin: %s v%s", ctx.name, ctx.version)

    # Register connector marker in the global registry
    # This makes the connector discoverable via ComponentFactory
    class OpenFangConnector:
        """Marker connector for OpenFang A2A bridge.

        The actual HTTP endpoint runs as a background task.
        This class exists for registry introspection and plugin summary.
        """

        name = "openfang"

        def test_connection(self) -> bool:
            return True

    ctx.register_connector("openfang", OpenFangConnector)

    # Start the HTTP server as a background task
    _start_bridge_server()

    logger.info(
        "OpenFang Bridge loaded: %s",
        ctx.summary(),
    )


def _start_bridge_server() -> None:
    """Launch the FastAPI server as an asyncio background task.

    The server runs inside the existing ContextRouter event loop.
    It binds to localhost by default (configurable via env).
    """
    import uvicorn

    from .server import app, get_bind_host, get_bind_port

    host = get_bind_host()
    port = get_bind_port()

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="info",
        access_log=False,  # Reduce noise in Router logs
    )
    server = uvicorn.Server(config)

    # Schedule the server in the running event loop
    loop = asyncio.get_event_loop()
    loop.create_task(server.serve())

    logger.info("OpenFang Bridge HTTP endpoint starting on %s:%d", host, port)
```

## configuration

The plugin requires no new entries in `SharedConfig` or `SharedSecurityConfig` — it is self-contained. Configuration is via environment variables (read in `server.py`):

| Variable | Default | Description |
|---|---|---|
| `OPENFANG_BRIDGE_HOST` | `127.0.0.1` | Bind address for the HTTP endpoint |
| `OPENFANG_BRIDGE_PORT` | `8999` | Bind port for the HTTP endpoint |

To enable the plugin, add the plugin directory to `settings.toml`:

```toml
[plugins]
paths = [
    "./plugins",
]
```

Or place the `openfang-bridge/` directory under an existing configured plugins path.

## security considerations

1. **No API keys in Router.** Messenger tokens, OAuth credentials, and external API keys remain exclusively in the OpenFang process. The bridge never sees them.
2. **Localhost binding.** Default bind is `127.0.0.1` — the endpoint is not exposed externally. For remote OpenFang instances, use SSH tunnels or internal VPN.
3. **ContextToken passthrough.** If OpenFang holds a signed `ContextToken`, it can pass it via the `metadata.access_token` field. The bridge will forward it to `invoke_dispatcher(access_token=...)` for permission enforcement.
4. **Provenance chain.** Every request is tagged with `provenance=["connector:openfang"]`, providing an audit trail in Langfuse/Brain traces.
5. **No new attack surface on gRPC.** The bridge uses the internal Python runner API (`invoke_dispatcher`), not the gRPC interface. The gRPC interceptor (`RouterPermissionInterceptor`) is not bypassed — it simply isn't involved for internal calls. If external gRPC access is needed in the future, OpenFang should use the standard `ExecuteDispatcher` RPC with a signed token.

## integration testing plan

### Phase 1: Unit tests (no external services)

```python
# tests/test_models.py
def test_valid_request():
    req = OpenFangRequest(
        session_id="sess-001",
        tenant_id="acme",
        message="What is the weather today?",
        platform="telegram",
    )
    assert req.session_id == "sess-001"

def test_request_validation():
    with pytest.raises(ValidationError):
        OpenFangRequest(session_id="", message="")  # min_length=1
```

```python
# tests/test_bridge.py
async def test_contextunit_provenance():
    """Verify ContextUnit is created with correct provenance."""
    from contextunity.core.sdk.contextunit import ContextUnit

    unit = ContextUnit(
        payload={"message": "test"},
        provenance=["connector:openfang"],
    )
    assert "connector:openfang" in unit.provenance
    assert unit.unit_id is not None
    assert unit.trace_id is not None
```

### Phase 2: Integration tests (with mock Dispatcher)

```python
# tests/test_server.py
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from plugins.openfang_bridge.server import app

client = TestClient(app)

def test_health_endpoint():
    resp = client.get("/v1/openfang/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

@patch("plugins.openfang_bridge.bridge.invoke_dispatcher", new_callable=AsyncMock)
def test_invoke_endpoint(mock_dispatcher):
    mock_dispatcher.return_value = {
        "messages": [{"role": "assistant", "content": "It is sunny."}],
        "iteration": 1,
    }
    resp = client.post("/v1/openfang/invoke", json={
        "session_id": "test-001",
        "tenant_id": "default",
        "message": "What is the weather?",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert "sunny" in data["output"]
    assert data["trace_id"]

    # Verify Dispatcher was called with correct args
    mock_dispatcher.assert_called_once()
    call_kwargs = mock_dispatcher.call_args.kwargs
    assert call_kwargs["tenant_id"] == "default"
    assert call_kwargs["session_id"] == "test-001"
```

### Phase 3: End-to-end (with running ContextRouter)

1. **Start ContextRouter** with plugins path pointing to `openfang-bridge`:
   ```bash
   export OPENFANG_BRIDGE_PORT=8999
   ./infrastructure/scripts/start_contextunity_services.sh services
   ```

2. **Verify plugin loaded** — check Router logs for:
   ```
   [Plugin:openfang-bridge] Registered connector: openfang
   OpenFang Bridge HTTP endpoint starting on 127.0.0.1:8999
   ```

3. **Simulate OpenFang A2A call:**
   ```bash
   curl -X POST http://127.0.0.1:8999/v1/openfang/invoke \
        -H "Content-Type: application/json" \
        -d '{
              "session_id": "test-session-001",
              "tenant_id": "default",
              "message": "Summarize the latest product updates.",
              "platform": "telegram",
              "metadata": {"user_id": "u-42", "language": "en"}
            }'
   ```

4. **Validate response:**
   ```json
   {
     "status": "success",
     "trace_id": "a1b2c3d4...",
     "output": "Here are the latest product updates...",
     "metadata": {"graph_iterations": 2}
   }
   ```

5. **Verify observability:** Check Langfuse traces for `connector:openfang` provenance and `platform=telegram` metadata.

## dependencies

The plugin requires `fastapi` and `uvicorn` at runtime. These should be added as optional dependencies in `contextunity.router`'s `pyproject.toml`:

```toml
[project.optional-dependencies]
openfang = ["fastapi>=0.115.0", "uvicorn>=0.34.0"]
```

Or installed separately in the Router's virtualenv.

## implementation milestones

1. ⬜ Create `plugins/openfang-bridge/` directory structure
2. ⬜ Write `plugin.yaml` manifest
3. ⬜ Implement `models.py` (request/response schemas)
4. ⬜ Implement `bridge.py` (ContextUnit wrapping + Dispatcher invocation)
5. ⬜ Implement `server.py` (FastAPI endpoints)
6. ⬜ Implement `plugin.py` (entry point + server lifecycle)
7. ⬜ Unit tests for models and bridge logic
8. ⬜ Integration tests with mock Dispatcher
9. ⬜ End-to-end test with running Router
10. ⬜ Add streaming support (SSE for `stream_dispatcher`)
11. ⬜ Add ContextToken forwarding from OpenFang metadata
12. ⬜ Add rate limiting / request validation middleware
13. ⬜ Documentation in contextrouter-fulldoc.md

## done criteria

- Plugin loads successfully when Router starts with the plugins path configured
- Health endpoint returns `200 OK`
- Invoke endpoint correctly wraps payload in ContextUnit and returns Dispatcher output
- `provenance=["connector:openfang"]` is visible in Langfuse traces
- All tests pass (`pytest plugins/openfang-bridge/tests/`)
- No messenger secrets or external API keys exist within the Router process
