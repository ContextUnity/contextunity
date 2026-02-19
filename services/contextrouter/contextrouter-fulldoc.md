# ContextRouter — Full Documentation

**The Reasoning Engine of ContextUnity**

ContextRouter is the AI Gateway and Agent Orchestration layer. It hosts LangGraph-based agents, manages LLM provider routing with automatic fallback, and coordinates multi-step reasoning workflows using the ContextUnit protocol.

---

## Overview

ContextRouter sits at the center of the ContextUnity ecosystem, receiving requests from various protocols (Telegram, Web, API) and orchestrating responses through AI agents. It delegates memory operations to ContextBrain and business logic to ContextCommerce.

### Key Responsibilities

1. **Agent Orchestration** — LangGraph state machines for complex workflows
2. **LLM Routing** — Intelligent provider selection with fallback (OpenAI, Anthropic, Vertex AI, local)
3. **RAG Pipeline** — Retrieval-Augmented Generation with Brain as backend
4. **Protocol Adapters** — Telegram, AG-UI, A2A event formats
5. **Tool Integration** — Exposes Brain (search) and Commerce (products) as LLM tools

### ContextUnit Protocol

All data flowing through ContextRouter uses the ContextUnit protocol from ContextCore:

```python
from contextcore import ContextUnit, ContextToken

unit = ContextUnit(
    payload={"query": "What is RAG?"},
    provenance=["connector:telegram", "graph:rag"],
    security=SecurityScopes(read=["knowledge:read"])
)

# Every stage adds to provenance
unit.provenance.append("step:generation")
```

---

## Architecture

```
src/contextrouter/
├── modules/                             ← Capability modules
│   ├── models/
│   │   ├── registry.py                  ← LLM provider registry, BUILTIN_LLMS
│   │   ├── base.py                      ← BaseLLMProvider
│   │   ├── types.py                     ← ModelRequest, error types
│   │   ├── llm/                         ← 13 LLM providers
│   │   │   ├── openai.py                ← OpenAI (GPT-5, o1, o3)
│   │   │   ├── anthropic.py             ← Anthropic (Claude Sonnet/Haiku)
│   │   │   ├── vertex.py                ← Google Vertex AI (Gemini)
│   │   │   ├── perplexity.py            ← Perplexity (Sonar)
│   │   │   ├── groq.py                  ← Groq (Llama ultra-fast)
│   │   │   ├── rlm.py                   ← RLM (Recursive Language Model)
│   │   │   ├── huggingface.py           ← HuggingFace Inference
│   │   │   ├── hf_hub.py                ← HuggingFace Hub
│   │   │   ├── openrouter.py            ← OpenRouter (multi-provider)
│   │   │   ├── litellm.py               ← LiteLLM (universal adapter)
│   │   │   ├── local_openai.py          ← Local OpenAI-compat (Ollama, vLLM)
│   │   │   ├── openai_batch.py          ← OpenAI Batch API
│   │   │   ├── runpod.py                ← RunPod inference
│   │   │   └── _openai_compat.py        ← Shared OpenAI-compat base
│   │   └── embeddings/                  ← Embedding providers
│   │       ├── huggingface.py
│   │       └── vertex.py
│   │
│   ├── retrieval/rag/                   ← RAG pipeline (modular)
│   │   ├── pipeline.py
│   │   ├── pipeline_helpers.py
│   │   └── pipeline_retrieval.py
│   │
│   ├── providers/storage/brain.py       ← BrainProvider integration
│   ├── connectors/                      ← Protocol connectors (Telegram, etc.)
│   ├── tools/                           ← LLM tool registry
│   ├── transformers/                    ← Data transformers
│   ├── protocols/                       ← Communication protocols (A2A, AG-UI)
│   └── observability/                   ← Tracing/metrics integration
│
├── cortex/                              ← AI orchestration core
│   ├── graphs/                          ← LangGraph agent definitions
│   │   ├── dispatcher.py               ← Central graph router
│   │   ├── dispatcher_agent/           ← Dispatcher agent implementation
│   │   ├── rag_retrieval/              ← RAG pipeline graph
│   │   ├── commerce/
│   │   │   ├── gardener/               ← Taxonomy classifier
│   │   │   └── matcher/                ← Product linking (RLM-based)
│   │   ├── news_engine/                ← Multi-stage news pipeline
│   │   │   ├── harvest/                ← News discovery
│   │   │   ├── archivist/              ← Content validation/filtering
│   │   │   ├── showrunner/             ← Editorial planning
│   │   │   └── agents/                 ← Generation + personas
│   │   ├── analytics/                  ← Data analytics graphs
│   │   ├── sql_analytics/              ← SQL-based analytics
│   │   └── self_healing/               ← Auto-recovery graphs
│   │
│   ├── services/graph/                  ← Graph execution service (modular)
│   │   ├── local.py                    ← LocalGraphService
│   │   └── postgres.py                 ← PostgresGraphService
│   │
│   ├── runners/                         ← Graph entry points (invoke/stream)
│   ├── subagents/                       ← Sub-agent orchestration
│   ├── prompting/                       ← Prompt management
│   ├── callbacks/                       ← LangChain callbacks
│   ├── checkpointing/                   ← State persistence
│   ├── evals/                           ← Evaluation framework
│   └── utils/                           ← Cortex utilities
│
├── service/                             ← gRPC service layer (mixin-based)
│   ├── dispatcher_service.py           ← DispatcherService (composes mixins)
│   ├── server.py                       ← gRPC server setup
│   ├── payloads.py                     ← Request/response payloads
│   ├── helpers.py                      ← Service helpers (parse_unit, etc.)
│   ├── security.py                     ← validate_dispatcher_access, token checks
│   ├── decorators.py                   ← @require_security, @log_rpc, @handle_errors
│   ├── tool_factory.py                ← Dynamic tool creation (stream-only)
│   ├── stream_executors.py            ← StreamExecutorManager (bidi stream routing)
│   └── mixins/                         ← Service decomposition
│       ├── execution.py               ← ExecuteDispatcher, StreamDispatcher, ExecuteAgent
│       ├── registration.py            ← RegisterTools, DeregisterTools
│       ├── stream.py                  ← ToolExecutorStream (bidi callback handler)
│       └── persistence.py             ← Redis-backed registration persistence
│
├── core/                                ← Configuration and infrastructure
│   ├── config/                         ← Config management
│   ├── plugins.py                      ← Plugin manifest, context, loading
│   ├── agent_config_cache.py           ← Agent permission cache (TTL)
│   └── tokens.py                       ← Token utilities
│
├── api/                                 ← REST/HTTP API layer
├── cli/                                 ← CLI commands
│   └── commands/                       ← CLI subcommands
└── utils/                               ← Shared utilities
```

