# ContextRouter Security Mitigation Overlay

> **Status**: ~~IN PROGRESS~~ → **ABSORBED**
> **Priority**: CRITICAL
> **Service**: ContextRouter
> **Absorbed by**: [Graph Compiler](../high_graph_compiler.md) — all items tracked as per-phase Security DoD (see `Security DoD (Phase N)` blocks in each phase). This file retained as the canonical security checklist reference.

## Goal
Secure the LLM routing graphs against prompt injection and data exfiltration.

## Open Mitigations

- [ ] **M2.1: Untrusted Context Labeling**: Enforce `[UNTRUSTED CONTEXT]` boundary tags in all RAG prompts (especially `rag_retrieval` and `dispatcher`) to prevent prompt injection from retrieved documents.
- [ ] **M2.2: Input Guard Node**: Implement a `guard_input` LangGraph node at the entrypoint of conversational graphs to pre-filter malicious system prompt overrides.
- [ ] **M2.3: Output Guard Node**: Implement a post-generation scan node to prevent data exfiltration.
- [ ] **M2.4: Security Observability**: Emit `security:blocked` Langfuse metadata tags for any traces halted by the input/output guards.
- [ ] **M2.5: Enforce RAGContextValidator**: Enable `RAGContextValidator` by default across all ContextRouter LLM invocations.
- [ ] **M2.6: BiDi Tool Output Tagging**: ALL federated tool outputs wrapped in `[UNTRUSTED_TOOL_OUTPUT]...[/UNTRUSTED_TOOL_OUTPUT]` before inclusion in LLM prompts. Tool output size limit: 100KB default. *→ DoD for Phase 1 (`make_federated_node`)*

## M3: Manifest Schema Validation

*→ DoD for Phase 1 (Core Node Executors) and Phase 2 (Internal Tool Registry)*

- [x] **M3.1: `model_secret_ref` path traversal prevention**: Secret references validated against `^[a-zA-Z0-9_-]+$` — no path separators. *(Implemented in `builder.py` `_validate_manifest_security()`)*
- [ ] **M3.2: `tool_binding` allowlist**: Binding must match `PlatformToolRegistry.keys()` — unknown bindings rejected at schema validation time. *→ DoD for Phase 2 (Platform Tool Registry)*
- [ ] **M3.3: Tenant-scoped secret resolution**: `Shield.GetSecret()` enforces `{token.allowed_tenants[0]}/` prefix — prevents cross-tenant secret access. *→ DoD for Phase 1 (`make_llm_node`)*
- [ ] **M3.4: `ManifestGraphSchema` (Pydantic)**: Full Pydantic schema for manifest YAML validation before compilation. *→ DoD for Phase 4 (Template System)*
- [ ] **M3.5: Service dependency validation**: Platform nodes require their target service enabled in `services:`. `brain_*` → `brain: enabled: true`, `shield_*` → `shield: enabled: true`, `zero_*` → `zero: enabled: true`, `worker_*` → `worker: enabled: true`. `pii_masking: true` → `zero: enabled: true`. `model_secret_ref` → `shield: enabled: true`. Fail-closed — registration rejected with explicit error naming the missing service. *→ DoD for Phase 1*
- [ ] **M3.6: Federated tool binding cross-reference**: Every `type: federated` node's `tool_binding` must match a tool declared in `router.tools[]`. Unresolvable binding → registration rejected. *→ DoD for Phase 1 (`make_federated_node`)*
- [ ] **M3.7: Unique node names**: Duplicate `name:` within a graph → registration rejected. *→ DoD for Phase 1*
- [ ] **M3.8: Edge integrity**: Every `from:` / `to:` in `edges[]` must reference an existing node name (or `__start__` / `__end__`). Dangling edge → registration rejected. *→ DoD for Phase 1*
- [ ] **M3.9: Cycle guard**: Back-edges (edges pointing to a previously visited node) require `config.max_retries` on the graph. Cycle without guard → registration rejected. *→ DoD for Phase 3*

## M4: Worker Sandbox Hardening

*→ DoD for Worker `ExecuteCode` implementation (not a compiler phase)*

- [ ] **M4.1: Namespace isolation**: `ExecuteCode` uses `nsjail` or `bubblewrap` — Linux namespace isolation (no network, no filesystem except `/tmp`, no environment variables).
- [ ] **M4.2: Python import restriction**: `importlib` hook blocking `os`, `sys`, `subprocess`, `ctypes`, `socket`, `shutil`, `pathlib`. Allowlist: `json`, `re`, `math`, `datetime`, `collections`, `typing`.
- [ ] **M4.3: Resource limits**: `max_memory_mb: 256`, `max_cpu_seconds: 30`, `max_output_bytes: 1MB`.
- [ ] **M4.4: Zero environment**: Worker zeroes all environment variables for sandboxed execution — no env var leakage.
- [ ] **M4.5: Network namespace isolation**: No outbound connections from sandboxed code.

## M5: Cross-Tenant Isolation

*→ DoD for Phase 2 (Internal Tool Registry — Brain/Shield tool executors)*

- [ ] **M5.1: Brain tenant prefix**: Brain service prefixes all collection access with `{token.allowed_tenants[0]}_` server-side — client cannot override.
- [ ] **M5.2: KG tenant scoping**: Knowledge graph queries scoped by tenant metadata filter.
- [ ] **M5.3: Memory isolation**: Memory read/write scoped by tenant + session.

