---
title: Tool System
description: Platform tools, bi-directional tool execution, and the federated tool registry.
---

ContextRouter's tool system is built on two complementary patterns: **platform tools** for internal LLM capabilities, and **federated tools** for secure bi-directional execution on consumer projects.

## Platform Tools

Platform tools are atomic, domain-agnostic LLM capabilities registered in the `PlatformToolRegistry`. They are the building blocks that YAML graph templates compose into pipelines.

Each platform tool:
- Has a **Pydantic config schema** (`frozen=True`, `extra="forbid"`)
- Requires **`router:execute` token scope**
- Wraps exceptions in **`PlatformServiceError`**
- Has **zero domain imports** — pure LLM capability

### Registry Architecture

All 29 platform tool bindings are registered at startup via `register_all_platform_tools()`:

```python
# cortex/graphs/compiler/platform_tools/__init__.py
def register_all_platform_tools(registry: PlatformToolRegistry) -> None:
    """Wire all platform tool modules into the registry."""
    register_rag_tools(registry)          # 8 RAG pipeline tools
    register_sql_tools(registry)          # 4 SQL analytics tools
    register_router_content_tools(registry)  # 7 universal content tools
    register_rlm_tools(registry)          # 1 RLM processing tool
    register_language_tools(registry)     # 1 grammar/spelling tool
    register_brain_tools(registry)        # 3 Brain integration tools
    register_shield_tools(registry)       # 1 Shield scanning tool
    register_worker_tools(registry)       # 2 Worker workflow tools
    register_zero_tools(registry)         # 1 Zero privacy tool
```

### Tool Categories

See [Graph Compiler — Platform Tools](/router/graph-compiler/#platform-tools) for the complete binding reference.

## Federated Tools (Bi-Directional Execution)

In typical LLM applications, the orchestrator needs direct access to databases or APIs to execute tools. This creates a massive security liability — the central Mind would need credentials for every connected project (the Confused Deputy problem).

ContextRouter solves this with **Bi-Directional Tool Binding** via the `ToolExecutorStream`. External projects connect to Router which acts purely as a "Cognition Provider". When the LLM decides to run a tool like `export_products`, Router does *not* execute it. Instead, it streams the tool request back down the persistent connection to the client project. The client executes locally inside its own VPC, and streams the result back up to the LLM.

*See also: [ContextUnity Security Scope](/core/security-scope/), [BiDi Execution](/router/bidi-execution/)*

### How it works

```
Consumer Project                    Router (Cognition Provider)
     │                                    │
     │  RegisterManifest(yaml)           │
     │  ──────────────────────────────▶  │  Compile graphs + validate tools
     │                                    │
     │  ToolExecutorStream()             │
     │  ◀─────────────────────────────── │  Graph node needs federated tool
     │                                    │
     │  Execute locally (own DB/API)     │
     │  ──────────────────────────────▶  │  Return result to graph
     │                                    │
```

### Declaring Federated Tools in Manifest

Consumer projects do **not** declare a graph-level `federated_tools` map. Federated BiDi tools are discovered from:

1. **`toolkits:`** on the router or per-graph — toolkit classes register `@federated_tool` handlers.
2. **Template nodes** — YAML templates list `type: tool` nodes with `tool_binding: federated:<tool_name>`.
3. **Inline** graphs — each project tool node uses `type: tool` or inferred tool type with a namespaced binding, e.g. `tool_binding: federated:medical_sql`, with optional `meta` (`handler`, `source`, `toolkit`).

```yaml
router:
  toolkits:
    - GardenerTools
  graph:
    gardener:
      template: "yaml:gardener"
      config:
        taxonomy_version: "v2"
```

**Tool isolation**: Tools attached via a graph’s template + toolkits apply only to that compiled graph. Router derives the BiDi tool list from `federated:*` node bindings for registration.

### Implementing a Federated Tool

```python
from contextunity.core.sdk.tools import federated_tool

@federated_tool("export_products_for_normalization")
async def export_products_for_normalization(state: dict) -> dict:
    """Export products from the consumer's catalogue for normalisation."""
    products = await fetch_products_from_local_db(state.get("filters", {}))
    return {"products": products}
```

The `@federated_tool` decorator registers the handler in the project `ToolRegistry`. At `RegisterManifest` time, Router validates that every template `type: tool` node with `tool_binding: federated:*` is satisfied by generated bundle tools from explicit graph bindings or `toolkits`.

## Tool Registration Flow

```
1. Consumer sends RegisterManifest(yaml) via gRPC
2. Router parses manifest → loads template → validates:
   a. All `federated:*` tool bindings have handlers from explicit bindings or toolkits ✓
   b. All platform tool_bindings exist in PlatformToolRegistry ✓
   c. DAG is valid (no cycles, no phantom nodes) ✓
3. Graph compiled and cached by (tenant_id, graph_name)
4. Consumer opens ToolExecutorStream() — persistent BiDi connection
5. On ExecuteAgent(graph="gardener"):
   - Platform nodes execute locally in Router
   - Federated nodes stream requests to consumer via BiDi
6. Both kinds emit a unified `tool_result` trace event (`status`, `duration_ms`, `handler`, `source`, `toolkit`, `error`)
```