### Modular Design (400-Line Code Scale)

All modules follow the 400-Line Code Scale standard:
- **cortex/services/graph/**: Split from monolithic graph.py (~540 lines → 3 modules)
- **modules/retrieval/rag/**: Pipeline split into focused modules (~330 lines → 3 modules)
- **news_engine/*/**: Each stage (harvest, archivist, showrunner, agents) has extracted prompts, utils, heuristics

---

## Integration with ContextUnity

ContextRouter is the orchestration hub that connects all ContextUnity services:

| Service | Role | How Router Uses It |
|---------|------|-------------------|
| **ContextCore** | Shared types, ContextUnit, gRPC contracts | Types, tokens, protos |
| **ContextBrain** | Knowledge storage and RAG | Search, memory, taxonomy via gRPC |
| **ContextWorker** | Background task execution | Triggers workflows via Temporal |
| **ContextCommerce** | E-commerce platform | Products, enrichment, matching |

### BrainProvider

All memory operations delegate to ContextBrain:

```python
from contextrouter.modules.providers.storage import BrainProvider

brain = BrainProvider(config)
results = await brain.search("product taxonomy", limit=10)
related = await brain.graph_search(["entity:123"], depth=2)
```

---

## Project Registration & ToolExecutorStream

External projects connect to Router via gRPC to register their tools and graphs.
SQL tools are executed remotely in the project's process via a **bidirectional gRPC stream** — database credentials never leave the project boundary.

### Registration Flow

```
Project (Acme)                         Router
     │                                    │
     ├── RegisterTools ────────────────►  │  ← Creates tool shell (no DSN)
     │   payload: {project_id, tools,     │
     │    graph, config}                  │
     │                                    │
     ├── ToolExecutorStream ◄──────────► │  ← Bidi stream opens
     │   ready: {project_id, tools}       │
     │                                    │
     │   ... user asks question ...       │
     │                                    │
     │  ◄── execute: {tool, sql, id}  ────┤  ← Router sends SQL via stream
     │                                    │
     │  ──► result: {columns, rows, id} ──┤  ← Project executes locally, returns
     │                                    │
```

