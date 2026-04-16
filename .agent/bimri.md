# BIMRI — Brief Interaction Memory & Retrieval Intelligence
**Session Count**: 8 | **Last Updated**: 2026-04-16 | **Est. Tokens**: ~7.8k

---

## Tier 1 — Core Context (Permanent)

### C1. ContextUnity Ecosystem
- Monorepo: `packages/core`, `extensions/commerce`, `services/{brain,router,worker,shield,zero,view}`
- All exceptions inherit `ContextUnityError`. No bare `Exception` in production.
- All inter-service comms via `ContextUnit` gRPC envelope + `ContextToken` capability stripping.
- Config via `SharedConfig`/`BasePlatformSettings`, never `os.getenv()`.

### C2. Router Graph Compiler — Unified Architecture
- **Branch**: `feature/router-unified-graph-architecture`
- **Entry**: `services/router/src/contextunity/router/cortex/graphs/compiler/builder.py`
- Compiler transforms YAML manifests → LangGraph StateGraphs.
- 3 executor types: LLM, Federated (BiDi), Platform (Brain/Shield/Zero/Worker/**Router**).
- `router_*` prefix = Router's own domain capabilities (RAG, SQL, news, commerce nodes).
- All nodes wrapped with `make_secure_node()` (capability stripping).
- 16+ platform tool configs: all `frozen=True`, `extra="forbid"`, `Literal` constraints.
- Each `router_*` tool has builtin defaults overridable via manifest `overrides:` section.

### C3. Hardening Standards (PERMANENT)
- Every Pydantic model: `frozen=True` + `extra="forbid"` + `Literal` on enum fields.
- String fields that reference paths/keys: regex `^[a-zA-Z0-9_-]+$`.
- Timeouts: always bounded with `Field(ge=1, le=MAX)`.
- `except Exception` only acceptable when re-wrapping into typed `ContextUnityError` subclass.
- Error messages to callers: NEVER include `str(e)` — sanitize to generic indicators.
- Execution payloads: `extra="forbid"` on ALL payloads (registration AND execution).

### C4. User Preferences
- Prefers Ukrainian for architectural discussions.
- Values defense-in-depth, security-first, no shortcuts.
- Demands TDD (RED→GREEN→REFACTOR) for all platform code.
- Strongly dislikes `dict[str, Any]` — push typed contracts wherever feasible.

---

## Tier 2 — Active Session Log

### [IMPORTANCE:4] [2026-04-14] [router, compiler, hardening] [W:4.0]
Phase 3 completed + cross-phase hardening. 353 tests, 0 regressions. Committed as `c5bd9869`.
- Config resolution (3-level hierarchy)
- State routing (dynamic keys)
- Memory injection (pipeline.memory)
- Cycle detection + HMAC provenance
- Atomic hot-reload
- Full Pydantic hardening sweep (16 models → frozen+forbid+Literal)
- Exception specificity audit: 4 fixes across config_resolver, registration, federated

### [IMPORTANCE:3] [2026-04-14] [security, audit] [W:3.0]
Security audit findings:
- FederatedToolTimeout misused for non-timeout errors → fixed to PlatformServiceError
- key_ref/policy_ref path traversal → regex validation
- _memory_load/_memory_save name collision → added to RESERVED_NODE_NAMES
- Experience values unbounded → Pydantic Field bounds
- language.py str(e) leak → sanitized

### [IMPORTANCE:4] [2026-04-14] [router, planning, phase4] [W:4.0]
Phase 4 plan created: `docs/plans/router/high_phase4_template_system.md`
Key decisions locked:
- `_trace` node: platform node calling brain_upsert (same pattern as _memory_save)
- Prompt parameterization: `str.format_map()` with `ctx_` prefix convention
- code_quality skill hardened with Pydantic/Exception/Security sections
- BIMRI initialized

### [IMPORTANCE:5] [2026-04-15] [router, compiler, phase4, templates] [W:5.0]
**Phase 4 COMPLETE** — Template System fully operational. Strict TDD, all GREEN:
- `compiler/template_loader.py`: 5 Pydantic models, frozen+forbid+Literal+field_validator
- `compiler/trace_injection.py`: _trace platform node auto-injected before __end__, idempotent
- `compiler/prompt_resolver.py`: registry + ctx_ prefix validation + format_map + auto-discovery (9 built-in prompts)
- `compiler/builder.py`: `build_from_template()` — template → load → merge → compile
- `service/mixins/registration.py`: `yaml:` prefix dispatch + atomic hot-reload + ConfigurationError alignment
- `cortex/templates/rag_retrieval.yaml`: 6 nodes, 8 edges (declarative graph.py equivalent)
- Security: node name regex, secret_ref traversal, unsafe override keys, bare except→ValidationError
- 52 new tests total, 512 passed, 0 failed. Lint clean.

### [IMPORTANCE:4] [2026-04-15] [router, planning, architecture] [W:4.0]
**Plan Correction** — 8 contradictions fixed across 4 plan files:
- RAG/SQL/news/commerce nodes → `router_*` platform tools (not `type: llm`)
- Phase numbering aligned: P5 = router tools + internal migration, P5b = extension migration
- `rag_retrieval.yaml` v2.0: all `type: platform` with `router_*` bindings
- Stale refs cleaned: `internal_tool`, `make_llm_node() is mock`, `Zero nodes require imperative Python`
- Token scope: flat `router:execute` (per-node attenuation via `make_secure_node()`)

### [IMPORTANCE:4] [2026-04-15] [router, compiler, phase5, platform-tools] [W:4.0]
**Phase 5 steps 5.1-5.4 GREEN** — Router platform tools registered:
- `router_` added to `_KNOWN_PREFIXES` in `platform_registry.py`
- `platform_tools/router.py`: 8 Pydantic configs (frozen+forbid+bounded) + 8 async adapters
- Adapter pattern: `(state, config) -> inject config -> call original node_fn(state) -> dict`
- 14 RED tests written by prior session -> all 14 GREEN. 418 total, 0 fail
- Security: `router:execute` scope on all; `brain:read` on `router_retrieve`; no bare except; PlatformServiceError wrapping

### [IMPORTANCE:4] [2026-04-15] [router, compiler, phase5b, templates, tech-debt] [W:4.0]
**Phase 5.B COMPLETE** — Template migration + tech debt resolved:
- **Tech debt fixed**: stdlib `logging` -> `get_contextunit_logger` in 5 platform_tools files (brain, shield, worker, zero, language)
- `rag_retrieval.yaml` v2.0: 8 nodes all `type: platform` + `output_mode: direct`
- `sql_analytics.yaml` v1.0: 4 nodes (`router_sql_plan/execute/verify/visualize`)
- `platform_tools/router_sql.py`: 4 Pydantic configs + 4 async adapters
- `output_mode: "direct"` support in `make_platform_node()` — direct state passthrough for `router_*` tools
- `_SELF_HOSTED_PREFIXES` in `validation.py` — `router_`/`language_` skip service dependency check
- 9 override mechanism tests: model swap, config merge, type escalation blocked, phantom node blocked, unsafe key rejected
- 448 total tests, 0 failed. 30 new tests this session. Lint clean.

### [IMPORTANCE:4] [2026-04-16] [router, compiler, phase6, rag] [W:4.0]
**Phase 6 COMPLETE** — Unified RAG Pipeline & Multi-Graph Architecture:
- Fan-out Compiler: langgraph `Send()` support for parallel data sources (`selected_sources`)
- Synthesizer node: platform tool to merge map-reduce outputs
- Manifest Maps: `graph` object in `contextunity.project.yaml` migrated to nested dict for multi-graph routing (traverse, pinkpony, commerce)
- Deprecation Aliases: `rag_retrieval` & `sql_analytics` transparently expand to `retrieval_augmented`
- Web Search: Removed obsolete `rag_and_web` intent; extracted native `web` DataSourceDefinition and `router_web_search` platform tool
- Graph verification stringency handled; 43 pipeline tests pass.

### [IMPORTANCE:5] [2026-04-16] [router, audit, security, bugs] [W:5.0]
**Deep Audit — 3 CRITICAL bugs fixed, 2 HIGH cleanups, 1 MEDIUM hardening:**
- **C1+C2 FIX**: `ExecuteNode` had broken graph lookup (resolved name vs graph key mismatch) AND `.router_callbacks` accessed on plain string. Fixed with `_extract_graph_key()` helper + new `_project_router_callbacks` dict stored during `RegisterManifest`.
- **C3 FIX**: Test `test_execute_node.py` stored `GraphEntry` objects instead of production `dict[str, str]` — masked runtime crash. Tests now mirror production data flow.
- **H1 FIX**: Bare `ValueError`/`PermissionError` in `ExecuteNode` replaced with typed `ConfigurationError`/`SecurityError`.
- **H2 FIX**: Dead `_ensure_builtin_graphs_loaded()` referencing deleted `commerce.graph` modules removed.
- **M2 FIX**: `extra="forbid"` added to `ExecuteDispatcherPayload`, `ExecuteAgentPayload`, `ExecuteNodePayload`.
- 565 tests GREEN (+1 new fail-closed callback test). Lint clean.

### [IMPORTANCE:4] [2026-04-16] [commerce, compiler, security] [W:4.0]
**Commerce Matcher RLM Delegation & Security COMPLETE**:
- Refactored `RLMBulkMatcher` to delegate execution to `router_rlm_process` via `RouterClient.execute_node`.
- **SPOT Enforced**: Security hardened by replacing string `tenant_id` with `mint_client_token()`. Stripped raw IDs from graph state payloads, forcing strict verification.
- Fixed manifest schema validation: added `ManifestFederatedToolBinding` mapping to `RouterGraph` in core models.
- 11 RED tests implemented and passed for SPOT compliance and capability validation.

---

## Tier 3 — Patterns

### P1. Hardening Sweep Pattern [ESTABLISHED, 6+]
Every new module/feature gets: exception audit + security review + Pydantic strictness.
Not a separate phase — baked into the development cycle. Skill: `code_quality/SKILL.md`.

### P2. Compile-first-then-swap [ESTABLISHED, 6+]
Registration of graphs/configs: always compile eagerly, only swap to registry on success.

### P3. Cross-cutting concerns = executor internals [ESTABLISHED, 6+]
PII scanning, rate limiting, audit logging belong inside executors, not as graph nodes.

### P4. TDD for compiler [ESTABLISHED, 6+]
RED->GREEN->REFACTOR for all compiler modules. 565 tests prove the pattern works.

### P5. Domain nodes = platform tools [ESTABLISHED, 6+]
All domain node implementations (RAG, SQL, news, commerce) are `router_*` platform tools. Node logic preserved in `.py` files. YAML composes them into pipelines. Adapter pattern proven: `(state, config) -> inject -> delegate -> dict`. `output_mode: direct` enables state passthrough. Self-hosted prefixes skip service validation.

### P6. Test fixtures must mirror production types [EMERGING, 1]
Test mocks storing rich objects (GraphEntry) when production stores primitives (str) masks runtime crashes. Always replicate exact data types from the registration/storage code path.
