# Declarative YAML Plugin Architecture

> **Status**: ~~ACTIVE~~ → **SUPERSEDED**
> **Created**: 2026-04-01
> **Superseded by**: [Unified Graph Architecture §1.1](../high_unified_graph_architecture.md) (Plugin vs Manifest decision matrix) + [Graph Compiler](../high_graph_compiler.md) (template system replaces graph-as-plugin)
> **Scope**: ContextRouter Extensibility
>
> The graph migration path (Phase 3: gardener/rag/sql_analytics → plugins/) is obsolete — these are now manifest YAML templates compiled by `build_custom_graph()`. The Plugin concept survives in the master plan §1.1 for **provider** and **tool** extensions only.

---

## 1. Executive Summary

ContextRouter incorporates a declarative plugin architecture engineered to separate custom capabilities (extra graphs, specialized tools, connectors) from the core routing logic. This aligns the Router extension pattern with the Manifest-First pattern utilized on the project side.

This architecture explicitly replaces hardcoded Python tool discovery with a strict, metadata-driven `plugin.yaml` manifest. Core graphs (like the `dispatcher`) remain securely embedded within the Router core, while domain-specific capabilities are injected declaratively, creating a robust boundary between the kernel and the extensions.

---

## 2. Rationale & Use Cases

- **Strict Decoupling**: Projects use `contextunity.project.yaml` to declare what capabilities they consume. The Router uses `plugin.yaml` to declare what capabilities it can provide.
- **Zero-Modification Extension**: Adding a generic graph template (e.g., `seo_optimizer`) only requires dropping a folder with a YAML definition and its Python implementation into the `plugins/` directory, without touching the core `registration.py`.
- **Capability-Based Security**: Plugins run with restricted privileges, obtaining access to core ContextRouter services only through explicitly requested capabilities defined in their manifest.

---

## 3. Architecture Design

### 3.1 Plugin Manifest (`plugin.yaml`)

Every plugin must define its metadata and required capabilities before the Router will load it. The schema is structurally enforced at application startup.

```yaml
name: "contextmed_sql_analytics"
version: "1.0.0"
description: "Specialized medical SQL analytics graph"
requires:
  contextrouter: ">=0.9.0"
capabilities:
  - graphs
entry_point: "plugin.py"
```

### 3.2 Plugin Isolation & Context Mediation

Plugins do not receive ambient access to global ContextUnity variables, databases, or secrets. Instead, they interact via a mediated `PluginContext`. 

If a plugin manifest requests the `- graphs` capability, the `PluginContext` injected at startup exposes the `register_graph()` method. If a plugin attempts to register a tool without the `- tools` capability, the action is denied by the Context boundary.

### 3.3 Lifecycle Hooks

Plugins are strictly managed. The entry point must expose conventional `on_load(ctx)` and configurable `on_unload()` hooks to ensure graceful integration and teardown. This lays the groundwork for future hot-reloading capabilities without requiring full Router restarts.

---

## 4. Implementation Steps

### Phase 1: Core Schema & Scanner Evolution
1. Define a robust Pydantic schema for `PluginManifest` validating the `plugin.yaml` structure.
2. Refactor the existing primitive `scan()` function (which previously just searched for `.py` files) to mandate the presence of a valid `plugin.yaml`.
3. Implement dependency and version compatibility checks before loading the target `entry_point`.

### Phase 2: Capability Mediation
1. Introduce the `PluginContext` class.
2. Ensure the context enforces the capabilities block of the manifest.
3. Update all existing load mechanisms to pass the `PluginContext` to the plugin rather than allowing direct imports of internal registries.

### Phase 3: Migration of Existing Graphs
Migrate domain-specific graphs out of the monolithic `registration.py` and package them into standalone plugins:
- `sql_analytics` -> `plugins/sql_analytics/plugin.yaml`
- `gardener` -> `plugins/gardener/plugin.yaml`
- `rag_retrieval` -> `plugins/rag_retrieval/plugin.yaml`

*(Note: Meta-graphs like the core `dispatcher` remain inside the core source code.)*

### Phase 4: Dynamic Resolution
Update the `RegisterManifest` gRPC handler logic. When a project manifest asks the Router to load specific graphs or tools, the Router resolves this request by querying both its internal core registry and the newly loaded `RouterPlugin` registry dynamically.

---

## 5. Future Considerations

- **Distribution**: Evolving the architecture to support PyPI-based external plugin installation and signature verification for production environments.
- **Sandboxing**: Applying strict execution time limits to plugin-registered tools to prevent external code from halting the async event loop.