### Key Design Decisions

1. **DSN Isolation**: `DATABASE_URL` never leaves the project process. Router has no access to the database.
2. **No new ports**: ToolExecutorStream runs on the same gRPC port as RegisterTools.
3. **Stream-only execution**: SQL tools require an active ToolExecutorStream. If the stream is disconnected, the tool returns an error.
4. **Auto-reconnect**: Projects maintain the stream with automatic reconnection and exponential backoff.
5. **Project-side validation**: SQL is validated (SELECT/WITH only, forbidden keywords) in the project before execution.

### Registration Code (Project Side)

```python
# 1. Register tools and graph
stub.RegisterTools(ContextUnit(payload={
    "project_id": "my_project",
    "tools": [{
        "name": "execute_sql",
        "type": "sql",
        "config": {
            "project_id": "my_project",  # for stream routing
            "schema_description": "...",
            "read_only": True,
        }
    }],
    "graph": {"name": "my_project", "template": "sql_analytics", ...}
}))

# 2. Open bidi stream — become remote SQL executor
start_executor_stream(router_url, database_url, "my_project")
```

### StreamExecutorManager (Router Side)

Singleton that tracks active project streams:

```python
from contextrouter.service.stream_executors import get_stream_executor_manager

manager = get_stream_executor_manager()

# Check if project stream is connected
if manager.is_available("acme", "execute_analytics_sql"):
    result = await manager.execute("acme", "execute_analytics_sql", {"sql": "..."})
```

### Security

- **RegisterTools** requires `tools:register` write scope
- **ToolExecutorStream** requires `tools:execute` permission in ContextToken
- SQL validation enforced on the project side (SELECT/WITH only)
- Statement timeout and row limits applied per tool config

---

## Agents (cortex/graphs/)

### 1. Dispatcher (`dispatcher.py`)

Central graph router. Selects which agent graph to execute based on:
- Request type (chat, enrichment, matching)
- Configuration flags
- User context

### 2. RAG Retrieval (`rag_retrieval/`)

Standard Retrieval-Augmented Generation pipeline:
1. **Retrieve** — Query Brain for relevant context
2. **Rerank** — Score and filter results  
3. **Generate** — LLM response with citations

### 3. Commerce Agents (`commerce/`)

#### Gardener Agent
Taxonomy classification and product enrichment.
- Input: Unclassified products from Commerce
- Process: Semantic matching against Brain taxonomy
- Output: Category assignments, attributes extraction

#### Matcher Agent  
Supplier-to-catalog product linking with RLM support for massive datasets.
- Input: Supplier products + catalog products
- Process: Multi-factor matching (name, brand, attributes)
- Output: Matched pairs with confidence scores

### 4. News Engine (`news_engine/`)

Multi-stage news curation pipeline:

#### Harvest
- Fetches news from multiple sources via Perplexity Sonar
- Extracts facts with structured JSON output
- Deduplicates via semantic similarity

#### Showrunner
- Creates editorial plan based on themes
- Assigns stories to AI personas
- Curates content flow

#### Agents (Generation)
- Parallel generation with semaphore-based concurrency
- Each persona has unique voice prompts
- Outputs formatted posts with source attribution

---

## Model Registry

All LLM usage MUST go through the model registry:

```python
from contextrouter.modules.models import model_registry

# Configuration-driven selection with fallback
model = model_registry.get_llm_with_fallback(
    key=config.models.default_llm,
    fallback_keys=config.models.fallback_llms,
    strategy="fallback",
    config=config,
)

# Specific provider (when needed)
model = model_registry.create_llm("perplexity/sonar", config=config)
```

### Supported Providers (13 LLM + 2 Embedding)

