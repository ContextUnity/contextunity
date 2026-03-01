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
| **LiteLLM** | Universal adapter | `litellm.py` |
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

## Plugin Architecture

Because ContextRouter acts as the central brain for multiple distinct projects (like `ContextCommerce` or Medical systems), it cannot contain domain-specific logic in its core.

The Router supports a dynamic plugin system. When the router boots, it discovers plugins which inject specific domain knowledge into the global context, allowing the router to adapt its capabilities based on the connected tenant.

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
