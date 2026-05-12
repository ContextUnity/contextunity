# Router Tools Architecture Consolidation

**Initiative**: `services/router/`
**Priority**: High
**Status**: 📋 Planning
**Date**: 2026-05-11
**Depends on**: `high_manifest_tools_contract.md` (✅), `high_tool_binding_auth_contract_cleanup.md` (✅)

## 1. Context & Goal

The Router currently has **three separate tool subsystems** that overlap, creating ambiguity about where new tools belong and introducing unnecessary indirection for SQL execution:

| Subsystem | Location | Purpose | Registry |
|-----------|----------|---------|----------|
| **Module Tools** | `modules/tools/` | LangChain `BaseTool` instances for the Dispatcher Agent | `_tool_registry` (global dict) |
| **Platform Tools** | `cortex/compiler/platform_tools/` | Graph node executors for compiled graphs | `PlatformToolRegistry` (singleton) |
| **Tool Factory** | `service/tool_factory.py` | Creates `BaseTool` from manifest `tools:` declarations | Writes to `_tool_registry` |

### The Problem

1. **SQL has two execution paths that converge on BiDi**:
   - Factory path: `RegisterManifest` → `tool_factory._create_sql_tools()` → wraps `stream_executor_manager.execute()` as `BaseTool` → registered in `_tool_registry` → `sql_executor.make_execute_node()` looks it up via `get_tool()` → calls `tool.ainvoke()` → calls `stream_executor_manager.execute()`
   - Federated path: `federated.py` executor → calls `stream_executor_manager.execute()` directly
   - **Result**: 3 layers of indirection (factory → registry → platform tool) to reach the same BiDi call the federated executor does in one hop.

2. **`tool_factory.py` type switch is redundant**:
   - `sql` type: creates BiDi-wrapped `BaseTool` with SQL config. But the compiled graph already has `federated` nodes that call BiDi directly.
   - `bidi` type: creates BiDi-wrapped `StructuredTool`. Same as federated executor.
   - Both exist only because `RegisterManifest` materializes them for the `_tool_registry`, which is consumed by the Dispatcher Agent (legacy) and `sql_executor` platform tool (indirect).

3. **"Where do I add a tool?" is ambiguous**:
   - New project tool → declare in manifest as `federated:<name>` node? Or register via `tool_factory`?
   - New platform capability → add to `PlatformToolRegistry`? Or `modules/tools/`?
   - SQL analytics → use `sql_executor` platform tool? Or `federated` node directly?

### Rationale & Impact

- **Eliminates a dead-end indirection layer**: `tool_factory` creates tools only consumed by two places — the `sql_executor` platform tool and the Dispatcher Agent's tool discovery. Neither needs the factory abstraction.
- **Single execution path per tool kind**: federated tools use `federated.py` executor → BiDi. Platform tools use `platform.py` executor → `PlatformToolRegistry`. No hybrid paths.
- **Clear ownership**: removes the question of "where does this go?" for contributors and agents.

## 2. Boundaries & Invariants

### Must Preserve
- `federated:<name>` / `platform:<name>` namespace contract (from `high_tool_binding_auth_contract_cleanup`)
- `PlatformToolRegistry` typed dispatch with scope checks
- `secure_node` capability attenuation for both tool kinds
- `stream_executor_manager` BiDi protocol (the actual transport)
- Dispatcher Agent tool discovery (`discover_all_tools`) for legacy/agent-style execution
- Telemetry envelope parity between federated and platform tool results
- SQL-specific config (schema_description, forbidden_keywords, max_rows, statement_timeout) — just move where it's resolved

### Will Change
- `service/tool_factory.py` — eliminate or reduce to thin adapter
- `modules/tools/sql.py` + `sql_executor.py` — collapse SQL execution into federated executor config
- `modules/tools/__init__.py` — simplify `discover_all_tools` (remove factory-registered tools that are now federated nodes)
- `RegisterManifest` tool loop — stop creating `BaseTool` wrappers for federated tools

