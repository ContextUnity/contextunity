# BIMRI — Brief Interaction Memory & Retrieval Intelligence
**Session Count**: 1 | **Last Updated**: 2026-04-14 | **Est. Tokens**: ~3k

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
- 3 executor types: LLM, Federated (BiDi), Platform (Brain/Shield/Zero/Worker).
- All nodes wrapped with `make_secure_node()` (capability stripping).
- 16 platform tool configs: all `frozen=True`, `extra="forbid"`, `Literal` constraints.

### C3. Hardening Standards (PERMANENT)
- Every Pydantic model: `frozen=True` + `extra="forbid"` + `Literal` on enum fields.
- String fields that reference paths/keys: regex `^[a-zA-Z0-9_-]+$`.
- Timeouts: always bounded with `Field(ge=1, le=MAX)`.
- `except Exception` only acceptable when re-wrapping into typed `ContextUnityError` subclass.
- Error messages to callers: NEVER include `str(e)` — sanitize to generic indicators.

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

---

## Tier 3 — Patterns

### P1. Hardening Sweep Pattern [ESTABLISHED, 6+]
Every new module/feature gets: exception audit + security review + Pydantic strictness.
Not a separate phase — baked into the development cycle. Skill: `code_quality/SKILL.md`.

### P2. Compile-first-then-swap [ESTABLISHED, 6+]
Registration of graphs/configs: always compile eagerly, only swap to registry on success.

### P3. Cross-cutting concerns = executor internals [ESTABLISHED, 6+]
PII scanning, rate limiting, audit logging belong inside executors, not as graph nodes.

### P4. TDD for compiler [DEVELOPING, 3-5]
RED→GREEN→REFACTOR for all compiler modules. 353 tests prove the pattern works.
