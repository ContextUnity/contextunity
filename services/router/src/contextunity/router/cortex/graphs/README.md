# Cortex Graphs

This directory contains **graph definitions** (topology and wiring).

Business logic lives in:
- `ContextRouter/cortex/steps/` (pure-ish step functions)
- `ContextRouter/modules/` (capabilities: providers/connectors/transformers)

## Structure

```
graphs/
├── dispatcher.py         # Central graph selection (by config/registry)
├── dispatcher_agent/     # Intent router across registered graphs
├── compiler/             # YAML/template graph compiler
└── states/               # Shared state schemas
```

## `dispatcher.py` (central graph selection)

Dispatches to the correct graph based on configuration.

```python
from contextunity.router.cortex.graphs import compile_graph

# Use config (router.graph setting)
graph = compile_graph()

# Or explicit graph
graph = compile_graph("rlm_bulk_matcher")
```

**Priority:**
1. `router.override_path` — custom Python path (power-user)
2. `graph_registry` — registered via `@register_graph`
3. Built-in: `rag_retrieval`, `rlm_bulk_matcher`, `dispatcher`

## `rag_retrieval.py` (RAG pipeline)

Handles chat/QA with retrieval:

```
START → extract_query → fetch_memory → detect_intent
                                           ↓
                              [should_retrieve?]
                              ↓              ↓
                          retrieve      →  generate
                              ↓              ↓
                          suggest       →  reflect → END
```

**Typical invocation** via runners:
```python
from contextunity.router.cortex.runners.chat import stream_agent, invoke_agent
```

## Registering Custom Graphs

```python
from contextunity.router.core.registry import register_graph

@register_graph("my_custom")
def build_my_graph():
    workflow = StateGraph(MyState)
    # ... add nodes, edges
    return workflow.compile()
```

Then use via config:
```
router.graph = "my_custom"
```
