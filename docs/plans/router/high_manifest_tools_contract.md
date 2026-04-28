# ContextRouter — Manifest Tool Contract (Local Graphs)

**Initiative**: `packages/core/`, `services/router/`, `cu-projects/*`
**Priority**: High
**Status**: ✅ Complete
**Date**: 2026-04-20
**Source**: Manifest DX simplification and tool execution observability alignment

## 1. Context & Goal

Unify project-authored graph contracts around:

- inline graph source (`nodes`/`edges`, no `template` or `builtin`) for project-defined graph topology
- `tool_binding` namespace prefixes for symmetry:
  - `federated:<tool_name>`
  - `platform:<tool_name>`
- no graph-level `federated_tools` declarations
- runtime tool telemetry emitted uniformly for both tool kinds with:
  - status (`ok|error`)
  - duration (`duration_ms`)
  - metadata (`handler`, `source`, `toolkit`)

Primary outcome: make manifests smaller, remove duplicated tool declarations, and keep provenance/tool traces readable without synthetic suffixes in bindings.

## 2. Boundaries & Invariants

- Breaking change by design (no backward compatibility shim for removed graph-level `federated_tools`)
- Preserve security wrappers (`make_secure_node`) and existing auth checks
- Keep `node.config` separate from metadata; do not merge runtime config with resolver metadata
- Support both explicit and inferred node type routing where possible
- Ensure `platform` and `federated` tool flows emit the same runtime result envelope shape

## 3. Target Contract

### 3.1 Manifest Layer

- `router.graph.<id>` omits `template` and `builtin` for project-authored inline graphs
- `RouterGraph.federated_tools` removed
- `RouterNode.tool_binding` uses explicit namespace:
  - `federated:medical_sql`
  - `platform:brain_search`
- Optional node metadata contract:
  - `meta.handler: str`
  - `meta.source: str`
  - `meta.toolkit: str` (toolkit class or logical toolkit identifier)

### 3.2 Runtime Tool Result Event

Unified payload (both federated and platform executors):

- `status: "ok" | "error"`
- `duration_ms: int`
- `tool_kind: "federated" | "platform"`
- `tool_binding: str` (canonical namespaced binding)
- `handler: str`
- `source: str`
- `toolkit: str | null`
- `error: { code, message, retryable } | null`

## 4. Execution Plan

### Phase 1 — Schema and Bundle Contract

- [x] Add `RouterNode.meta` model (`handler`, `source`, `toolkit`) in core manifest schema
- [x] Remove `RouterGraph.federated_tools` and related normalizers
- [x] Remove the project-authored template keyword; inline graphs are inferred from `nodes`/`edges`
- [x] Update ArtifactGenerator bundle shape to drop per-graph `federated_tools`

### Phase 2 — SDK Bootstrap / Toolkit Resolution

- [x] Build federated stream tool list from graph node bindings (`federated:*`)
- [x] Stop materializing `graph.federated_tools` during toolkit resolution
- [x] Populate `node.meta` automatically for toolkit-provided tools where resolvable

### Phase 3 — Router Registration / Persistence

- [x] Remove payload/service dependency on `FederatedToolBinding`
- [x] Derive registered project federated tools from local graph node bindings
- [x] Accept inline `nodes`/`edges` and route to local graph compiler path
- [x] Persist/restore tool names from graph nodes, not graph-level federated map

### Phase 4 — Compiler and Executors

- [x] Parse namespaced tool bindings and route to correct executor
- [x] Remove synthetic `trace_tool_binding` mutation
- [x] Add auto edge completion for local graphs:
  - inject `__start__ -> first node` when omitted
  - inject terminal-node `-> __end__` when omitted
- [x] Emit unified `tool_result` event payload in both federated and platform executors

### Phase 5 — Project Migration + Tests

- [x] Migrate consumer manifests (sample projects / extensions):
  - inline `nodes`/`edges` where project-authored
  - namespaced `tool_binding` (`federated:` / `platform:`)
  - remove graph-level `federated_tools`
- [x] Update unit tests in core/router for new schema and runtime events
- [x] Validate trace stream payload contains tool metadata and duration

## 5. Verification Matrix

- Manifest validation:
  - `ContextUnityProject.model_validate` accepts inline `nodes`/`edges` without `template`
  - rejects removed graph-level `federated_tools`
- Registration:
  - project tool list derives from `federated:*` bindings
- Runtime:
  - federated and platform nodes emit same `tool_result` envelope shape
  - error path populates `error` object with stable `code`
- Graph build:
  - local graphs without explicit `__start__/__end__` compile and execute

## 6. Open Decisions (Resolved)

- Inline source: **`nodes`/`edges` with no `template` or `builtin`**
- Keep `source`: **yes**
- Keep duration: **yes** (`duration_ms`)
- Toolkit metadata field name: **`toolkit`**
- Keep `node.config` separate from metadata: **yes**
