---
title: "Plugin Architecture"
description: "How to extend ContextRouter with custom graphs, tools, connectors, and providers."
---

**ContextRouter** uses a loosely coupled plugin architecture that enables external libraries to inject custom logic, graphs, and connectors without touching the core framework.

## Current Registry Capabilities

Out of the box, ContextUnity eagerly loads plugins via explicit configuration (`PluginsConfig` and `CLI` args). The entire platform relies heavily on **Automatic Discovery**:

### 1. Tool Discovery
`modules/tools/__init__.py` exposes an internal plugin hook `discover_all_tools()`.

Various modules dynamically register tools ranging from Database Queries and Email connectivities to RAG memory:
- **Connectors**: `Google`, `SMTP`, `IMAP` connectors.
- **Commerce**: `SQL`, custom `Cognee KG` queries.
- **Brain Memory**: `remember_fact()`, `recall_facts()`.
- **Security**: ContextShield validations.

Tools immediately register their schema in the Brain catalog, allowing semantic search retrieval (`_index_tool_in_brain()`).

### 2. Provider Selection
Providers define data sources and LLM backends (Postgres, Redis, Vertex AI, Anthropic).
They are selected dynamically at startup or mid-execution based on project configuration limits.

### 3. Graph Packaging
Graphs are fully modular. `cortex/graphs/` registers packages like `commerce`, `news_engine`, `rag_retrieval`, and `analytics`. Any external python package can export a `StateGraph`, which the Dispatcher assigns using intents.

```python
# Custom graph package
@register_graph("marketing_workflow")
def create_marketing_graph():
    workflow = StateGraph(AgentState)
    # ... Add Nodes ...
    return workflow
```

## Plugin Manifest & Sandboxing (Roadmap)

While the default system seamlessly injects `.py` scripts via `registry.scan(plugin_dir)`, future roadmap phases introduce rigid manifests and execution sandboxing for third-party extensions.

### 1. `plugin.yaml` Manifest
Third-party providers will soon be required to provide a manifesto declaring its compatible Router version and expected execution capabilities.

```yaml
name: my-plugin
version: 1.0.0
description: Custom enrichment tools
requires:
  contextrouter: ">=0.9.0"
capabilities:
  - tools
  - graphs
entry_point: plugin.py
```

### 2. Capability Mediation (`PluginContext`)
Today plugins run with full ambient access (they can query DB connections or environments if imported). A future `PluginContext` will inject isolated permissions.

```python
class PluginContext:
    def register_tool(self, tool: BaseTool) -> None:
        if "tools" not in self._capabilities:
            raise PermissionError("Plugin lacks 'tools' capability")
        register_tool(tool)
```

With Capability Mediation, a plugin that only parses PDFs will have no access to the Postgres connector or global security tools.