### Files Affected

```
services/router/src/contextunity/router/
├── service/
│   ├── tool_factory.py                    # DELETE or gut
│   └── mixins/registration.py             # Simplify tool loop
├── modules/tools/
│   ├── __init__.py                        # Simplify discover_all_tools
│   └── sql.py                            # Keep as utility, decouple from BaseTool
├── cortex/compiler/
│   ├── node_executors/
│   │   └── federated.py                   # Add SQL-aware config resolution
│   └── platform_tools/helpers/
│       └── sql_executor.py                # DELETE — federated executor handles it
```

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Audit & Map Current Tool Flows

- [ ] **1.1** Trace every call-site of `create_tool_from_config` — confirm it's only `registration.py:210`
- [ ] **1.2** Trace every call-site of `modules/tools/sql.create_sql_tools` — confirm it's only `tool_factory.py:130`
- [ ] **1.3** Trace every call-site of `sql_executor.make_execute_node` — identify which graph builder wires it
- [ ] **1.4** Trace every call-site of `get_tool()` from `modules/tools/__init__` — confirm consumers
- [ ] **1.5** Map which manifest `tools:` declarations currently exist across projects (traverse, nszu, etc.)

**Why**: Ensure no hidden consumers break. The factory may be used by tests or CLI paths we haven't traced.

### Phase 2: Extend Federated Executor for SQL Config

- [ ] **2.1** Add SQL-specific config resolution to `federated.py` executor:
  ```python
  # In make_federated_node(), read from node_config:
  sql_config = {
      "schema_description": node_config.get("schema_description", ""),
      "max_rows": node_config.get("max_rows", 500),
      "statement_timeout_ms": node_config.get("statement_timeout_ms", 5000),
      "forbidden_keywords": node_config.get("forbidden_keywords", []),
  }
  ```
  These are passed through to `stream_executor_manager.execute()` as part of `args`.

- [ ] **2.2** Move SQL syntax pre-validation (`validate_sql_syntax`) into the federated executor's SQL-aware path (or keep in a shared utility)

- [ ] **2.3** Add result sanitization (Decimal→float) to federated executor's SQL path — currently lives only in `sql_executor.py`

**Why**: The federated executor already calls BiDi directly. Adding SQL config resolution here eliminates the factory→registry→platform-tool indirection.

### Phase 3: Migrate Manifest Tool Declarations to Graph Nodes

- [ ] **3.1** In `RegisterManifest`, stop calling `create_tool_from_config` for tools that are already declared as `federated:<name>` node bindings in the graph. The graph compiler already routes them to `federated.py`.

- [ ] **3.2** For backward compatibility, keep `tool_factory` as a thin shim that only registers tools in `_tool_registry` for the Dispatcher Agent's `discover_all_tools`. Mark it deprecated.

- [ ] **3.3** Update project manifests: ensure all SQL/BiDi tools are declared as `federated:<name>` graph nodes with config, not as top-level `tools:` entries that need factory materialization.

**Why**: The compiled graph path is the canonical execution path. Factory-registered tools are only needed by the legacy Dispatcher Agent path.

### Phase 4: Delete `sql_executor.py` Platform Tool

- [ ] **4.1** Remove `sql_executor.make_execute_node` — its job is now done by the federated executor with SQL config
- [ ] **4.2** Remove `sql_executor` registration from `PlatformToolRegistry` (if registered)
- [ ] **4.3** Keep `modules/tools/sql.py` as a utility module (`validate_sql_syntax`, `SqlResultDict`, `SQLToolConfig`) — but decouple from `BaseTool` creation

**Why**: `sql_executor` is a platform tool that wraps a registry tool that wraps a BiDi call. The federated executor does the BiDi call directly.

### Phase 5: Simplify `discover_all_tools`

