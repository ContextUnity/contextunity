# Plugin Architecture

> **Canonical Status (2026-03-16)**: Moved under `plans/unity/_in_progress` because this plan conflicts with the new manifest-first integration model.
> It is preserved as an active input, but it must now be reconciled with the unified `contextunity.project.yaml` contract before further implementation.


> **Status**: PLAN (partially implemented)
> **Updated**: 2026-02-14

## Overview

Extensibility architecture for ContextRouter. Plugins allow external code to register graphs, tools, connectors, and providers without modifying the core.

## Current State (What Already Exists)

### ✅ Implemented — Plugin Scanning

`core/registry.py` → `scan(plugin_dir)` — imports all `.py` files from a directory:

```python
# core/registry.py
def scan(plugin_dir: Path) -> None:
    """Scan a directory for Python plugins and import them."""
    for plugin_file in plugin_dir.glob("*.py"):
        spec = importlib.util.spec_from_file_location(module_name, plugin_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
```

Called from CLI startup:

```python
# cli/app.py
for plugin_path in cfg.plugins.paths or []:
    scan(Path(plugin_path))
```

### ✅ Implemented — Plugin Config

```python
# core/config/providers.py
class PluginsConfig(BaseModel):
    """User plugin directories to scan eagerly (explicit opt-in)."""
    paths: list[str] = Field(default_factory=list)
```

### ✅ Implemented — Tool Discovery (De-facto Plugin System)

`modules/tools/__init__.py` → `discover_all_tools()` — automatic discovery from multiple sources:

| Source | Module | Type |
|--------|--------|------|
| Connectors | `tools/connectors.py` | BaseTool wrappers for Google, SMTP, etc. |
| Commerce | `tools/sql.py`, `tools/cognee.py` | DB query + Cognee KG tools |
| Brain Memory | `tools/brain_memory_tools.py` | remember_fact, recall_facts, etc. |
| Security | `tools/security_tools.py` | Shield/Zero tools |
| Privacy | `tools/privacy_tools.py` | PII detection tools |
| Redis Memory | `tools/redis_memory.py` | Working memory tools |
| Subagent | `tools/subagent_tools.py` | Sub-agent delegation |

**Pattern**: each tool module exposes `discover_*_tools() -> list[BaseTool]`, auto-called by `discover_all_tools()`.

### ✅ Implemented — Graph Registry

`cortex/graphs/` — modular graph packages:

```
cortex/graphs/
├── commerce/          # Commerce domain graphs
│   ├── gardener/      # Taxonomy enrichment (batch + agentic)
│   ├── matcher/       # Product matching (RLM)
│   ├── chat/          # Commerce chat
│   ├── lexicon/       # Terminology
│   ├── ontology/      # Ontology management
│   └── queue/         # Queue processing
├── news_engine/       # News pipeline graphs
│   ├── harvest/       # News harvesting
│   ├── showrunner/    # News generation
│   ├── archivist/     # News archival
│   └── agents/        # News agents
├── rag_retrieval/     # RAG graph
├── analytics/         # Analytics graph
├── self_healing/      # Self-healing graph
└── dispatcher_agent/  # Meta-agent dispatcher
```

### ✅ Implemented — RAG Plugin System (Brain)

`contextbrain/ingestion/rag/plugins/` — source-type plugins for ingestion:

| Plugin | Source Type | Purpose |
|--------|-----------|---------|
| `book/plugin.py` | PDF/EPUB | Book chunking + metadata |
| `qa/plugin.py` | Q&A pairs | Question-answer extraction |

**Pattern**: `get_all_plugins()` returns all registered plugin classes.

### ✅ Implemented — Brain Procedural Memory Indexing

Tools auto-index in Brain's procedural memory for semantic search:

```python
# tools/__init__.py
def register_tool(tool_instance: BaseTool):
    _tool_registry[tool_instance.name] = tool_instance
    _index_tool_in_brain(tool_instance)  # Async index for semantic search
```

## What's Missing (Delta)

### ❌ 1. Plugin Manifest (YAML Schema)

**Current**: plugins are just `.py` files — no metadata, no versioning, no capability declarations.

**Needed**: a `plugin.yaml` manifest per plugin:

```yaml
name: my-plugin
version: 1.0.0
description: Custom enrichment tools
requires:
  contextrouter: ">=0.9.0"
capabilities:
  - tools        # Can register tools
  - graphs       # Can register graphs
entry_point: plugin.py
```

**Why**: enables validation at load time, dependency checking, capability restrictions.

**Implementation**:
1. Define Pydantic model for `PluginManifest` in `core/plugin_manifest.py`
2. Update `scan()` to look for `plugin.yaml` alongside `.py` files
3. Validate manifest before importing module

### ❌ 2. Plugin Isolation & Security

**Current**: plugins run in the same process with full access.

**Needed**:
- Capability-based restrictions (plugin declares what it needs)
- No ambient access to secrets, DB, or network
- Resource limits (timeout on tool execution)

**Implementation**:
1. Add `PluginContext` that mediates access to services
2. Plugin receives `PluginContext` instead of raw imports
3. `PluginContext` enforces declared capabilities

```python
class PluginContext:
    """Mediated access to ContextRouter services."""

    def __init__(self, manifest: PluginManifest):
        self._capabilities = set(manifest.capabilities)

    def register_tool(self, tool: BaseTool) -> None:
        if "tools" not in self._capabilities:
            raise PermissionError("Plugin lacks 'tools' capability")
        register_tool(tool)

    def register_graph(self, name: str, graph: StateGraph) -> None:
        if "graphs" not in self._capabilities:
            raise PermissionError("Plugin lacks 'graphs' capability")
        # Register in graph registry
```

### ❌ 3. Plugin Lifecycle

**Current**: load-once at startup. No unload, no reload.

**Needed** (future):
- Plugin enable/disable at runtime
- Hot reload for development
- Graceful shutdown (cleanup resources)

**Implementation**: Add `on_load()`, `on_unload()` hooks to plugin interface.

### ❌ 4. Plugin Distribution

**Current**: local directories only.

**Needed** (future):
- PyPI-based distribution (plugins as pip packages)
- Plugin marketplace / registry service
- Signature verification for production

## Implementation Plan

### Phase 1: Plugin Manifest (Priority: Medium)
- [ ] Create `PluginManifest` Pydantic model
- [ ] Update `scan()` to parse `plugin.yaml`
- [ ] Validate version compatibility
- [ ] Add tests

### Phase 2: Plugin Context (Priority: Medium)
- [ ] Create `PluginContext` with capability mediation
- [ ] Update `scan()` to pass context to plugins
- [ ] Add `on_load(ctx: PluginContext)` convention
- [ ] Add tests

### Phase 3: Lifecycle (Priority: Low — Future)
- [ ] `on_unload()` hook
- [ ] Hot reload for dev mode
- [ ] Admin API for plugin management

### Phase 4: Distribution (Priority: Low — Future)
- [ ] PyPI distribution guide
- [ ] Signature verification
- [ ] Plugin registry service

## Success Criteria

- [ ] Plugins declare capabilities in YAML manifest
- [ ] `scan()` validates manifest before import
- [ ] Plugins cannot access services outside declared capabilities
- [ ] Existing tool/graph discovery continues to work (backward compatible)
- [ ] All existing tests pass

## Notes

- The **de-facto plugin system already works well** for internal use (tool modules, graph packages, RAG plugins)
- The formal plugin architecture is primarily for **external/third-party** extensibility
- **Start small**: manifest + validation first, sandboxing later
- Keep it **optional** — ContextRouter works perfectly without formal plugins
