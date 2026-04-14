# Dynamic Sub-Graph Injection & Manifest Extension

> **Status**: ~~PLANNED~~ → **SUPERSEDED**
> **Updated**: 2026-04-02
> **Superseded by**: [Unified Graph Architecture §2.2](../high_unified_graph_architecture.md)
> **Scope**: Router, Core SDK
>
> Content merged into the master coordination plan. This file retained for historical reference.

---

## 1. The Goal: Dispatcher as an Extensible Gateway

Initially, the concept was that an Agent could independently pick and invoke different top-level graphs (e.g., calling `graph:medical` or `graph:rag`). However, architecturally, it makes more sense for the Agent to always talk to **one** entrypoint — the `Dispatcher` graph. 

The new goal is to **dynamically inject specific sub-graphs and tools into the Dispatcher** based on the project's requirements. This allows the Dispatcher to act as a universal routing layer that adapts its capabilities (which sub-graphs it can route the user to) based on the specific tenant's manifest configuration.

## 2. Manifest Schema Evolution

Currently, `contextunity.project.yaml` uses the `nodes:` block to define models and basic tools. We will extend the schema so projects can explicitly request entire sub-graphs.

### 2.1 Project Manifest Updates
The `project.yaml` natively supports requesting sub-graphs:
```yaml
graphs:
  - name: "medical_analytics"
    execution: "router" # Loaded inside the Router
  - name: "product_writer"
    execution: "router"
nodes:
  - name: "harvester_tool"
    execution: "federated" # Loaded inside the local project
```

## 3. Router-Side Integration & The Plugins Link

When the Router receives this `RegisterManifest` payload via gRPC:

1. **Plugin Resolution**: The Router checks its available capabilities. The sub-graphs (like `medical_analytics`) are physically provided by the Router's plugin system (see [`high_yaml_plugins_migration.md`](file:///home/oleksii/Projects/contextunity/plans/router/high_yaml_plugins_migration.md)).
2. **Dispatcher Injection**: The `compile_dispatcher_graph()` function becomes dynamic. Instead of a hardcoded set of edges, the Router builds the Dispatcher graph conditionally for that tenant. It injects the `medical_analytics` sub-graph as a callable node/edge within the Dispatcher itself.
3. **Execution Rights**: The `security_guard_node` inside the Dispatcher natively verifies that the incoming `ContextToken` has the `graph:medical_analytics` permission before routing traffic to the injected sub-graph.

## 4. Implementation Steps

- [ ] **Core SDK**: Extend the Manifest Python schema (`contextunity.project.yaml`) to parse and serialize `graphs:` blocks.
- [ ] **AdminService / Registry**: Update the Router's `RegisterManifest` gRPC handler to map requested graphs to locally installed Router Plugins.
- [ ] **Dispatcher Builder**: Modify `compile_dispatcher_graph()` in `builder.py` to accept a list of requested sub-graph implementations and dynamically add them as Sub-Graph nodes.
- [ ] **Security Enforcement**: Ensure token-based permissions intersect with manifest-declared graphs. An agent cannot route to a sub-graph that isn't declared in its project manifest, even if its token allows it.
