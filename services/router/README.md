# ContextRouter

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE.md)
[![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-orange.svg)](https://github.com/langchain-ai/langgraph)

ContextRouter is the **AI Gateway and Agent Orchestration** layer of the [ContextUnity](https://github.com/ContextUnity) ecosystem. Built on LangGraph, it routes LLM requests across 13 providers with automatic fallback, orchestrates multi-step agent workflows, and delegates memory to Brain.

---

## What is it for?

- **Agent Orchestration** — LangGraph state machines for complex reasoning workflows
- **LLM Provider Routing** — OpenAI, Anthropic, Vertex AI, Groq, Perplexity, local models with automatic fallback
- **Graph Compiler** — Declarative YAML templates compiled into executable LangGraph pipelines
- **RAG Pipeline** — Retrieval-Augmented Generation with Brain as backend
- **SQL Analytics** — Natural language to SQL with auto-verification
- **Tool Integration** — Federated tool execution via bidirectional gRPC streams
- **Protocol Adapters** — Telegram, AG-UI, A2A event formats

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
├── modules/                      # Capability modules (models, tools, RAG)
├── cortex/                       # AI orchestration (LangGraph agents)
│   ├── graphs/                   # Graph definitions
│   │   ├── dispatcher.py         # Central graph router
│   │   ├── compiler/             # ⭐ Graph compiler engine
│   │   │   ├── builder.py        # build_from_template(), build_local_graph()
│   │   │   ├── template_loader.py # YAML → Pydantic validation
│   │   │   ├── topology.py       # Edge auto-completion, tool ref parsing
│   │   │   ├── node_factory.py   # Node compilation (type → executor)
│   │   │   ├── platform_registry.py # PlatformToolRegistry
│   │   │   └── platform_tools/   # 22 modules, 29 registered bindings
│   │   └── rag_retrieval/        # RAG node implementations
│   └── templates/                # ⭐ YAML graph templates (5 built-in)
│       ├── retrieval_augmented.yaml  # Unified RAG + SQL
│       ├── gardener.yaml             # Product normalisation
│       ├── enricher.yaml             # Product enrichment (also used by writer)
│       ├── rlm_bulk_matcher.yaml     # RLM-based bulk matching
│       └── news_pipeline.yaml        # News processing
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

Plugins are scanned from directories listed in `settings.toml` under `[plugins].paths`. See the [Plugin System docs](../../website/src/content/docs/router/yaml-plugins.md) for the full API reference.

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

  rlm_bulk_matcher:
    template: "yaml:rlm_bulk_matcher"
    overrides:
      defaults:
        model: rlm/gpt-5.6-luna               # RLM wraps Luna with REPL
```

### Recursive Language Models

RLM wraps a base LLM with a Python REPL for recursive work over large inputs. Router callers can use `rlm/` models or the `router_rlm_process` platform tool. Commerce product matching uses its registered `commerce_jev_matcher` graph for typed, closed-option classification.

---

## Supported LLM Providers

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
| `JEV_API_KEY` | — | Credential for the pinned System One classification model |
| `CU_ROUTER_JEV_ENABLED` | `false` | Enable paid System One calls after process and GraphRun admission |
| `CU_ROUTER_JEV_MAX_CONCURRENT_REQUESTS` | `1` | Process-local concurrent request ceiling (maximum `4`) |
| `CU_ROUTER_JEV_MAX_PROCESS_SPEND_MICROS` | `0` | Process-lifetime worst-case reservation ceiling in microdollars |
| `CU_BRAIN_GRPC_URL` | — | Override for Brain host |
| `CU_SHIELD_GRPC_URL` | — | Override for Shield host |

System One admission supports the pinned `jev-1.13.0` model and makes one provider attempt per paid reservation. Router reserves the maximum documented request quote of 2,688 microdollars against the configured process ceiling and the active GraphRun budget before sending HTTPS. The per-process ceiling resets when that Router process restarts. An unknown provider outcome retains its reservation; concurrency releases when the request exits. GraphRun accounting records the provider-reported input-token charge through the normal model invocation recorder. Enablement requires a nonzero process ceiling and an active GraphRun with remaining cost budget. Router denies aliases and unpriced model versions. TypeSafe documents the model price on its [model page](https://docs.typesafe.ai/models) and the request token ceiling in its [API reference](https://docs.typesafe.ai/api).

The Commerce `commerce_jev_matcher` graph binds its C1 verifier to `node:classify`. Keep Router runtime evidence enabled (the default), set `CU_ROUTER_TASK_DAG_LIFECYCLE_V1=true` and `CU_ROUTER_VERDICT_MID_EXEC_ENABLED=true`, set a bounded `CU_ROUTER_VERDICT_MAX_COST_MICROS`, and set `CU_BRAIN_UDB_ENABLED=true` so Censor evidence reads are available. The caller token needs `router:execute`, `memory:read`, and `trace:read`; execution evidence also needs `trace:write`. The classification node uses `privacy:anonymize`, `privacy:check_pii`, and `privacy:deanonymize` scopes. Secure nodes retain the Brain read scopes only while a Censor is active, and capability attenuation denies a caller that lacks them before the paid node executes.

---

## Security

ContextRouter enforces multi-layer security:
- **SPOT Pattern** — `ContextToken` is the sole source of identity (no user_id/tenant_id in payloads)
- **SecureNode Wrapping** — every compiled node enforces token scope (attenuated per-node)
- **Shield-backed prompts** — enterprise prompts are fetched from Shield with `node:{project_id}:{node_name}` identity and checked against `prompt_version`
- **Config Immutability** — frozen Pydantic schemas block runtime injection
- **Three-Layer Registration** — tenant binding → permission check → Redis ownership verification
- **Shield Pre-LLM Guard** — input scanning for prompt injection (Enterprise)

---

## Further Reading

- **Full Documentation**: [ContextRouter on Astro Site](../../website/src/content/docs/router/)
- **Graph Compiler Deep Dive**: [Graph Compiler & Templates](../../website/src/content/docs/router/graph-compiler.md)
- **Plugin System**: [Plugin System & PluginContext API](../../website/src/content/docs/router/yaml-plugins.md)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under the terms specified in [LICENSE.md](LICENSE.md).
