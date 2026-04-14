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