| Provider | Module | Models | Use Case |
|----------|--------|--------|----------|
| **Vertex AI** | `vertex.py` | Gemini 2.0, 2.5 Pro | Primary (Google Cloud) |
| **OpenAI** | `openai.py` | GPT-5-mini, o1, o3 | General purpose, reasoning |
| **Anthropic** | `anthropic.py` | Claude Sonnet 4, Haiku | Reasoning, analysis |
| **Perplexity** | `perplexity.py` | Sonar | Web-grounded search |
| **Groq** | `groq.py` | Llama 3.3 70B | Ultra-fast inference |
| **RLM** | `rlm.py` | Recursive LM | Massive context (50k+ items) |
| **OpenRouter** | `openrouter.py` | Multi-provider | Aggregated access |
| **LiteLLM** | `litellm.py` | Universal | Adapter for any provider |
| **Local OpenAI** | `local_openai.py` | Ollama, vLLM | Development, privacy |
| **RunPod** | `runpod.py` | Custom models | GPU inference |
| **HuggingFace** | `huggingface.py` | HF Inference | HuggingFace models |
| **HF Hub** | `hf_hub.py` | HF Hub models | Direct hub access |
| **OpenAI Batch** | `openai_batch.py` | GPT batch | Async batch processing |

**Embeddings**: HuggingFace (`embeddings/huggingface.py`), Vertex AI (`embeddings/vertex.py`)

### Error Handling & Fallback

The `FallbackModel` handles provider failures automatically:

```python
# Quota exhaustion → immediate fallback (no retries)
except ModelQuotaExhaustedError:
    logger.warning(f"Model {key} quota exhausted, trying fallback")
    continue

# Rate limiting → fallback with delay
except ModelRateLimitError:
    logger.warning(f"Model {key} rate limited")
    continue
```

### Reasoning Models

OpenAI reasoning models (gpt-5, o1, o3) require special handling:

```python
# Use max_completion_tokens, not max_tokens
# Include extra budget for chain-of-thought reasoning
if is_reasoning_model:
    bind_kwargs["max_completion_tokens"] = 8000  # 4k reasoning + 4k response
```

---

## Configuration

### Environment Variables

```bash
# Core
CONTEXTROUTER_DEFAULT_LLM="openai/gpt-5-mini"
CONTEXTROUTER_FALLBACK_LLMS="anthropic/claude-sonnet-4,vertex/gemini-2.0-flash"

# Brain connection
BRAIN_MODE="grpc"
BRAIN_GRPC_HOST="localhost:50051"

# LLM providers
GOOGLE_CLOUD_PROJECT="my-project"
OPENAI_API_KEY="sk-..."
ANTHROPIC_API_KEY="..."
PERPLEXITY_API_KEY="pplx-..."

# Observability
LANGFUSE_SECRET_KEY="..."
LANGFUSE_PUBLIC_KEY="..."
```

### Config Classes

```python
from contextrouter.core.config import RouterConfig

config = RouterConfig.from_env()
# Access: config.models, config.brain, config.providers
```

---

## Plugin Architecture

ContextRouter supports a manifest-based plugin system for extending functionality without modifying core code.

### Plugin Structure

Each plugin is a directory containing:

```
plugins/
└── my-plugin/
    ├── plugin.yaml    # Manifest (required)
    └── plugin.py      # Entry point (default)
```

### Plugin Manifest (`plugin.yaml`)

```yaml
name: my-enrichment-plugin
version: 1.0.0
description: Custom enrichment tools for product data
author: Acme Corp
requires:
  contextrouter: ">=0.9.0"
capabilities:
  - tools
  - graphs
entry_point: plugin.py
```

**Capabilities** restrict what a plugin can register:

| Capability | Allows |
|------------|--------|
| `tools` | `ctx.register_tool()` |
| `graphs` | `ctx.register_graph()` |
| `connectors` | `ctx.register_connector()` |
| `providers` | `ctx.register_provider()` |
| `transformers` | `ctx.register_transformer()` |

### Entry Point

The entry point module must export an `on_load(ctx: PluginContext)` function:

```python
# plugin.py
from langchain_core.tools import tool

def on_load(ctx):
    @tool
    def product_enrichment(query: str) -> str:
        """Enrich product data with external sources."""
        return f"Enriched: {query}"

    ctx.register_tool(product_enrichment)
```

### Plugin Loading

Plugins are loaded at CLI startup from paths in config:

```toml
# settings.toml
[plugins]
paths = ["/path/to/plugins"]
```

The `scan()` function iterates plugin subdirectories, validates manifests, checks version compatibility, and calls `on_load(ctx)`. Attempting to register without the required capability raises `PermissionError`.

---

## Adding New Functionality

See `CONTRIBUTING.md` for complete Golden Paths:

