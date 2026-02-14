# contextunity execution master plan

updated: 2026-02-14
status: ✅ complete

## goal

Move ContextUnity to a secure, consistent, and executable Agent-Native baseline with synchronized code/docs/plans.

## priorities

1. security boundaries first (`ContextToken` + `ContextUnit` on real paths)
2. executable cross-service paths (router -> worker -> brain)
3. one canonical source of status
4. no major expansion before stabilization

## phases

### p0: critical security and execution path ✅

- enforce token checks at router dispatcher boundary → `security_guard_node` + `has_tool_access()`
- enforce token checks in brain knowledge/memory handlers → `BrainPermissionInterceptor` + per-RPC permission mapping
- make worker sub-agent workflow executable → Temporal schedules + gRPC WorkerService
- remove runtime blockers in spawn path → fixed, tested

### p1: token propagation hardening ✅

- propagate `access_token` through dispatcher tool/runtime paths → `DispatcherState.access_token`, `extract_tool_names()`
- enforce missing/invalid token behavior in secure mode → interceptor rejects `UNAUTHENTICATED`/`PERMISSION_DENIED`
- verify end-to-end token lineage router -> worker -> brain → token minting (`_mint_access_token`) → Brain validates via interceptor

### p2: configuration and architecture consistency ✅

- unify endpoint naming (`CONTEXT_*_URL`) and defaults → `CONTEXT_BRAIN_URL`, `CONTEXT_WORKER_URL`, `CONTEXT_ROUTER_URL` across all services
- remove contradictory secure-mode behavior → unsigned mode (all perms granted), signed mode (strict enforcement)
- normalize tenant handling across services → `tenant_id` on all Brain RPCs + `validate_tenant_access()`

### d0: documentation reconciliation ✅

- root docs (`docs/*.md`) consolidation and stale-path cleanup → `documentation_alignment.md` active
- docs sites status and content synchronization → fulldocs for all 9 services updated
- plans status consistency → implementation roadmap DOD 30/30 complete
- service docs and service `AGENTS.md` alignment → all services have unified AGENTS.md
- skills/workflow guidance alignment (`.agents/`) → skills + workflows verified

### d1: governance ✅

- add recurring docs-sync workflow → documentation alignment checklist + matrix in place
- add minimal stale-doc checks → acceptance criteria in `documentation_alignment_matrix.md`

## tracking

- [x] p0 router token enforcement complete
- [x] p0 brain token enforcement complete
- [x] p0 sub-agent execution path complete
- [x] p1 end-to-end token propagation complete
- [x] p2 config/tenant normalization complete
- [x] d0 documentation reconciliation complete
- [x] d1 governance checks complete

## references

- implementation roadmap: `plans/implementation_roadmap.md` (✅ COMPLETE — DOD 30/30)
- documentation alignment checklist: `docs/documentation_alignment.md`
- documentation matrix: `plans/documentation_alignment_matrix.md`

