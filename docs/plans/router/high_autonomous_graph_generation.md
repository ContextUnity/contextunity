# Autonomous Graph Generation & Self-Evolving Agents

> **Status**: PLANNED (research phase)
> **Updated**: 2026-04-13
> **Scope**: Router — cortex/graphs, plugin system, manifest compiler
> **Priority**: Deferred — blocked by [Unified Graph Compiler](./high_graph_compiler.md) Phases 1–3

**Master Plan:** [Unified Graph Architecture](./high_unified_graph_architecture.md) — Phase 7 (post-unification)

**Related Plans:**
- [Router: Graph Compiler](./high_graph_compiler.md) — **MUST** complete first; autonomous generation produces YAML that the compiler ingests
- [Router: Plugin System](./high_router_plugin_system.md) — Plugins provide the building blocks that agents compose
- [Router: Security Overlay](./high_security_mitigation.md) — Critical: LLM-generated graphs require strict sandboxing

**Inspiration:**
- [open-multi-agent](https://github.com/JackChen-me/open-multi-agent) — Goal-driven task DAG decomposition, coordinator pattern, automatic parallelism
- [MiroThinker](https://github.com/MiroMindAI/MiroThinker) — Deep research agent with 600+ tool-call trajectories, interactive scaling, context retention strategy
- [MiroShark](https://github.com/aaronjmars/MiroShark) — Swarm intelligence, entity-driven persona generation, belief-state tracking, cross-platform context bridging

---

## 1. Vision

The Unified Graph Compiler (Phases 1–6) establishes **static** manifest-driven graphs: humans write YAML, the compiler builds `StateGraph`. This plan establishes the next evolution: **agents write the YAML themselves**, compose plugins dynamically, and synthesize missing capabilities at runtime.

### End State

```
User Goal (natural language)
    ↓
Meta-Agent (Planner)
    ├── Decomposes goal into task DAG (open-multi-agent pattern)
    ├── Generates manifest YAML for each sub-graph
    ├── Discovers available tools/plugins from PlatformToolRegistry + PluginRegistry
    ├── If capability missing → synthesizes ephemeral plugin
    ↓
Graph Compiler (existing `build_custom_graph()`)
    ├── Validates generated YAML against schema (Pydantic)
    ├── Compiles to LangGraph StateGraph
    ├── Wraps with security nodes (ContextToken enforcement)
    ↓
Execution → Reflection → Re-planning (if needed)
```

### Why This Architecture Works

The planned manifest-driven compiler is **the perfect foundation** for autonomous generation because:

1. **YAML is LLM-friendly** — Structured, constrained, easier to validate than arbitrary Python
2. **Schema validation** — Generated YAML is validated against `ManifestGraphSchema` (Pydantic) before compilation → catches hallucinated node types
3. **Security by construction** — The compiler is physically incapable of producing an unsecured graph. `make_secure_node()` wraps EVERY node unconditionally — this is a structural property of compilation, not a flag. Agent-generated graphs pass through the same pipeline as human-authored ones. Token attenuation, provenance, tenant isolation, and prompt integrity are embedded in the compilation itself.
4. **Plugin registry as tool catalog** — The agent doesn't need to know implementation details; it picks capabilities by name from the registry
5. **Full platform service access** — Agent-generated graphs can use all platform services (Brain search/memory/KG, Shield policy/compliance/crypto, Zero PII/anonymization, Worker workflows/code execution) through the same `internal_tool` and `worker` node types. Each service call is automatically scoped via token attenuation to its minimum required permissions.

---

## 2. Architectural Principles

### 2.1 Dual-Mode Code Generation with Platform-Native Security

LLM agents generate two types of artifacts:

1. **Manifest YAML** — Graph topology (nodes, edges, conditions). Validated against `ManifestGraphSchema` before compilation.
2. **Python code** — Computational logic (data transforms, parsers, integrations). Executed **exclusively** in the Worker sandbox via `ExecuteCode` gRPC.

**Security is enforced by platform-native mechanisms, not by restricting what agents can generate.**

#### Token Attenuation Chain

When the Planner Agent triggers code execution, the ContextToken is attenuated at each boundary:

```
User Request (root token: all project permissions, TTL: 1h)
    ↓
Router → Planner Agent
    attenuate(permissions=["router:execute_node", "worker:execute"], TTL: 10min, agent_id: "planner")
    ↓
Planner → Worker.ExecuteCode()
    attenuate(permissions=["worker:execute"], TTL: 60s, agent_id: "sandbox_executor")
    ↓
Worker sandbox (isolated process)
    ├── Token has: worker:execute ONLY
    ├── Token cannot: brain:write, router:execute_node, admin:* — permissions stripped
    ├── Token expires: 60 seconds
    ├── Process has: /tmp filesystem, no network, CPU/memory limits
    └── Provenance: [*user_123, >planner, >sandbox_executor] — full audit trail
```

This uses `TokenBuilder.attenuate()` — the existing platform primitive. Each step in the chain can only **reduce** permissions, never expand them. The provenance trail records every delegation.

#### Why This Is Safe

| Threat | Platform mechanism | How it prevents |
|:-------|:-------------------|:----------------|
| Code accesses Brain/Router | Token attenuation | Sandbox token lacks `brain:*`, `router:*` permissions |
| Code runs too long | Token TTL + Worker `timeout` | Token expires in 60s; Worker kills process at `timeout` |
| Code accesses other tenants | `allowed_tenants` enforcement | Inherited from parent, immutable |
| Code escalates privileges | `validate_attenuation_permissions()` | Attenuation can only narrow, never expand |
| Malicious code injection | Worker process isolation | Separate process, `/tmp` filesystem, no network |
| Audit evasion | `provenance` chain | Every delegation recorded: `[*user, >planner, >sandbox]` |

#### Manifest YAML Example (with code execution node)

```yaml
# Agent-generated manifest — includes both YAML topology AND code node
nodes:
  - name: research_planner
    type: llm
    model: anthropic/claude-sonnet-4-20250514
    prompt_ref: decompose_research_goal
    response_format: { type: json, schema_ref: task_dag }

  - name: data_transformer
    type: platform                            # executes in Worker sandbox
    tool_binding: worker_execute_code
    config:
      code: |
        import json
        data = json.loads(input_data)
        return {"cleaned": [r for r in data if r.get("score") > 0.5]}
      timeout: 30

  - name: web_researcher
    type: platform
    tool_binding: web_search
    config:
      max_results: 20

  - name: synthesizer
    type: llm
    model: anthropic/claude-sonnet-4-20250514
    prompt_ref: synthesize_findings

edges:
  - from: __start__
    to: research_planner
  - from: research_planner
    to: data_transformer
  - from: data_transformer
    to: web_researcher
    condition_key: needs_search
    condition_map:
      "true": web_researcher
      "false": synthesizer
  - from: web_researcher
    to: synthesizer
  - from: synthesizer
    to: __end__
```

The `platform` node with `worker_execute_code` binding compiles to a `WorkerService.ExecuteCode()` gRPC call with an attenuated token. The compiler handles attenuation automatically — the agent doesn't need to manage tokens.

### 2.2 Three-Tier Autonomy Levels

| Level | Name | What agent generates | Security | Use case |
|:------|:------|:----|:---------|:---------|
| **L1** | Template Selection | `template: X` + `overrides: {...}` | Low risk — pre-validated templates | Production default |
| **L2** | Graph Composition | Full `nodes:` + `edges:` YAML (including `worker_code` nodes) | Medium risk — schema-validated, code runs in Worker sandbox | Advanced users, research |
| **L3** | Plugin Synthesis | YAML + ephemeral plugin (full module with entry point) | Controlled risk — Worker sandbox + attenuated token + TTL | Research, development |

L2 and L3 require explicit opt-in via project manifest:
```yaml
autonomny:
  level: 3                    # Max autonomy level allowed
  code_execution: true        # Allow worker_code nodes
  max_code_timeout: 60        # Max timeout for any code execution
  require_approval: false     # Human-in-the-loop for L3 (optional)
```

### 2.3 Planner → Compiler → Executor Pipeline (open-multi-agent pattern)

Adapted from open-multi-agent's coordinator pattern:

```
Goal: "Analyze this financial report for regulatory red flags"
    ↓
Planner Agent (meta-graph)
    ├── Step 1: Parse PDF → extract text + tables           [internal_tool: document_parser]
    ├── Step 2: Classify sections by regulatory relevance    [llm: classifier]
    ├── Step 3: Deep analysis of flagged sections (parallel) [fan-out: Send()]
    ├── Step 4: Cross-reference with regulatory database     [internal_tool: brain_search]
    ├── Step 5: Synthesize findings into report              [llm: synthesizer]
    ↓
    Generates nodes[] + edges[] YAML ← validated → compiled → executed
```

The Planner is itself a manifest-driven graph (meta-graph) that uses an LLM with structured output (`response_format: json`) to emit valid manifest fragments.

### 2.4 Swarm Intelligence (MiroShark pattern)

For simulation and multi-perspective analysis tasks, the router can spawn **agent populations**:

**What we adopt from MiroShark:**
- **Entity-driven persona generation** — Each agent gets context from the knowledge graph (Brain KG) not random attributes
- **Belief-state tracking** — Agents maintain `stance`, `confidence`, `trust` that evolve across rounds
- **Cross-context bridging** — Agents in different sub-graphs see each other's outputs via shared memory (Brain episodic memory)
- **Round-based execution** — Multi-round simulation with sliding-window context retention

**What we don't adopt:**
- No Neo4j dependency — we use Brain KG (gRPC)
- No social media platform simulation — this is domain-specific, projects define their own personas
- No CAMEL-AI — our graph compiler replaces this

### 2.5 Interactive Scaling (MiroThinker pattern)

**What we adopt from MiroThinker:**
- **Context retention strategy** — `keep_tool_result: K` parameter to keep only K most recent tool outputs, preserving full reasoning trace
- **High tool-call trajectories** — Graphs that can run 200+ node executions in a single invocation (long-horizon tasks)
- **Multi-tool MCP integration** — Internal tools backed by MCP servers (already compatible with our plugin architecture)

**Manifest support needed:**
```yaml
# New graph-level settings for autonomous execution
execution:
  max_turns: 300                    # Maximum node executions per invocation
  context_retention: 5              # Keep last 5 tool outputs in context
  timeout_seconds: 600              # Hard timeout
  reflection_interval: 10           # Reflect every 10 turns (am I making progress?)
```

---

## 3. Prerequisites (What Must Exist First)

### From [Graph Compiler](./high_graph_compiler.md)

| Phase | Capability | Why needed |
|:------|:-----------|:-----------|
| P1 | `make_llm_node()` production-ready | Generated graphs must execute real LLM calls |
| P2 | `PlatformToolRegistry` | Agent needs a catalog of available capabilities to compose from |
| P2 | Per-tenant tool scoping | Agent-generated graphs must only use tools the tenant has access to |
| P3 | Config resolution + state routing | Generated graphs need workable state management |
| P4 | Template system | L1 autonomy (template selection) requires the template loader |

### From [Plugin System](./high_router_plugin_system.md)

| Phase | Capability | Why needed |
|:------|:-----------|:-----------|
| P1 | `PluginManifest` scanner | Agent must discover available plugins to select building blocks |
| P2 | `PluginContext` capability gating | Prevents agent from composing unauthorized plugin tools |

### From [Security Overlay](./high_security_mitigation.md)

- Graph validation before compilation (injection attacks via crafted node names)
- Resource limits on agent-generated graphs (max nodes, max edges, max execution time)
- Audit logging of all autonomously generated graphs

---

## 4. Implementation Phases

### Phase 7.1: Meta-Graph — Planner Agent

The Planner itself is a manifest-driven graph (dogfooding the compiler):

```yaml
# Built-in template: meta_planner.yaml
nodes:
  - name: goal_analyzer
    type: llm
    model: ${router.default_model}
    prompt_ref: analyze_goal
    response_format: { type: json, schema_ref: goal_analysis }
    
  - name: capability_discovery
    type: platform
    tool_binding: list_available_capabilities
    config:
      include_templates: true
      include_internal_tools: true
      include_plugins: true
      
  - name: graph_generator
    type: llm
    model: ${router.default_model}
    prompt_ref: generate_graph_yaml
    response_format: { type: json, schema_ref: manifest_graph }
    
  - name: graph_validator
    type: platform
    tool_binding: validate_manifest_graph
    
  - name: graph_executor
    type: platform
    tool_binding: compile_and_execute_graph
```

**New internal tools required:**

| Tool | Purpose |
|:-----|:--------|
| `list_available_capabilities` | Returns available templates, internal tools, plugins, federated tools for this tenant |
| `validate_manifest_graph` | Validates generated YAML against `ManifestGraphSchema` + security constraints |
| `compile_and_execute_graph` | Calls `build_custom_graph()` and executes the result within the current session context |

### Phase 7.2: Task DAG Decomposition (open-multi-agent pattern)

Extend the Planner to produce not just a single graph, but a **DAG of sub-graphs** with dependencies:

```yaml
# Planner output: task DAG
task_dag:
  - task_id: "parse_document"
    graph_template: document_parser
    depends_on: []
    
  - task_id: "classify_sections"
    graph_template: custom
    graph_spec: { nodes: [...], edges: [...] }
    depends_on: ["parse_document"]
    
  - task_id: "analyze_regulatory_a"
    graph_template: rag_retrieval
    overrides: { retriever: { config: { collection: "regulatory" } } }
    depends_on: ["classify_sections"]
    
  - task_id: "analyze_regulatory_b"
    graph_template: rag_retrieval
    overrides: { retriever: { config: { collection: "case_law" } } }
    depends_on: ["classify_sections"]
    # ^ runs in PARALLEL with analyze_regulatory_a
    
  - task_id: "synthesize"
    graph_template: custom
    graph_spec: { nodes: [...], edges: [...] }
    depends_on: ["analyze_regulatory_a", "analyze_regulatory_b"]
```

**Execution engine:**
- `TaskDAGExecutor` reads the DAG, resolves dependencies
- Independent tasks run in parallel via `asyncio.gather()` (like open-multi-agent's `AgentPool.runParallel()`)
- Results flow between tasks via shared **Blackboard** (`WriteBlackboard`/`ReadBlackboard` — see [Flat Memory §3.1](../brain/high_flat_memory_architecture.md#31-pass-by-reference-protocol)). Sub-graph outputs written with `scope_path` + TTL, downstream tasks read by UUID reference. No Redis layer needed — Brain PostgreSQL serves as shared state with RLS isolation.
- Failed tasks cascade to dependents (mark as `skipped`, not `failed`)

### Phase 7.3: Reflection & Re-planning

After execution (or mid-execution at `reflection_interval`), the Planner Agent can:

1. **Evaluate progress** — Did the sub-graphs produce expected outputs?
2. **Re-plan** — Generate new/modified sub-graphs for the remaining tasks
3. **Escalate** — If stuck after N reflection cycles, surface to user with partial results

This is the "interactive scaling" concept from MiroThinker: the agent adapts its execution strategy based on intermediate results.

### Phase 7.4: Ephemeral Plugin Synthesis (L3 Autonomy)

When the agent needs a capability that doesn't exist in the registry:

1. Agent identifies the gap ("I need to parse DICOM medical images but no tool exists")
2. Agent generates a `plugin.yaml` + `plugin.py` for the missing capability
3. Router sends code to `WorkerService.ExecuteCode()` with an **attenuated token**:
   - `permissions: ["worker:execute"]` — stripped of all other capabilities
   - `ttl_s: 60` — short-lived, auto-expires
   - `agent_id: "ephemeral_plugin_{hash}"` — unique per synthesized plugin
   - `provenance: [*user, >planner, >plugin_synthesizer, >ephemeral_plugin]` — full audit chain
4. Worker executes code in isolated process (separate PID, `/tmp` filesystem, resource limits)
5. If successful → registered as ephemeral tool (session-scoped, not persisted)
6. Manifest YAML references the new tool by `tool_binding` name

**Security — entirely platform-native:**

| Layer | Mechanism | Enforced by |
|:------|:----------|:------------|
| Permission | `attenuate(permissions=["worker:execute"])` | `TokenBuilder` (core) |
| Time | `attenuate(ttl_s=60)` — 60-second max | `ContextToken.is_expired()` |
| Tenant | `allowed_tenants` inherited, immutable | `ContextToken.can_access_tenant()` |
| Audit | `provenance` chain — every delegation recorded | `TokenBuilder.attenuate()` |
| Process | Separate PID, no shared memory with Router | `WorkerService.ExecuteCode()` |
| Approval | Optional human-in-the-loop before execution | Project manifest `require_approval: true` |

No ad-hoc sandboxing is needed — the platform's existing security primitives (`ContextToken`, `Worker`, `Shield`) provide defense-in-depth.

### Phase 7.5: Swarm Execution Mode

For tasks requiring multi-perspective analysis:

```yaml
# Project manifest
router:
  graph:
    template: swarm_simulation
    config:
      persona_source: brain_kg          # Generate personas from knowledge graph
      rounds: 10
      agents_per_round: 20
      belief_tracking: true
      context_retention: 3              # Sliding window: keep last 3 rounds
      cross_agent_visibility: true      # Agents see other agents' outputs
```

This compiles to a graph with:
- `persona_generator` node (queries Brain KG for entities → generates diverse agent personas)
- `round_executor` node (fan-out via `Send()` to run all agents in parallel)
- `belief_updater` node (updates stance/confidence/trust based on round results)
- `round_synthesizer` node (compacts old rounds into summaries — context retention)
- Conditional loop: `rounds_remaining > 0 → round_executor` (back edge)

---

## 5. Compatibility Verification

### Current Architecture ✓

| Requirement | Current support | Gap |
|:-----------|:---------------|:----|
| YAML graph definition | ✅ `build_custom_graph()` accepts `nodes[]` + `edges[]` | None |
| Conditional edges | ✅ `condition_key` + `condition_map` | None |
| Security wrapping | ✅ `make_secure_node()` on every node | None |
| Plugin registry | ✅ `PluginManifest` + `PluginContext` | Need `list_capabilities()` API |
| Schema validation | ⚠️ Partial | Need `ManifestGraphSchema` Pydantic model |
| Fan-out parallelism | ⚠️ Planned (Phase 6 `Send()`) | Not yet implemented |
| Loop/back edges | ⚠️ Conditional edges exist but no explicit loop support | Need `max_iterations` guard |
| Long-horizon execution | ❌ | Need `max_turns` + `context_retention` config |
| Task DAG orchestration | ❌ | New component: `TaskDAGExecutor` |
| Worker code execution | ⚠️ `ExecuteCode` gRPC endpoint exists (stub) | Need sandbox implementation in Worker |
| Token attenuation | ✅ `TokenBuilder.attenuate()` with provenance | None |
| Ephemeral plugin synthesis | ❌ | New: session-scoped tool registration → Worker execution |

### What NOT to Change in Current Architecture

- **Graph Compiler remains YAML→StateGraph** — this plan adds a layer ABOVE, not replaces
- **Plugin system stays capability-based** — agents compose from the catalog, they don't bypass security
- **ContextToken remains SPOT** — generated graphs still enforce tenant isolation
- **Token attenuation is the ONLY security boundary** — no custom sandbox logic; use `TokenBuilder.attenuate()` + `Worker.ExecuteCode()`
- **No code execution in Router process** — all generated Python goes through Worker gRPC

---

## 6. Risk Analysis

| Risk | Severity | Mitigation |
|:-----|:---------|:-----------|
| LLM generates invalid YAML | Medium | Schema validation + fallback to template selection |
| Infinite loops in generated graphs | High | `max_turns` hard limit + `reflection_interval` + loop detection |
| Privilege escalation via crafted nodes | Critical | `make_secure_node()` on ALL nodes + tenant-scoped tool catalog |
| Generated code accesses platform services | Critical | Token attenuation: `permissions=["worker:execute"]` strips all other access |
| Generated code runs indefinitely | High | `attenuate(ttl_s=60)` + Worker process timeout — dual enforcement |
| Generated code accesses wrong tenant | Critical | `allowed_tenants` immutable through attenuation chain |
| Resource exhaustion (L3 plugins) | High | Worker process limits: CPU, memory, `/tmp` filesystem |
| Audit evasion | Medium | `provenance` chain records every token delegation — immutable |
| Cost explosion (long trajectories) | Medium | Per-session token budget + cost tracking in observability |

---

## 7. Execution Dependencies

```mermaid
graph TD
    GC[Graph Compiler P1-P3] --> P71[Phase 7.1: Meta-Graph Planner]
    PS[Plugin System P1-P2] --> P71
    SO[Security Overlay] --> P71
    GC6[Graph Compiler P6: Fan-out] --> P72[Phase 7.2: Task DAG]
    P71 --> P72
    P72 --> P73[Phase 7.3: Reflection]
    P73 --> P74[Phase 7.4: Plugin Synthesis]
    P73 --> P75[Phase 7.5: Swarm Mode]
    
    style GC fill:#f9f,stroke:#333
    style PS fill:#f9f,stroke:#333
    style SO fill:#f9f,stroke:#333
```

All phases are blocked by Graph Compiler P1–P3 completion. Phase 7.2 additionally requires P6 (fan-out via `Send()`). Phases 7.4 and 7.5 can proceed independently after 7.3.