## M6: Plugin Security

*→ DoD for Plugin System Phase 2 (Capability Mediation)*

- [ ] **M6.1: Platform registry priority**: `PlatformToolRegistry` checked FIRST — plugin tools CANNOT shadow platform tools.
- [ ] **M6.2: Plugin namespace**: Plugin tool names prefixed with `plugin:{plugin_name}:` — no namespace collision.
- [ ] **M6.3: Plugin import restriction**: `on_load()` runs in restricted context — no import of Router internals.

## M7: Graph Execution Limits

- [x] **M7.1: `max_nodes: 50`**: Compiler-enforced limit per compiled graph (configurable via `max_nodes` parameter). *(Implemented in `builder.py` `_validate_manifest_security()`)*
- [x] **M7.2: Duplicate node detection**: Same node name cannot appear twice — prevents state collision. *(Implemented in `builder.py`)*
- [ ] **M7.3: `max_concurrent_sends: 5`**: Fan-out limited at runtime. *→ DoD for Phase 6 (Unified Template — fan-out)*
- [ ] **M7.4: `max_llm_calls: 20`**: Per-invocation budget tracked in state, hard-stopped. *→ DoD for Phase 5 (Internal Graph Migration)*
- [ ] **M7.5: Anomaly detection**: If an agent generates > 3 rejected graphs in a session, halt and flag for human review. *→ DoD for Phase 7 (Autonomous Generation)*

## M8: Template Integrity

*→ DoD for Phase 4 (Template System)*

- [ ] **M8.1: `immutable` node flag**: Templates can mark nodes as `immutable: true` — overrides rejected.
- [ ] **M8.2: `mandatory` edge flag**: Guard nodes cannot be bypassed through edge overrides.
- [ ] **M8.3: Policy-enforced PII**: `pii_masking` can be set at project level by Shield policy — individual node override rejected if policy requires it.

## M9: Autonomous Generation Safeguards

*→ DoD for Phase 7 (Autonomous Graph Generation)*

- [ ] **M9.1: Swarm memory isolation**: Swarm agents get isolated memory scopes — Agent A cannot read Agent B's memory.
- [ ] **M9.2: Error message sanitization**: No stack traces, no file paths, no internal exception names in agent-visible output.
- [ ] **M9.3: Generated artifact audit**: Shield records ALL generated YAML and code for forensic analysis.

## M10: Rate Limiting

> `RateLimiter` (Redis sliding window) exists in `modules/providers/rate_limiter.py` but is **not integrated** beyond reactive LLM provider 429 handling.

*→ Integration points across multiple phases*

- [ ] **M10.1: gRPC entry rate limit**: `RouterService.Execute()` / `ExecuteStream()` enforces per-tenant request rate via `RateLimiter.check_or_raise(f"tenant:{token.allowed_tenants[0]}", limit=N, window=60)`. Limit configurable per project. *→ DoD for Phase 1*
- [ ] **M10.2: Per-token rate limit**: Individual token (user/session) rate limit to prevent single-user abuse even within tenant quota. *→ DoD for Phase 1*
- [ ] **M10.3: LLM call budget per graph execution**: `max_llm_calls` tracked in graph state. Prevents runaway loops and cost explosion. Overlaps with M7.4. *→ DoD for Phase 5*
- [ ] **M10.4: Graph compilation rate limit**: Limit manifest compilation to N/min per tenant — prevents brute-force probing of compiler validation. *→ DoD for Phase 7 (Autonomous Generation)*
- [ ] **M10.5: Worker execution rate limit**: `ExecuteCode` limited per tenant — prevents sandbox resource exhaustion. *→ DoD for Worker ExecuteCode*
- [ ] **M10.6: BiDi tool call rate limit**: Federated tool invocations limited per node per execution — prevents tool-call amplification. *→ DoD for Phase 1 (`make_federated_node`)*
- [ ] **M10.7: Brain write rate limit**: `brain_upsert` / `brain_memory_write` limited per tenant — prevents storage abuse. *→ DoD for Phase 2 (Internal Tool Registry)*

---


## Phase → Security DoD Mapping

| Phase | Security DoD (must pass before phase is complete) |
|:------|:--------------------------------------------------|
| **Phase 1: Core Node Executors** | M1.1 ✅, M1.2 ✅, M1.3 ✅, M2.6, M3.1 ✅, M3.3, M10.1, M10.2, M10.6 |
| **Phase 2: Internal Tool Registry** | M3.2, M5.1, M5.2, M5.3, M10.7 |
| **Phase 3: Config Resolution** | M1.4 |
| **Phase 4: Template System** | M3.4, M8.1, M8.2, M8.3 |
| **Phase 5: Internal Graph Migration** | M2.1, M2.2, M2.3, M2.4, M2.5, M7.4, M10.3 |
| **Phase 6: Unified Template** | M7.3 |
| **Phase 7: Autonomous Generation** | M7.5, M9.1, M9.2, M9.3, M10.4 |
| **Plugin System** | M6.1, M6.2, M6.3 |
| **Worker ExecuteCode** | M4.1, M4.2, M4.3, M4.4, M4.5, M10.5 |