- [ ] **5.1** Remove the SQL tool discovery no-op block (L310-318 in `__init__.py` — imports but does nothing)
- [ ] **5.2** Document that `discover_all_tools` is for the Dispatcher Agent only, not for compiled graphs
- [ ] **5.3** Consider: should federated tools appear in `discover_all_tools` at all? The Dispatcher Agent uses LangChain tool-calling, which is a different execution model from compiled graph federated nodes.

**Why**: Cleanup. The current discovery function has dead code and confusing overlap with the graph compiler's tool resolution.

### Phase 6: Verification

- [ ] **6.1** Run existing Router test suite — confirm no regressions
- [ ] **6.2** Test SQL analytics flow end-to-end: manifest → graph compilation → federated SQL execution → result
- [ ] **6.3** Test Dispatcher Agent flow: ensure `discover_all_tools` still returns platform tools (brain, shield, memory, etc.)
- [ ] **6.4** Run `ty check` — zero new diagnostics
- [ ] **6.5** Run `ruff check` — zero new violations

### Phase 7: Documentation & Hygiene

- [ ] **7.1** Update Router AGENTS.md / skills with the consolidated tool architecture
- [ ] **7.2** Add architecture diagram to Router docs showing the two canonical paths:
  - **Compiled Graph**: manifest node → `federated.py`/`platform.py` executor → BiDi/PlatformRegistry
  - **Dispatcher Agent**: `discover_all_tools` → LangChain tool-calling → SecureTool
- [ ] **7.3** Run MemPalace sync for changed files

## 4. Target Architecture

After this consolidation, the tools architecture is:

```
┌─────────────────────────────────────────────────────────────────┐
│                     Project Manifest                            │
│  graph:                                                         │
│    cu-rag:                                                      │
│      nodes:                                                     │
│        - name: search                                           │
│          type: tool                                              │
│          tool_binding: platform:brain_search                    │
│        - name: sql_exec                                         │
│          type: tool                                              │
│          tool_binding: federated:medical_sql                    │
│          config:                                                │
│            schema_description: "..."                             │
│            max_rows: 500                                        │
└──────────────┬──────────────────────────────────────────────────┘
               │
        ┌──────┴──────┐
        │  Compiler   │
        └──────┬──────┘
               │
    ┌──────────┼──────────┐
    ▼                     ▼
┌─────────────┐   ┌──────────────┐
│  platform   │   │  federated   │
│  executor   │   │  executor    │
│             │   │              │
│ PlatformTool│   │ stream_exec  │
│  Registry   │   │  _manager    │
│ (brain,     │   │ (BiDi gRPC)  │
│  shield,    │   │              │
│  zero, etc) │   │ SQL config   │
│             │   │ resolved     │
│             │   │ from node    │
│             │   │ config       │
└─────────────┘   └──────────────┘
       ▲
       │
┌──────┴──────────────────────────┐
│  Dispatcher Agent (Legacy)      │
│  discover_all_tools()           │
│  → brain_memory, privacy,       │
│    security, redis, gcs tools   │
│  → SecureTool wrappers          │
│  → LangChain tool-calling       │
└─────────────────────────────────┘
```

**Key invariants**:
- `platform:<name>` → `PlatformToolRegistry` → Router-owned execution
- `federated:<name>` → `stream_executor_manager` → Project-owned execution via BiDi
- SQL is a flavor of federated — config comes from the node, execution stays in the project
- `tool_factory.py` is deleted — no intermediate BaseTool wrappers for federated tools
- `modules/tools/` is exclusively for the Dispatcher Agent's tool-calling path

## 5. User Review Required

> [!IMPORTANT]
> **High-risk changes:**
> 1. **`tool_factory.py` deletion** — this is used in `RegisterManifest`. All projects that declare `tools:` in their manifest bundle will need their tool declarations verified.
> 2. **`sql_executor.py` deletion** — any graph template that wires `sql_executor.make_execute_node` as a platform tool will need migration.
> 3. **Backward compatibility**: Phase 3.2 keeps a deprecated shim. Should we keep it or hard-cut?
>
> Please review and approve before execution.
