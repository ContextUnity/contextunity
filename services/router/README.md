---
title: "ContextRouter"
doc_type: guide
---

# ContextRouter

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](../../LICENSE)
[![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-orange.svg)](https://github.com/langchain-ai/langgraph)

ContextRouter is the **AI Gateway and Agent Orchestration** layer of the [ContextUnity](https://github.com/ContextUnity) ecosystem. Built on LangGraph, it compiles validated manifests into tenant-scoped agent workflows, routes model requests across configured providers/pools, and delegates durable memory and traces to Brain.

> **Canonical architecture & invariants:** [ContextRouter architecture](../../docs/architecture/router-architecture.md), [ADR-0022](../../docs/adr/0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md), [ADR-0023](../../docs/adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`DispatcherService`](src/contextunity/router/service/dispatcher_service.py) | Router gRPC servicer (`RegisterManifest`, `ExecuteAgent`, `StreamAgent`, `ExecuteTool`, `IntrospectRegistrations`) |
| [`RouterPermissionInterceptor`](src/contextunity/router/service/interceptors.py) | Router gRPC authz interceptor (`RegisterManifest` verifies registration authority in handler) |
| [`PlatformToolRegistry`](src/contextunity/router/cortex/compiler/platform_registry.py) | Built-in platform tool registry for Brain/Worker/Shield/generation adapters |
| [`RunRecorder`](src/contextunity/router/modules/observability/run_recorder_port.py) | Bounded execution trace evidence port |

---

## What is it for?

- **Agent Orchestration** — LangGraph state machines for complex reasoning workflows
- **LLM Provider Routing** — OpenAI, Anthropic, Vertex AI, Groq, Perplexity, local models with model pools and automatic fallback
- **Graph Compiler** — Declarative YAML templates compiled into executable LangGraph pipelines
- **SQL Analytics** — Natural language to SQL with auto-verification
- **Tool Integration** — Federated tool execution via bidirectional gRPC streams
- **Streaming & Events** — Structured `StreamAgent` progress, `text_delta`, `tool_start`, `tool_end`, `brain_event`, and `result` events

---

## Quick Start

```bash
# Start gRPC server
export REDIS_URL="redis://localhost:6379/0"
export CU_ROUTER_DEFAULT_LLM="openai/gpt-5.6-luna"
export OPENAI_API_KEY="sk-..."
uv run python -m contextunity.router

# Run tests
uv run --package contextunity-router pytest
```

---

## Architecture

```
src/contextunity/router/
├── modules/                      # Capability modules (models, connectors, observability, transformers)
├── cortex/                       # AI orchestration (LangGraph agents)
│   ├── graphs/                   # Graph definitions
│   │   └── dispatcher.py         # Central graph router
│   ├── compiler/                 # ⭐ Graph compiler engine
│   │   ├── builder.py            # build_from_template(), build_local_graph()
│   │   ├── template_loader.py    # YAML → Pydantic validation
│   │   ├── topology.py           # Edge auto-completion, tool ref parsing
│   │   ├── node_factory.py       # Node compilation (type → executor)
│   │   ├── platform_registry.py  # PlatformToolRegistry
│   │   ├── platform_tools/       # Built-in router/brain/shield/worker tools
│   │   └── templates/            # ⭐ YAML graph templates (3 built-in)
│   │       ├── gardener.yaml     # Product normalisation
│   │       ├── enricher.yaml     # Product enrichment (also used by writer)
│   │       └── news_pipeline.yaml # News processing
├── service/                      # gRPC service (mixin-based dispatcher)
├── core/                         # Config, plugin system, registry
│   └── plugins.py                # PluginManifest + PluginContext (capability-mediated)
├── api/                          # REST/HTTP (FastAPI)
└── cli/                          # CLI commands
```

---

## Graph Compiler

ContextRouter uses a **template-driven graph architecture**. You describe each pipeline topology in YAML:

```yaml
# cortex/templates/gardener.yaml
name: gardener
nodes:
  - name: fetch_products
    type: tool
    tool_binding: federated:export_products_for_normalization
  - name: classify
    type: tool
    tool_binding: router_classify # universal LLM capability
    config:
      taxonomy_key: taxonomy
      response_format: json
  - name: write_results
    type: tool
    tool_binding: federated:update_normalized_products
edges:
  - from: __start__
    to: fetch_products
  - from: fetch_products
    to: classify
  - from: classify
    to: write_results
  - from: write_results
    to: __end__
```

The compiler transforms this into a LangGraph `StateGraph` with security wrapping, config validation, and cycle detection.

### Platform Tools

Universal LLM capabilities that any project can compose:

| Tool | Capability |
|------|-----------|
| `router_classify` | Taxonomy / intent classification |
| `router_generate_content` | Structured content generation |
| `router_review_content` | Quality review + correction |
| `router_filter_content` | Content filtering / validation |
| `router_plan_content` | Editorial / batch planning |
| `router_match_semantic` | Semantic similarity matching |
| `router_rlm_process` | Massive context RLM execution (50k+ items) |

All tools enforce `frozen=True` + `extra="forbid"` Pydantic configs and require `router:execute` scope.

---

## Federated Toolkits

Projects handle custom side-effects (e.g. database execution) by declaring `FederatedToolkit` classes in their SDK, which the Router invokes over a secure bidirectional gRPC stream. No credentials ever leave your infrastructure. 

```yaml
# In project's contextunity.project.yaml
router:
  toolkits:
    - name: DatabaseToolkit
  graph:
    commerce_pipeline:
      toolkits:
        - name: ContentToolkit
          exclude: ["destructive_tool"]
```

---

## Plugin System

ContextRouter can be extended with **declarative YAML plugins** — self-contained directories that register custom tools, LLM providers, data connectors, or transformers without modifying core code.

> **Plugins extend Router capabilities. Manifests define graphs.** These are complementary layers with zero overlap.

```
my-plugin/
  plugin.yaml       # Manifest: name, version, capabilities
  plugin.py          # Entry point with on_load(ctx)
```

```yaml
# plugin.yaml
name: "custom-weather-tool"
version: "1.0.0"
capabilities:
  - tools
entry_point: "plugin.py"
```

```python
# plugin.py
def on_load(ctx):
    from langchain_core.tools import tool

    @tool
    def get_weather(city: str) -> str:
        """Get weather for a city."""
        return f"22°C in {city}"

    ctx.register_tool(get_weather)
```

### Capabilities

| Capability | Registration Method | Use Case |
|:-----------|:-------------------|:---------|
| `tools` | `ctx.register_tool()` | Custom LLM function-calling tools |
| `providers` | `ctx.register_provider()` | New LLM provider backends |
| `connectors` | `ctx.register_connector()` | Data source adapters |
| `transformers` | `ctx.register_transformer()` | Processing stages |
| `graphs` | `ctx.register_graph()` | Project graph state machines |

Plugins are scanned from directories listed in `settings.toml` under `[plugins].paths`. See [Router Architecture](../../docs/architecture/router-architecture.md) for the plugin and manifest boundaries.

### Model Resolution

Models resolve through a 3-level hierarchy (first non-empty wins):

```
Per-node model  →  Graph defaults.model  →  CU_ROUTER_DEFAULT_LLM
```

Example — different models per graph, different models per node:

```yaml
default_graph: gardener
graph:
  gardener:
    template: "yaml:gardener"
    overrides:
      defaults:
        model: vertex/gemini-2.5-flash        # fast + cheap for classification

  enricher:
    template: "yaml:enricher"
    overrides:
      defaults:
        model: openai/gpt-4o                  # quality for content generation
      nodes:
        review:
          model: anthropic/claude-sonnet-4     # Claude is strong at review

```

### Recursive Language Models

RLM wraps a base LLM with a Python REPL for recursive work over large inputs. Router callers can use `rlm/` models or the `router_rlm_process` platform tool. Commerce product classification is exposed as the standalone `matcher_classify` tool backed by `platform:classify` and a named model pool in its project manifest.

---

## Supported LLM Providers

Local single-operator installs can also use [CLI subscriptions](../../docs/architecture/router-architecture.md#operator-local-cli-subscriptions) for Claude, Codex, and Gemini (off by default).

| Provider | Key | Use Case |
|----------|-----|----------|
| **Vertex AI** | `vertex/gemini-2.5-flash` | Production, multimodal |
| **OpenAI** | `openai/gpt-5.6-luna` | General purpose |
| **Anthropic** | `anthropic/claude-sonnet-4` | Reasoning, analysis |
| **Perplexity** | `perplexity/sonar` | Web-grounded search |
| **Groq** | `groq/llama-3.3-70b-versatile` | Ultra-fast inference |
| **OpenRouter** | `openrouter/deepseek/deepseek-r1` | 100+ models |
| **Local** | `local/llama3.2` | Privacy, development |
| **RLM** | `rlm/gpt-5.6-luna` | Massive context (50k+ items) |

---

## Core Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `ROUTER_PORT` | `50050` | gRPC server port |
| `REDIS_URL` | — | Service discovery and persistence |
| `CU_ROUTER_DEFAULT_LLM` | `openai/gpt-5.6-luna` | Baseline LLM |
| `CU_ROUTER_FALLBACK_LLMS` | — | Comma-separated global fallback chain |
| `TYPESAFE_API_KEY` | — | TypeSafe provider credential |
| `CU_BRAIN_GRPC_URL` | — | Override for Brain host |
| `CU_SHIELD_GRPC_URL` | — | Override for Shield host |

Select TypeSafe in a graph node as `typesafe/jevai` or `typesafe/jev-1.13.0`. The provider uses the configured key and reports provider token usage and cost through `UsageStats`. When a GraphRun has an active `RouterCensor` policy, `ModelInvocationGateway` checks remaining token and cost budgets before each provider attempt and rejects an unaffordable attempt before network I/O. TypeSafe documents model pricing on its [model page](https://docs.typesafe.ai/models).

Commerce product classification is declared directly under `router.tools` and uses the `fast_classifier` model pool. This lets the host invoke `matcher_classify` as a standalone tool with its manifest-defined instructions and model candidates.

---

## Security

ContextRouter enforces multi-layer security:
- **SPOT Pattern** — `ContextToken` is the sole source of identity (no user_id/tenant_id in payloads)
- **SecureNode Wrapping** — every compiled node enforces token scope (attenuated per-node)
- **Shield-backed prompts** — enterprise prompts are fetched from Shield with `node:{project_id}:{node_name}` identity and checked against `prompt_version`
- **Config Immutability** — frozen Pydantic schemas block runtime injection
- **Three-Layer Registration** — tenant binding → permission check → Redis ownership verification
- **Shield scan tool** — the `shield_scan` platform tool checks `final_output` for prompt injection and jailbreak patterns; the node fails when the text exceeds the [Shield scan limit](../../docs/architecture/shield-service.md#firewall-scans) (Enterprise)

---

## Further Reading

- **Full Documentation**: [ContextRouter Docs](../../docs/architecture/router-architecture.md)
- **Manifest Specification**: [Manifest Specification](../../docs/architecture/manifest-specification.md)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under the Apache License 2.0 — see [LICENSE](../../LICENSE).