1. **Adding LLM Provider** — Create module + BUILTIN_LLMS + config + tests
2. **Adding Config Section** — Pydantic BaseSettings with env aliases
3. **Adding Cortex Graph** — StateGraph + state TypedDict + dispatcher registration
4. **Adding Tool** — `@tool_registry.register` decorator
5. **Adding Plugin** — Create subdirectory with `plugin.yaml` + `on_load(ctx)` entry point

---

## CLI

```bash
# Run as API server
contextrouter serve --host 0.0.0.0 --port 8000

# Run specific agent
contextrouter run gardener --input products.json

# Check configuration
contextrouter config show
```

---

## Testing

```bash
# Run all tests
uv run pytest

# Run specific test category
uv run pytest -m unit
uv run pytest -m integration

# With coverage
uv run pytest --cov=contextrouter
```

---

## Key Files Reference

| File | Purpose |
|------|---------|
| `cortex/graphs/dispatcher.py` | Agent graph router |
| `cortex/graphs/rag_retrieval/graph.py` | RAG pipeline |
| `cortex/graphs/commerce/gardener/graph.py` | Taxonomy classifier |
| `cortex/graphs/news_engine/graph.py` | News engine orchestration |
| `cortex/graphs/news_engine/harvest/steps.py` | News discovery |
| `cortex/graphs/news_engine/harvest/json_parser.py` | Robust JSON extraction |
| `cortex/graphs/news_engine/archivist/steps.py` | Content validation |
| `cortex/graphs/news_engine/archivist/filters.py` | Banned keywords, thresholds |
| `cortex/graphs/news_engine/showrunner/steps.py` | Editorial planning |
| `cortex/graphs/news_engine/showrunner/heuristics.py` | Content scoring |
| `cortex/graphs/news_engine/agents/generation.py` | Post generation |
| `cortex/graphs/news_engine/agents/personas.py` | Agent persona definitions |
| `cortex/graphs/news_engine/agents/language_tool.py` | Ukrainian proofreading |
| `cortex/services/graph/` | Modular GraphService |
| `cortex/services/graph/local.py` | LocalGraphService |
| `cortex/services/graph/postgres.py` | PostgresGraphService |
| `modules/models/registry.py` | LLM provider registry, BUILTIN_LLMS |
| `modules/models/types.py` | ModelRequest, error types |
| `modules/retrieval/rag/pipeline.py` | RAG pipeline core |
| `modules/retrieval/rag/pipeline_helpers.py` | Pipeline helper functions |
| `modules/retrieval/rag/pipeline_retrieval.py` | Retrieval logic |
| `modules/providers/storage/brain.py` | Brain integration |
| `core/plugins.py` | Plugin manifest, context, loading |
| `core/config/main.py` | Configuration management |
| `core/config/security.py` | Security policies, default permissions |
| `core/agent_config_cache.py` | Agent permission cache (TTL, ContextView) |
| `cortex/runners/chat.py` | RAG entry points (invoke/stream) |
| `service/stream_executors.py` | StreamExecutorManager — bidi stream routing |
| `service/tool_factory.py` | Dynamic tool creation (stream-only) |
| `service/mixins/stream.py` | ToolExecutorStream bidi handler |

---

## Security & Token Minting

### Agent-Aware Token Minting

When security is enabled, Router mints a `ContextToken` for each request. The token's permissions are determined by:

1. **Default permissions** from `SecurityPoliciesConfig` (config-driven)
2. **Agent max permissions** from ContextView (cached in `AgentConfigCache`, TTL 5 min)
3. **Effective = intersection** — `intersect_permissions(agent_max, default)`

```python
# In chat runners (invoke_agent / stream_agent):
token = await _mint_access_token(user_ctx, agent_id="rag-agent")

# Without agent_id — uses default permissions from config
token = await _mint_access_token(user_ctx)
```

### AgentConfigCache

Fetches agent permission profiles from ContextView's `AdminService.GetAgentConfig` and caches them in-memory:

```python
from contextrouter.core.agent_config_cache import get_agent_config_cache

cache = get_agent_config_cache()
profile = await cache.get_agent_permissions("my-agent", default_permissions=(...))
# profile.permissions — expanded tuple
# profile.allowed_tools, profile.denied_tools — tool whitelists
# profile.profile_name — e.g. "rag_full", "commerce"
```

### Permission Profiles (from ContextCore)

Predefined profiles in `contextcore.permissions.PROJECT_PROFILES`:

