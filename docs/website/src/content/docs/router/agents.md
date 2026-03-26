---
title: Agent Orchestration
description: LangGraph-based agent definition and LLM provider routing.
---

ContextRouter uses [LangGraph](https://github.com/langchain-ai/langgraph) for agent orchestration. Each agent is a state machine that processes requests through a series of nodes with conditional routing.

## Model Registry & Fallbacks

ContextRouter never hardcodes LLM provider clients (like `openai.ChatCompletion`). Instead, all AI generation is routed through a unified **Model Registry**.

This registry ensures high availability. If the primary model (e.g., `openai/gpt-5-mini`) experiences a rate limit or a 500 error from the provider, the registry automatically retries against the configured `fallback_keys` (e.g., Anthropic or Vertex) without failing the user request.

**Project vs Global Fallback:**
By default, projects (downstream clients acting as remote agents) must specify their own `fallback_keys` payload when registering graphs with the Router. If they don't, no fallback is executed.
However, Router administrators can enable a **global safety net** by configuring `CONTEXTROUTER_ALLOW_GLOBAL_FALLBACK=true` and `CONTEXTROUTER_FALLBACK_LLMS=...` in the Router's `.env`. When enabled, the Router will automatically use these global fallback models for any project that didn't provide its own list.

```python
from contextrouter.modules.models import model_registry

model = model_registry.get_llm_with_fallback(
    key="openai/gpt-5-mini",
    fallback_keys=["anthropic/claude-sonnet-4", "vertex/gemini-2.5-flash"],
    strategy="fallback",
    config=config,
)

response = await model.generate(request)
```

### Supported Providers

| Provider | Models | Backend |
|----------|--------|---------|
| **OpenAI** | GPT-5, GPT-5-mini, o1, o3 | `openai.py` |
| **Anthropic** | Claude Sonnet 4, Haiku | `anthropic.py` |
| **Vertex AI** | Gemini 2.5 Flash/Pro | `vertex.py` |
| **Groq** | Llama (ultra-fast inference) | `groq.py` |
| **Perplexity** | Sonar (web-grounded) | `perplexity.py` |
| **RLM** | Recursive Language Model | `rlm.py` |
| **HuggingFace** | HF Inference / Hub | `huggingface.py` |
| **OpenRouter** | Multi-provider gateway | `openrouter.py` |
| **Local** | Ollama, vLLM (OpenAI-compat) | `local_openai.py` |
| **RunPod** | Serverless inference | `runpod.py` |

## Agent Graphs (State Machines)

To handle complex, multi-step workflows (like verifying news, parsing catalogs, or resolving medical anomalies), ContextRouter represents processes as Directed Acyclic Graphs (DAGs).

These Agent graphs are defined in `cortex/graphs/` using LangGraph's `StateGraph`. This allows agents to:
1. Have a defined, immutable state at each step.
2. Route conditionally (e.g., if a tool fails, route back to the LLM to fix the arguments).
3. Produce deterministic execution traces for the [ContextView](../concepts/glossary/#contextview) dashboard.

![router-agents](../../../assets/diagrams/router-agents.svg)

### Built-in Graphs

| Graph | Purpose | Location |
|-------|---------|----------|
| **Dispatcher** | Central request routing | `graphs/dispatcher.py` |
| **RAG Retrieval** | Knowledge retrieval pipeline | `graphs/rag_retrieval/` |
| **Gardener** | Product taxonomy classification | `graphs/commerce/gardener/` |
| **Matcher** | Product linking (RLM-based) | `graphs/commerce/matcher/` |
| **News Engine** | Multi-stage news pipeline | `graphs/news_engine/` |
| **Analytics** | Data analytics pipeline | `graphs/analytics/` |
| **Self-healing** | Auto-recovery logic | `graphs/self_healing/` |

## Plugin Architecture & Manifest Assembly

Because ContextRouter acts as the central brain for multiple distinct projects, it does not contain hardcoded project-specific pipelines. Instead, Graph Architecture is **manifest-driven** and assembled dynamically when a project connects.

Projects register their graphs in two ways using `contextunity.project.yaml`:

### 1. Template Instantiation 
Used for standardized topologies (like RAG or Medical SQL Analyst). The project references a predefined `template` and provides `nodes` just to pass configuration (like prompts and model keys). The `type` and `description` fields of nodes are ignored for templates.
```yaml
router:
  graph:
    id: "nszu_analyst"
    template: "sql_analytics"
    nodes:
      - name: "planner"
        model: "openai/gpt-5-mini"
```

### 2. Custom Dynamic Assembly
Used when a project needs a unique topology (like Pink Pony). If `template` isn't provided, or is explicitly set to `custom` (without quotes), ContextRouter dynamically compiles a StateGraph from the declarative `nodes` and `edges`.

```yaml
router:
  graph:
    id: "pinkpony"
    template: custom # Or simply omit template
    nodes:
      - name: "tech_reporter"
        type: "llm"  # Required for custom
        model: "openai/gpt-5-mini"
      - name: "store_outputs"
        type: "tool"
    edges:
      - from: "__start__"
        to: "tech_reporter"
      # Conditional routing (Agentic Loops)
      - from: "tech_reporter"
        condition_key: "agent_action"
        condition_map:
          "call_tool": "store_outputs"
          "finish": "__end__"
```
ContextRouter's `CustomGraphBuilder` natively translates `nodes` into execution blocks (`make_llm_node`, `make_tool_node`) and constructs a parallel LangGraph `StateGraph` directly from the `edges`, including cyclic conditional routing.


## Legacy Python Plugins
(Deprecated) Historically, the router supported a dynamic python plugin system:

```python
from contextrouter.core.plugins import PluginManager

# Plugins register connectors, transformers, providers
plugin_manager = PluginManager()
plugin_manager.discover_plugins()
```

Plugins can register:
- **Connectors** — new data sources
- **Transformers** — new processing stages (NER, classification, etc.)
- **Providers** — new storage backends
- **Tools** — new LLM function calling tools
