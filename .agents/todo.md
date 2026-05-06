# Active Task Plans

## Discovery & Pre-flight

- [x] Review `code_quality/SKILL.md` before executing new code logic
- [x] If this session touched paths under `docs/`, `tests/`, `packages/`, `services/`, or `extensions/`: run `python3 .agent/skills/mempalace_files_changed/scripts/mempalace_sync.py`, file new docs with MemPalace `mempalace_add_drawer`, update `.agent/lessons.md` or diary (see `AGENTS.md` → MEMPALACE HYGIENE).

## Open Work (Priority Grouped)

## Task: Unified Config Architecture Fixes

Date: 2026-05-06
Scope: `packages/core/src/contextunity/core/config`, Brain/Router/Shield/Worker/Workshop/Zero config modules, config tests
Risk: high
Status: completed — targeted verification `49 passed`; ruff targeted clean; MemPalace sync run.

### Steps

- [x] Fix core loader deep merge / dotted-path overrides and preserve config precedence.
- [x] Remove service env aliases; keep canonical env vars only.
- [x] Restore Router CLI explicit `--config` behavior through the unified loader.
- [x] Clean lint failures and add regression tests for nested merge and canonical env behavior.
- [x] Run targeted config verification and MemPalace hygiene before completion.

### Risks & Mitigations

- Risk: nested override merge can wipe sibling config sections. Mitigation: central recursive merge + regression tests.
- Risk: legacy aliases hide misconfiguration. Mitigation: one field → one canonical env var, no `or` fallback.
- Risk: endpoint discovery mutation blocks immutable config. Mitigation: record as follow-up; keep runtime mutation contained for this pass.

## Task: Router Tool Binding + Auth Contract Cleanup

Date: 2026-04-28
Scope: `packages/core`, `services/router`, `services/shield`, `services/view`, docs/tests
Status: implemented — targeted verification `485 passed`; View dashboard auth route test requires Django settings in shell.

### Steps

- [x] Remove canonical `type: platform`; keep only `llm`, `agent`, `tool`.
- [x] Route tool execution by `tool_binding`: bare/platform → platform registry, `federated:*` → BiDi.
- [x] Fix platform tool attenuation to registry-required scopes and inject effective token into state.
- [x] Restore `RegisterManifest` scoped auth with `tools:register:<project_id>`.
- [x] Split OpenSource HMAC vs Enterprise Shield Ed25519 token flow; reject `x-context-token` with Shield session tokens.
- [x] Harden ToolExecutorStream with verified token + tenant/project checks + stream nonce TTL.
- [x] Update docs/tests and run MemPalace sync.

## Task: Router Clean Graph Contract Refactor

Date: 2026-04-27
Scope: `packages/core` manifest/SDK, `services/router` compiler/registration/tests, router docs/examples/plans
Risk: high

### Steps

- [x] Map exact current contracts and affected tests before editing.
- [x] Update Core manifest schema/generator/bootstrap for the clean graph contract.
- [x] Update Router payloads, registration, compiler node types, tool discovery, and `type: agent` support.
- [x] Refactor large compiler/registration code along meaningful seams where feasible.
- [x] Update docs/plans/examples and remove stale tests.
- [x] Run targeted verification, fix regressions, sync MemPalace/memos.

### Risks & Mitigations

- Risk: Core and Router schema drift creates runtime-only failures. Mitigation: add contract tests across Core schema and Router registration.
- Risk: tool-calling agent behavior gets mixed with simple LLM behavior. Mitigation: keep `type: llm` direct-only and add separate `type: agent`.
- Risk: old `federated_tools` references survive in docs/tests. Mitigation: grep and remove active-contract references after code changes.

### ✅ Router — Unified Graph Architecture (`high_unified_graph_architecture.md`)

- [x] Phases 1–8 complete. Master plan finalized 2026-04-17.
- Remaining work → subordinate plans (Commerce EXT, Autonomous Gen, Drop LangChain).

### 🟥 Brain — Flat Memory Architecture (`high_flat_memory_architecture.md`)

- [ ] **A.4-A.6** Blackboard TTL + `brain_blackboard_*` tools + tests
- [ ] **B.1-B.12** `agent_experiences` table, Q-value system, fault classification, reward signals
- [ ] **C.1-C.9** `pipeline: memory:` injection, retrieval tiers, auto-extract
- [ ] **D.1-D.12** `memory_synthesis` Temporal workflow + dream cycle activities
- [ ] **E-G** Spatial search, seed data, View admin UI, MCP tools

### 🟡 Commerce Extension (`_extensions/commerce/high_manifest_integration.md`)

- [x] Phases 1–3: manifest multi-graph (5 graphs), federated handlers, template resolution, 0 Router deps
- [ ] **2.5** Integration validation: federated tools execute correctly end-to-end via BiDi (needs live services)
- [ ] **Phase 4** Worker workflows via manifest (gardener/enricher/matcher schedules → Temporal)

### 🟢 News Engine — closed (`_extensions/news_engine/high_manifest_integration.md`)

- Option B ✅. Extension removed. Content tools wired in Router. Consumer migration → Pink Pony project.

## Task: Security/contract/code-quality review

Date: 2026-04-27
Scope: current working tree diff across Core, Router, Brain, Shield, Worker, Zero, View
Status: reviewed — findings reported to user; no product code changed by reviewer.
Refined user decisions: remove `type: platform`; route all tools by `tool_binding`; no backward-compat for local graph config; enterprise uses only Shield-signed Ed25519 tokens to Router; reject `x-context-token` in Shield mode; restore `tools:register:<project_id>`; stream auth = signed token + rotating Redis-encrypted stream nonce; bare `tool_binding` shorthand means `platform:<tool>` while federated must be explicit.