| Profile | Permissions |
|---------|-------------|
| `rag_readonly` | `graph:rag`, `brain:read`, `memory:read` |
| `rag_full` | + `memory:write`, `trace:write` |
| `commerce` | `graph:commerce`, `brain:read`, `brain:write` |
| `medical` | `graph:medical`, + memory, + `zero:anonymize` |
| `admin` | `admin:all` (superadmin) |

---

## Service Notes

### Dispatcher Security and API Parity

- REST and gRPC dispatcher surfaces must expose equivalent security controls.
- Tool-level allow/deny lists are enforced by a graph-level guard prior to tool execution.
- The `security_guard_node` uses `has_tool_access()` from `contextcore.permissions` for token-based enforcement, falling back to `allowed_tools`/`denied_tools` state lists.
- `extract_tool_names(token.permissions)` pre-populates `allowed_tools` from the token at state initialization.
- `check_tool_scope()` classifies tool risk: `SAFE` → auto-execute, `CONFIRM` → HITL interrupt, `DENY` → block.
- HITL mechanism: when a `ToolRisk.CONFIRM` tool is invoked, `security_guard_node` pauses the graph via `langgraph.types.interrupt()` and waits for human approval (`hitl_approved`).
- All security events (blocked calls, HITL confirmations) are accumulated in `state['security_flags']` for trace enrichment.
- Security violation events are observable and auditable.

### Token as Single Point of Truth (SPOT)

Identity fields are **never** carried in request payloads. `ContextToken` is the exclusive source of truth for:

| Field | Source | Used By |
|-------|--------|---------|
| `user_id` | `token.user_id` | Trace metadata, memory personalization |
| `tenant_id` | `token.allowed_tenants[0]` | Tenant isolation, cache keys, Brain queries |

**Payload contract**: `ExecuteDispatcherPayload` and `ExecuteAgentPayload` contain **only** execution context — messages, agent_id, config, platform. No `user_id`, `tenant_id`, or `permissions`.

```python
# Router resolves tenant from token, never from payload
def _resolve_tenant_id(token) -> str:
    if token and token.allowed_tenants:
        return token.allowed_tenants[0]
    return "default"
```

This eliminates token-payload conflicts and prevents privilege escalation via payload injection.

### Graph Access Control

- RAG graph runner checks `has_graph_access(token.permissions, "rag")` before invocation.
- Tokens are minted with `SecurityPoliciesConfig.default_permissions` which includes `graph:rag` by default.
- Graph-level access denial raises `PermissionError` before execution.

### Dispatcher Runtime Memory and Caching

- Redis-backed session memory supports continuity and multi-instance behavior.
- Cache strategy is layered: in-memory hot cache plus Redis persistence.
- TTL selection must follow data freshness and sensitivity requirements.
- Tenant-aware cache keys are required for isolation.

### Dispatcher Integration Direction

- MCP/discovery and tool metadata/rate-limit/timeout capabilities are tracked as platform-hardening priorities.
- Any new tool execution path must include input validation and audit span coverage.

### Transformer and NER Guidance

- NER and transformer composition guidance remains part of service reference.
- New transformer additions should follow modular registration and envelope-based enrichment patterns.

### Trace Reflection Nodes

- Both RAG and Dispatcher graphs have `reflect` END nodes that log execution traces.
- `reflect_interaction` (RAG) captures tool_calls, token_usage, timing, and records episodes via `brain.add_episode()` and `brain.log_trace()`.
- `reflect_dispatcher` (Dispatcher) captures similar data with dispatcher-specific metadata (iterations, message count).
- Both reflect nodes enrich traces with `security_flags` from state — blocked tools, HITL events, and permission denials are visible in trace metadata.
- Reflection nodes never block — errors are caught and logged.

### Brain Memory Tools

- `brain_memory_tools.py` provides 4 LangChain tools for persistent memory:
  - `remember_episode` — record conversational episodes
  - `recall_episodes` — retrieve relevant past interactions
  - `learn_user_fact` — persist user preferences/facts
  - `recall_user_facts` — retrieve known user facts
- Tools are auto-registered in `discover_all_tools()` and available to the dispatcher agent.

---

## Links

- **Documentation**: https://contextrouter.dev
- **Repository**: https://github.com/ContextUnity/contextrouter
- **API Reference**: https://contextrouter.dev/reference/

---

*Last updated: February 2026*
