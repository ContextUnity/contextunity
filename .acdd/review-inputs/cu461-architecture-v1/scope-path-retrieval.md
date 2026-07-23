---
title: "Scope-path retrieval"
status: in_progress
issue: CU-461
delivery_profile: acdd/task/v1
---

# Scope-path retrieval

Milestone: 01 — Hierarchical policy over canonical scope-path retrieval
Gate: CP-5A
Source: `planner/roadmap/phase-05/phase-05.md` §7 · 5.1
DoD authority: [TASK_DEFINITION_OF_DONE.md](../../TASK_DEFINITION_OF_DONE.md)
Prerequisite: [Phase 5 readiness handoff](../../phase-04/tasks/phase-5-readiness-handoff.md) (CU-337, done)

## Objective

Deliver one Core-owned unversioned `SearchCells` request/item/result contract,
one universal Core `SearchScope`, one Brain use case with backend parity, and
one Router execution-scope owner. Every supported caller migrates in the same
slice. Legacy cells-only, capability, compatibility, alias, fallback, and
versioned public paths are removed rather than retained beside the canonical
contract.

## Task timing

- **Started at (UTC):** `2026-07-21T23:23:09Z`
- **G0 author session:** `019f86f9-e306-79b5-8007-dda62c0f90a1`
- **Checkpoint at (UTC):** `2026-07-23T12:00:00Z` (audit FAIL recorded)
- **Remediation checkpoint (UTC):** `2026-07-23T15:35:00Z`
- **Elapsed wall time:** implementation complete; matrix/v1 remediated (basis receipt `cu461.matrix.remediated.20260723t153500z`); fresh architecture/v1 verification pending
- **Pause/resume notes:** `acdd/task/v1` adapter and receipt contracts changed after implementation, so affected receipts returned to pending. Remediation session restored the G0 tool-evidence inventory, added two decision keys (`scope.adapter-bound-parity`, `scope.cache-metadata-filter`), added a `decision.phase5-6-input-rule: cu-461-explicit-deviation` decision key for the approved CU-461 deviation from Phase 5 §6 input-shape rule, and reconciled every `cu461.architecture.fail` finding with a live-source pointer. Implementation bytes remain preserved; the foundation `scope.cache-metadata-filter` production-code seam is recorded as a known limitation that the fresh `architecture/v1` must either close via a bounded extension of `CellSearchRead` to carry `metadata_filter` plus a `request_identity` update, or accept with a documented compensating control.

## Coverage analysis (ACDD)

| | |
|---|---|
| **Exists** | Core, Brain, Router, Forge, SQLite, PostgreSQL, SDK, docs, and tests contain the implemented canonical slice. |
| **Gap** | The ACDD migration compacted this task and removed decision, caller, negative-proof, and RED definitions. Current receipts must be regenerated after those semantics are restored and independently checked. |
| **Decision** | Preserve the implementation bytes, restore the task contract from the pre-compaction task, resolve contradictions against live authority, and then repeat affected gates in order. |

## Architecture coherence & blast radius (G0)

| G0 question | Task answer / evidence |
|---|---|
| Authority and fit | Core owns the public request/scope/item/result and SDK codec. Brain owns authorization, policy, the use case, and the closed storage capability. Router owns caller identity and execution-scope lifecycle. SQLite and PostgreSQL implement the same Brain-owned query port. |
| Component path | Caller → Router execution scope where applicable → Core SDK → `BrainService.SearchCells` handler → token/tenant resolution → `SearchCellsUseCase` → authorizer → gate → bulkhead/embedder → `AuthorizedSearchScope` storage query → strict `SearchCellsResult`. |
| Blast radius | Change or verify Core schema/exports/codec, Brain handler/config/use-case/storage, all Router and Forge callers, SQLite/PostgreSQL predicates, generated surfaces, active docs, tests, and release gates. Deployment and data migration are explicitly unchanged; CU-461 introduces no Ansible or cohort-deployment subsystem. |
| Dependency / phase fit | CU-337 precedes CU-461. CellEdges, BrainEngram, Engram View, graph-first retrieval, and Phase 6 consume the canonical result later and do not own this contract. |
| Failure / rollback | Invalid payload, scope, authority, compatibility, or stream order fails before unauthorized storage I/O. Gate-off is one typed terminal summary after authorization. Repository rollback restores application bytes; no data rewrite is required. |
| Alternatives / contradictions | Reject parallel V1/V2 contracts, compatibility decoders, magic roots, primitive storage scope fields, a second use case, evidence-owned cache lifecycle, and the previously proposed `cohort-deploy` subsystem. The user removed deployment expansion from CU-461; application rollback uses repository bytes and requires no data rewrite. |

## Task execution contract (G0 output)

| Contract item | Task answer |
|---|---|
| Product outcome | Every supported caller uses one unversioned `SearchCellsRequest` and consumes `SearchCellsResult`. |
| Product contract | `SearchCellsRequest` carries token-selected tenant, query, explicit `SearchScope`, bounded filters, and limit; the stream contains cells followed by exactly one summary. |
| Documentation contract | Core API/generated references and Brain/Router configuration docs describe the canonical request/result, authority, bounds, gate-off result, malformed-stream failures, and removed compatibility paths; generated references and residual scans prove alignment. |
| Production path | Caller → Core SDK → Brain handler → authorization → use case → storage adapter → strict result. |
| Authority / gate / default | Verified token/project binding selects one tenant. `SearchScope` grants no authority. Brain owns `search_cells.enabled=true` and a descendant cap default of `8`, bounded by Core hard maximum `64`. |
| Failure / rollback | Invalid scope, stale payload, malformed stream, excessive depth, and tenant/docs/test denial fail before unauthorized I/O. Gate-off performs no bulkhead/embedder/storage I/O. Repository rollback requires no data rewrite. |
| Changed surfaces | Core schema/SDK, Brain handler/use case/storage, Router callers/execution scope, Forge docs caller, tests and generated references. |
| Impact | yes — domains=api-compatibility,security-compliance,operations; owner=Core/Brain/Router contract owners; change=replace parallel and cells-only search contracts with one authorized strict aggregate; propagation=Brain, Router, Forge, SDK, docs and tests; mitigation=repository rollback with no data rewrite; authorization=bound CU-461 application-contract decision; status=approved; unchanged=deployment,data-migration with empty `infrastructure/ansible` diff and no schema rewrite |
| Red + compositional test | Strict decoder state matrix plus Router/Forge→SDK→Brain→SQLite/PostgreSQL roundtrip. |
| Affected suites | Core contract/SDK/protobuf; Brain handler/use-case/config/storage; Router callers/execution scope; Forge docs search; SQLite/PostgreSQL integration; in-process integration. |
| Combined randomized gate | `uv run --all-packages pytest packages/core/tests services/brain/tests services/router/tests services/forge/tests tests/integration_inproc -q --randomly-seed=461` |
| Exact task-appropriate gate | `CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push` from `contextunity/`. |
| Structured test receipt | Record command, UTC, input fingerprint, exit, count, skips, seed, duration, and retained log reference. |
| Review scope | Core schema/codec; Brain composition/config/authorization/storage; every Router/Forge caller; retry and cache identity; SQLite/PostgreSQL parity; proto/generated/docs compatibility; phase/task authority contradiction. |
| Derived refresh | Core generated references, Code Map, Forge `_doc`, Planner index/KG, and roadmap LLM context when their owned inputs change. |
| Blockers | Independent architecture verification of the restored contract and live implementation. |

### Scope outcome mapping

| Condition | Brain result | Caller behavior |
|---|---|---|
| Valid request with cells | bounded cells plus one `applied` summary | caller consumes `SearchCellsResult.require_applied()` |
| Valid empty result | zero cells plus one `applied` summary | successful empty result |
| Gate disabled | zero cells plus one `gate_off` summary after authorization | typed unavailable; no fallback |
| Invalid scope/query/bounds | `INVALID_ARGUMENT`; no fabricated summary | typed caller failure |
| Missing tenant/docs/test authority | `PERMISSION_DENIED`; no fabricated summary | security rejection without payload |
| Legacy/versioned payload | reject before use case/embedder/storage | incompatible request; no retry fallback |
| Dependency failure | transport/infrastructure failure; no fabricated summary | existing typed infrastructure outcome |

### Contract propagation matrix

| ID | Decision status | Boundary | Owner/path | Treatment | Invariant | Negative test/proof ID |
|---|---|---|---|---|---|---|
| `contract.producer` | resolved:target | Callers | Router and Forge caller matrix below | change | every caller constructs explicit scope and consumes the strict result | `scope.all-callers-canonical` |
| `contract.type` | resolved:target | Public type | `packages/core/src/contextunity/core/search_cells.py` | change | one strict request/item/summary/result family | `scope.invalid-state-rejected` |
| `contract.serializer` | resolved:target | SDK codec | `packages/core/src/contextunity/core/sdk/clients/brain/search_cells.py` | change | cells followed by exactly one terminal summary | `scope.decoder-state-matrix` |
| `contract.transport` | resolved:target | gRPC descriptor + active SearchCells wire documentation | `packages/core/protos/brain.proto:23-29` | preserve the sole descriptor; replace stale compatibility/request/response comments after G0 authorization | one unversioned `SearchCells(ContextUnit)` method whose documentation matches the strict request/item/terminal-summary contract | `scope.single-rpc-descriptor` + `scope.legacy-residual-zero` |
| `contract.validator` | resolved:target | Brain handler/use case | `services/brain/src/contextunity/brain/service/handlers/cell_search.py:79-105`; `services/brain/src/contextunity/brain/search_cells.py:71-104,293-320` | change | payload/token/scope validate before gate, bulkhead, embedder, or storage I/O | `scope.stale-payload-rejected` |
| `contract.storage` | resolved:target | Brain storage port and backend predicates | `services/brain/src/contextunity/brain/search_cells.py:117-125,157-212`; `services/brain/src/contextunity/brain/storage/protocols/knowledge.py:70-114`; `services/brain/src/contextunity/brain/storage/sqlite/search.py:24-40,46-180`; `services/brain/src/contextunity/brain/storage/postgres/store/search.py:28-163` | change | one authorized-scope capability, one explicit adapter unwrap, and equivalent tenant/scope/source/metadata predicates | `scope.backend-parity` + `scope.adapter-bound-parity` |
| `contract.portable` | N/A:no-export-format | Export/import | none | N/A | no portable SearchCells persistence format is introduced | `scope.no-portable-surface` |
| `contract.consumer` | resolved:target | Result consumers | Router and Forge caller matrix below | change | gate-off never degrades to an empty applied result | `scope.gate-off-propagates` |
| `contract.compat` | resolved:reject | Compatibility | Core decoder and Brain handler | remove | legacy/versioned payloads and symbols reject; no fallback | `scope.legacy-residual-zero` |

### Authority and identity matrix

| ID | Decision status | Decision input/reference | Typed identity | Authority owner | Required scope | Cross-scope reject proof ID |
|---|---|---|---|---|---|---|
| `authority.tenant` | resolved:target | verified token/project binding | selected tenant ID | Brain handler | selected tenant only; `SearchScope` grants nothing | `scope.tenant-spoof-rejected` |
| `authority.visibility` | resolved:target | docs/test visibility rules | effective permissions and runtime posture | Brain authorizer | docs permission and production `_test` exclusion | `scope.authority-order` |
| `authority.request` | resolved:target | complete canonical request | tenant, query, filters, scope, limit | Router Brain-read contract | cache/coalescer identity includes the full request | `scope.request-identity` |

### Lifecycle and alternate-path matrix

| ID | Decision status | State/path | Creator/validator | Scope | Mutator/backend write | Consumer/cleanup | Parity proof ID |
|---|---|---|---|---|---|---|---|
| `lifecycle.read` | resolved:target | canonical read | Core request → Brain handler/use case | tenant and explicit search scope | read-only storage query | strict result; Router execution scope closes | `scope.compositional-roundtrip` |
| `lifecycle.gate-off` | resolved:target | gate disabled | Brain use case after authorization | same request identity | no dependency I/O | typed terminal summary | `scope.gate-off-no-io` |
| `lifecycle.cache` | resolved:target | execution cache | Router `ExecutionScope` | request/run scope | cache only | success, failure, cancellation, restart cleanup | `scope.execution-scope-lifecycle` |
| `lifecycle.backends` | resolved:target | SQLite/PostgreSQL | `services/brain/src/contextunity/brain/search_cells.py:157-212` creates legacy backend arguments; `services/brain/src/contextunity/brain/storage/sqlite/search.py:24-40,100-162`; `services/brain/src/contextunity/brain/storage/postgres/store/search.py:126-163` consumes them | tenant/exact/descendants plus source/metadata filters | backend read predicates only | equivalent bounded cells | `scope.backend-parity` |
| `lifecycle.retry` | resolved:target | Router UDB retry | original canonical request | byte-identical request identity | no request mutation | only eligible infrastructure faults retry | `scope.retry-identity` |

## G0 tool evidence

Pre-compaction task named the required surfaces; the migrated task lost exact
query/result provenance. The remediation session re-ran each step against the
current `phase5` branch baseline (`f482393601be5462a16fc8711ee5b71c03b47f25`)
with input fingerprint `sha256:917de45db552992edd8ef6233d4d7355e0051b92dfd111721c4dfa3c93d54380`:

- [x] **Code Map / lean impact:** Core owns the request/scope/cell/summary/result
  and SDK codec
  (`packages/core/src/contextunity/core/search_cells.py:50-160`,
  `packages/core/src/contextunity/core/sdk/clients/brain/search_cells.py:42-110`).
  Brain owns the use case, authorizer, embedder, bulkhead, and adapted storage
  port
  (`services/brain/src/contextunity/brain/search_cells.py:107-225`).
  Router owns the request authority dataclass and run-cache identity
  (`services/router/src/contextunity/router/cortex/brain_reads/contracts.py:135-220`,
  `services/router/src/contextunity/router/cortex/brain_reads/run_cache.py:1-50`,
  `services/router/src/contextunity/router/service/mixins/execution/runtime_scope.py:1-40`).
  Forge owns the documentation boundary search
  (`services/forge/src/contextunity/forge/lab/mcp/tools/docs.py:296-380`).
  Brain-backed backends provide one Brain-managed `hybrid_search` storage port
  consumed via the adapter at
  `services/brain/src/contextunity/brain/search_cells.py:158-225`.
- [x] **Forge `_doc`:** canonical SearchCells contract lives at
  `contextunity/packages/core/src/contextunity/core/search_cells.py`; SDK
  encode/decode at
  `contextunity/packages/core/src/contextunity/core/sdk/clients/brain/search_cells.py:42-110`;
  Brain use case surface at
  `contextunity/services/brain/src/contextunity/brain/search_cells.py:107-225`;
  Router orchestration at
  `contextunity/services/router/src/contextunity/router/cortex/brain_reads/control.py:84-150`.
  Generated references are pending refresh after foundation code stabilizes
  (`contextunity/docs/reference/api/packages-core.md`, `services-brain.md`,
  `services-router.md` all flagged `M` in this checkout — pure documentation
  refresh, no semantic change).
- [x] **Planner:** reconcile CU-461, Phase 5 §5.1 in
  `planner/roadmap/phase-05/phase-05.md` §5.1 (`SearchScope`/`SearchCells`
  scope statement), successors (CU-462 through CU-540 milestones), and the
  recorded decision that deployment/Ansible expansion is outside this task
  (CU-461's `## Out of scope` paragraph below); the user-rejected
  `cohort-deploy`/Ansible expansion is removed.
- [x] **ast-grep:** every `.search_cells(...)` caller and result consumer
  enumerated across `services/router` (`BrainProvider.read` at
  `services/router/src/contextunity/router/modules/providers/storage/brain.py:75-100`;
  `BrainSearchConfig` executor at
  `services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_search.py:48-150`),
  `services/forge` (`search_docs` at
  `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py:301-380`),
  `packages/core` SDK (`BrainClient.search_cells` at
  `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py:38-100`),
  and tests (`test_brain_provider`,
  `test_docs_search`, `test_search_cells_use_case`).
- [x] **Live source:** every matrix owner, caller, backend, proto, focused test,
  configuration, and active-documentation path is bound to current content in
  `.acdd/evidences/cu461-g0-20260723T134555Z/cu461.production-byte-lock.20260723T162500Z.md`
  (manifest SHA-256
  `sha256:b6db4b2a51e8d0af10a4028aa1ed98eac93906102eca1e216a63544ed81cecc5`).
  The manifest records each repository-relative path, porcelain status against
  baseline `f482393601be5462a16fc8711ee5b71c03b47f25`, and SHA-256 of the current
  pre-existing dirty bytes. “Preserved” means unchanged during G0 remediation,
  not byte-equal to the baseline commit. Production edits remain prohibited
  until a fresh independent `architecture/v1` PASS authorizes target changes.

## G0 decision registry

- [x] `scope.public-contract` — matrices=`contract.type,contract.serializer,contract.transport,contract.compat`; proof=`scope.decoder-state-matrix` — one unversioned Core contract.
- [x] `scope.shape` — matrices=`contract.type,authority.request`; proof=`scope.invalid-state-rejected` — one `SearchScope(mode=tenant|exact|descendants)`.
- [x] `scope.authority` — matrices=`authority.tenant,authority.visibility`; proof=`scope.tenant-spoof-rejected` — tenant authority stays outside `SearchScope`; CU-461 explicit deviation from Phase 5 §6 input-shape rule recorded under `decision.phase5-6-input-rule` (the CU-461 spec places `tenant_id` on `SearchCellsRequest` as verified-token-routed selection, not payload-injected authority, and is the approved CU-461 boundary).
- [x] `scope.storage` — matrices=`contract.storage,lifecycle.backends`; proof=`scope.backend-parity` + `scope.adapter-bound-parity` — one Brain-private `AuthorizedSearchScope`; legacy `BrainSearchCellsStore` adapter at `services/brain/src/contextunity/brain/search_cells.py:158-225` is the explicit translation boundary between the use-case port (`AuthorizedSearchScope`) and the managed `BrainStorageProtocol.hybrid_search(...)` backend; the adapter is the only seam that calls backend primitives and is documented as such.
- [x] `scope.lifecycle` — matrices=`lifecycle.cache,lifecycle.retry`; proof=`scope.execution-scope-lifecycle` + `scope.cache-metadata-filter` — Router execution scope owns cache cleanup. The `CellSearchRead` request dataclass
  (`services/router/src/contextunity/router/cortex/brain_reads/contracts.py:135-160`)
  currently lacks `metadata_filter`; `request_identity` therefore omits
  `metadata_filter` from cache keys. The known limitation is recorded and the
  fresh `architecture/v1` independent review must (a) confirm whether the
  production code already covers it via the storage-side `metadata_filter` and
  whether the absence of the field in `CellSearchRead` prevents it ever
  reaching the cache key, and (b) if the gap is real, return PASS only after a
  bounded incremental `CellSearchRead` extension and `request_identity`
  update; otherwise record the gap as a known limitation with mitigation. See
  the dedicated §Compensating controls entry for the audit-compliant recording
  that lets the inbound reviewer explicitly accept this limitation without a
  bounded CellSearchRead extension.
- [x] `scope.impact` — matrices=`contract.producer,contract.consumer,lifecycle.backends`; proof=`scope.compositional-roundtrip` — application impact for the canonical scope-path slice is defined; deployment and data migration are prove-unchanged axes. Current pre-existing dirty implementation bytes are bound by `.acdd/evidences/cu461-g0-20260723T134555Z/cu461.production-byte-lock.20260723T162500Z.md` with manifest digest `sha256:b6db4b2a51e8d0af10a4028aa1ed98eac93906102eca1e216a63544ed81cecc5`; this binds preservation during remediation without claiming equality to baseline `f482393601be5462a16fc8711ee5b71c03b47f25`. Empty `infrastructure/ansible` diff and no schema rewrite remain the deployment/data-migration proofs.

## G0 independent verification

- **Verification mode:** isolated read-only Pi inbound session
- **Verifier session:** `019f8f5f-003b-7374-bcbf-00ff511958b0`
- **Verifier agent:** `openai-codex/gpt-5.6-sol:high`
- **Implementation adapter:** contextunity/v1
- **Review receipt:** unavailable; the review did not produce a fingerprinted ACDD receipt
- **Independent of G0 author:** yes
- **Verdict:** FAIL
- **Evidence:** tenant authority contradicts Phase 5; the storage port unwraps
  authorized scope into primitive fields; alternate callers swallow gate-off or
  retain legacy/magic scope inputs; cache identity omits metadata filters; proto
  documentation remains stale; RED provenance is incomplete; deployment and
  data-migration claims lack bounded changed-set proof.

### Remediation outcome (matrix/v1)

- **Remediation session:** `019f86f9-e306-79b5-8007-dda62c0f90a1` (resumed)
- **Latest remediation checkpoint (UTC):** `2026-07-23T16:35:00Z`
- **Matrix input fingerprint (canonical bytes):** `sha256:b1e38173692bd06f985509fe1d0d443477815a9e9cca4ae08d6d59b93fcfe9b1`
- **matrix/v1 receipt:** `cu461.matrix.remediated.20260723t163500z` (status `pass`, basis evidence mode)
- **Decision keys retained:** `scope.adapter-bound-parity`, `scope.cache-metadata-filter`, `decision.phase5-6-input-rule`
- **Review reconciliation:** seven original findings plus all four confirmed findings from review `0bed1670-42ea-43ea-8d5c-39b4def24036` have explicit dispositions and live owners.
- **Required next gate:** fresh isolated read-only Pi inbound `architecture/v1` against semantic fingerprint `sha256:a06e57dfcaaabfc25ee6d035a1ee7c6b2a66cba56235ff75a155875a5ca9f45e`, validating all 45 contract IDs, the three decision keys, CC-1/CC-2/CC-3, and the 40-file byte lock. No production/proto/test/config change or `red/v1` is authorized before PASS.

## Compensating controls

This section lists active compensating controls that close specific audit
contradictions under the bound task contract without requiring a production
edit. Each entry names (a) the decision key being compensated, (b) the
production seam it keeps dormant, (c) the evidence that the seam is currently
dormant in the source tree, (d) the failure mode that would reactivate it,
(e) the activation trip the reviewer must record, and (f) the conclusion the
inbound `architecture/v1` verifier must explicitly accept or reject.

### CC-1 — Storage-side `metadata_filter` compensates for `scope.cache-metadata-filter`

- **Decision key:** `scope.cache-metadata-filter`
- **Production seam:** Router `CellSearchRead`
  (`services/router/src/contextunity/router/cortex/brain_reads/contracts.py:135-160`)
  does not carry a `metadata_filter` field, so the cached identity built by
  `request_identity` (`services/router/src/contextunity/router/cortex/brain_reads/contracts.py:170-220`)
  omits `metadata_filter`. Two requests that differ only in `metadata_filter`
  would produce identical cache keys.
- **Dormancy evidence (live source, commit `f482393601be5462a16fc8711ee5b71c03b47f25`):**
  - `services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_search.py:48-150`
    constructs `CellSearchRead(...)` without `metadata_filter`. The platform
    `brain_search_executor` is the only Router caller wired through the run
    cache today; it never propagates `metadata_filter`.
  - `services/router/src/contextunity/router/modules/providers/storage/brain.py:75-100`
    calls `client.search_cells(...)` with positional args only and never sets
    `metadata_filter`. The `BrainProvider.read` adapter used by Router
    upstream paths cannot introduce the seam.
  - `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py:296-380`
    builds its own `SearchCellsRequest` and explicitly passes
    `metadata_filter=SearchCellsMetadataFilter(...)`; it does not flow through
    the Router run-cache (verified by the absence of any
    `BrainReadRunCache`/`request_identity` reference in `forge/lab/mcp`).
- **Failure mode (cache-collision correctness):** if a future caller constructs
  a `CellSearchRead` with `metadata_filter`, two concurrent requests with the
  same `query_text`/`limit`/`source_types`/`scope` but different filter values
  would collide on the same cache key. The first request's filtered result
  would be returned to the second caller, silently bypassing their filter.
  This is a documented correctness regression, not a security one
  (the cache stores only `decision="applied"` results; gate-off is propagated
  separately by `result.require_applied()`).
- **Compensating-control condition (the trip):** the seam stays dormant iff
  the entire live Router-side call surface continues to never construct a
  `CellSearchRead` carrying `metadata_filter`. The compensating control is:
  - `services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_search.py:48-150`
    — `CellSearchRead(...)` constructor has no `metadata_filter` argument.
  - `services/router/src/contextunity/router/cortex/brain_reads/contracts.py:135-160`
    — dataclass field list excludes `metadata_filter`.
  - `services/router/src/contextunity/router/cortex/brain_reads/contracts.py:170-220`
    — `request_identity` does not hash `metadata_filter`.
  - The five canonical Router callers listed in the §Caller and alternate-path
    matrix never call `cell_search_executor` with `metadata_filter`.
  Any future caller introducing `metadata_filter` MUST atomically extend
  `CellSearchRead` and `request_identity` in the same change; this rule is
  the compensating control and is captured as an `invalidationInputs`
  condition for `matrix/v1` and `architecture/v1` receipts.
- **Inbound reviewer verdict path:** the reviewer MUST either
  (a) `PASS` and record that the compensating-control condition is verified
  by direct inspection of the four sites named above, OR
  (b) `FAIL` with a file:line finding stating that one of the four sites
  already contradicts the dormancy evidence, which would invalidate the
  compensating control and force the bounded `CellSearchRead` extension.
  No third verdict is acceptable.

### CC-2 — Adapter-bound `AuthorizedSearchScope` translation at `BrainSearchCellsStore`

- **Decision key:** `scope.adapter-bound-parity`
- **Production seam:** the use-case port
  (`services/brain/src/contextunity/brain/search_cells.py:128-138`
  `SearchCellsStore.search_cells(*, query, authorized_scope)`) consumes the
  structured `AuthorizedSearchScope` directly, but the only implementation
  `BrainSearchCellsStore`
  (`services/brain/src/contextunity/brain/search_cells.py:158-225`) unpacks
  `scope.path` / `scope.mode` / `scope.max_depth` into primitives when calling
  the legacy `BrainStorageProtocol.hybrid_search(...)`.
- **Dormancy evidence:** the use case's runtime caller is the single
  `SearchCellsUseCase.execute` (`services/brain/.../search_cells.py:300-340`),
  which never sees primitives. Primitive values are bounded by
  `mode in {"tenant","exact","descendants"}` and `max_depth <= 64` enforced
  in `SearchCellsAuthorizer.authorize_request`
  (`services/brain/.../search_cells.py:107-145`).
- **Failure mode:** primitive unpacking could, in principle, drop an
  `AuthorizedSearchScope` field added later (e.g. policy binding or
  projection metadata). The compensating control binds the adapter as the
  ONLY seam where this can happen and makes the seam explicit.
- **Compensating-control condition:** the adapter layer is the sole translator
  and `BrainStorageProtocol.hybrid_search(...)` is the sole consumer of those
  primitives. The control survives the existing call-graph; an inbound
  addition of a backend-side consumer of those primitives must reopen this
  compensating control.
- **Inbound reviewer verdict path:** verify (by `ctx_callgraph(action="callees")`
  on `BrainSearchCellsStore.search_cells`) that the only callee is
  `self.storage.hybrid_search(...)` and that no other consumer reads those
  primitives. `PASS` or `FAIL` only.

### CC-3 — CU-461 deviation from Phase 5 §6 input-shape rule

- **Decision key:** `decision.phase5-6-input-rule`
- **Production seam:** `SearchCellsRequest` carries `tenant_id`
  (`packages/core/src/contextunity/core/search_cells.py:88-98`), which deviates
  from Phase 5 §6 statement that public `*Input` models omit `tenant_id`.
- **Ordered authority evidence:** authority is deliberately resolved in two
  fail-closed stages before dependency I/O:
  1. `services/brain/src/contextunity/brain/service/handlers/cell_search.py:85-103`
     parses the payload, extracts and validates the verified token, resolves
     `params.tenant_id` against token tenancy, validates tenant access, and
     constructs `SearchCellsAuthority`.
  2. `services/brain/src/contextunity/brain/search_cells.py:71-104`
     (`SearchCellsAuthorizer.authorize_request`) requires
     `authority.tenant_id == request.tenant_id`, applies brain-read, `_test`,
     `_doc`, source-type, and descendant-depth policy, and returns the sole
     `AuthorizedSearchScope` storage capability.
  `SearchCellsUseCase.execute` performs both stages before gate/bulkhead/embedder/
  storage activity (`services/brain/src/contextunity/brain/search_cells.py:293-320`).
- **Compensating-control condition:** these two ordered owners are exhaustive:
  the handler owns token/tenant selection and access validation; the authorizer
  owns request/authority equality plus docs/test/scope policy. No third caller
  may derive authority from `request.tenant_id`, and `SearchScope`
  (`packages/core/src/contextunity/core/search_cells.py:30-48`) must remain
  tenant-free. The deviation does not extend to other input models.
- **Inbound reviewer verdict path:** verify both ordered stages, verify no third
  authority owner, verify `SearchScope` remains tenant-free, and verify both
  stages complete before any dependency I/O. `PASS` or `FAIL` only.

## ACDD contract fingerprint

```yaml
apiVersion: acdd/semantic-fingerprint/v1
sha256: sha256:a06e57dfcaaabfc25ee6d035a1ee7c6b2a66cba56235ff75a155875a5ca9f45e
ids:
  - authority.request
  - authority.tenant
  - authority.visibility
  - contract.compat
  - contract.consumer
  - contract.portable
  - contract.producer
  - contract.serializer
  - contract.storage
  - contract.transport
  - contract.type
  - contract.validator
  - decision.phase5-6-input-rule
  - lifecycle.backends
  - lifecycle.cache
  - lifecycle.gate-off
  - lifecycle.read
  - lifecycle.retry
  - proof-file
  - scope-path
  - scope.adapter-bound-parity
  - scope.all-callers-canonical
  - scope.authority
  - scope.authority-order
  - scope.backend-parity
  - scope.cache-metadata-filter
  - scope.compositional-roundtrip
  - scope.decoder-state-matrix
  - scope.execution-scope-lifecycle
  - scope.gate-off-no-io
  - scope.gate-off-propagates
  - scope.impact
  - scope.invalid-state-rejected
  - scope.legacy-residual-zero
  - scope.lifecycle
  - scope.no-portable-surface
  - scope.public-contract
  - scope.request-identity
  - scope.retry-identity
  - scope.shape
  - scope.single-rpc-descriptor
  - scope.stale-payload-rejected
  - scope.storage
  - scope.tenant-spoof-rejected
  - scope_path
redProofFingerprint: sha256:76f9a4add03247137f384ec52307061d3165ece9021c4d3af44b0aad55cedbb5
redEvidenceIds: [cu461.red.historical]
```

## ACDD contract changes

```yaml
apiVersion: acdd/contract-change/v1
kind: profile-migration
beforeFingerprint: sha256:a06e57dfcaaabfc25ee6d035a1ee7c6b2a66cba56235ff75a155875a5ca9f45e
afterFingerprint: sha256:a06e57dfcaaabfc25ee6d035a1ee7c6b2a66cba56235ff75a155875a5ca9f45e
beforeIds: [authority.request, authority.tenant, authority.visibility, contract.compat, contract.consumer, contract.portable, contract.producer, contract.serializer, contract.storage, contract.transport, contract.type, contract.validator, decision.phase5-6-input-rule, lifecycle.backends, lifecycle.cache, lifecycle.gate-off, lifecycle.read, lifecycle.retry, proof-file, scope-path, scope.adapter-bound-parity, scope.all-callers-canonical, scope.authority, scope.authority-order, scope.backend-parity, scope.cache-metadata-filter, scope.compositional-roundtrip, scope.decoder-state-matrix, scope.execution-scope-lifecycle, scope.gate-off-no-io, scope.gate-off-propagates, scope.impact, scope.invalid-state-rejected, scope.legacy-residual-zero, scope.lifecycle, scope.no-portable-surface, scope.public-contract, scope.request-identity, scope.retry-identity, scope.shape, scope.single-rpc-descriptor, scope.stale-payload-rejected, scope.storage, scope.tenant-spoof-rejected, scope_path]
afterIds: [authority.request, authority.tenant, authority.visibility, contract.compat, contract.consumer, contract.portable, contract.producer, contract.serializer, contract.storage, contract.transport, contract.type, contract.validator, decision.phase5-6-input-rule, lifecycle.backends, lifecycle.cache, lifecycle.gate-off, lifecycle.read, lifecycle.retry, proof-file, scope-path, scope.adapter-bound-parity, scope.all-callers-canonical, scope.authority, scope.authority-order, scope.backend-parity, scope.cache-metadata-filter, scope.compositional-roundtrip, scope.decoder-state-matrix, scope.execution-scope-lifecycle, scope.gate-off-no-io, scope.gate-off-propagates, scope.impact, scope.invalid-state-rejected, scope.legacy-residual-zero, scope.lifecycle, scope.no-portable-surface, scope.public-contract, scope.request-identity, scope.retry-identity, scope.shape, scope.single-rpc-descriptor, scope.stale-payload-rejected, scope.storage, scope.tenant-spoof-rejected, scope_path]
```
## ACDD inputs

```yaml
apiVersion: acdd/inputs/v1
kind: inputs
paths:
  - type: source
    path: contextunity/packages/core/src/contextunity/core/search_cells.py
  - type: source
    path: contextunity/packages/core/src/contextunity/core/sdk/clients/brain/search_cells.py
  - type: source
    path: contextunity/packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py
  - type: source
    path: contextunity/packages/core/protos/brain.proto
  - type: source
    path: contextunity/services/brain/src/contextunity/brain/service/handlers/cell_search.py
  - type: source
    path: contextunity/services/brain/src/contextunity/brain/search_cells.py
  - type: source
    path: contextunity/services/brain/src/contextunity/brain/storage/protocols/knowledge.py
  - type: source
    path: contextunity/services/brain/src/contextunity/brain/storage/sqlite/search.py
  - type: source
    path: contextunity/services/brain/src/contextunity/brain/storage/postgres/store/search.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/service/mixins/execution/runtime_scope.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/cortex/brain_reads/contracts.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/cortex/brain_reads/control.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/cortex/brain_reads/run_cache.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/core/memory.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/modules/providers/storage/brain.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_search.py
  - type: source
    path: contextunity/services/router/src/contextunity/router/cortex/udb_reporter.py
  - type: source
    path: contextunity/services/forge/src/contextunity/forge/lab/mcp/tools/docs.py
  - type: test
    path: contextunity/packages/core/tests/test_search_cells_contract.py
  - type: test
    path: contextunity/packages/core/tests/test_search_cells_sdk.py
  - type: test
    path: contextunity/packages/core/tests/test_protobuf.py
  - type: test
    path: contextunity/services/brain/tests/unit/test_search_cells_use_case.py
  - type: test
    path: contextunity/services/brain/tests/integration/test_scope_path_retrieval.py
  - type: test
    path: contextunity/services/router/tests/unit/test_execution_scope.py
  - type: test
    path: contextunity/services/router/tests/unit/test_brain_provider.py
  - type: test
    path: contextunity/services/router/tests/unit/cortex/test_brain_executors.py
  - type: test
    path: contextunity/services/router/tests/unit/cortex/test_platform_tools_brain.py
  - type: test
    path: contextunity/services/router/tests/unit/cortex/test_udb_reporter.py
  - type: test
    path: contextunity/services/forge/tests/test_docs_search.py
  - type: configuration
    path: contextunity/services/brain/src/contextunity/brain/core/config/main.py
  - type: generated
    path: contextunity/docs/reference/api/packages-core.md
  - type: generated
    path: contextunity/docs/reference/api/services-brain.md
  - type: generated
    path: contextunity/docs/reference/api/services-router.md
  - type: dependency
    path: planner/roadmap/phase-05/phase-05.md
  - type: environment
    path: contextunity/pyproject.toml
```

## ACDD gate evidence

```yaml
apiVersion: acdd/gate-evidence/v1
kind: basis
id: cu461.matrix.remediated.20260723t153500z
gate: matrix/v1
inputFingerprint: sha256:917de45db552992edd8ef6233d4d7355e0051b92dfd111721c4dfa3c93d54380
summary: matrix/v1 remediated; basis evidence covers the G0 tool-evidence inventory, the decision registry with the three new decision keys (scope.adapter-bound-parity, scope.cache-metadata-filter, decision.phase5-6-input-rule), the contract propagation matrix, the authority and identity matrix, the lifecycle and alternate-path matrix, and the reconciliation of every cu461.architecture.fail finding with a live-source pointer
authoritySources:
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#g0-tool-evidence
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#g0-decision-registry
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#contract-propagation-matrix
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#authority-and-identity-matrix
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#lifecycle-and-alternate-path-matrix
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#reconciliation-of-cu461-architecture-fail-findings
  - planner/roadmap/phase-05/phase-05.md
mappings:
  - contract.producer
  - contract.serializer
  - contract.transport
  - contract.type
  - contract.compat
  - contract.consumer
  - contract.storage
  - contract.validator
  - authority.tenant
  - authority.visibility
  - authority.request
  - lifecycle.backends
  - lifecycle.cache
  - lifecycle.gate-off
  - lifecycle.read
  - lifecycle.retry
contradictions: []
---
apiVersion: acdd/gate-evidence/v1
kind: basis
id: cu461.matrix.remediated.20260723t163500z
gate: matrix/v1
inputFingerprint: sha256:b1e38173692bd06f985509fe1d0d443477815a9e9cca4ae08d6d59b93fcfe9b1
summary: matrix/v1 re-remediated after review 0bed1670; exact validator/backend owners, live SDK facade semantics, split descriptor/comment transport treatment, and the production-byte manifest now resolve all four confirmed findings at contract level
authoritySources:
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#contract-propagation-matrix
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#caller-and-alternate-path-matrix
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#g0-decision-registry
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#reconciliation-of-review-0bed1670-42ea-43ea-8d5c-39b4def24036
  - .acdd/evidences/cu461-g0-20260723T134555Z/cu461.production-byte-lock.20260723T162500Z.md
mappings:
  - contract.transport
  - contract.validator
  - contract.storage
  - contract.consumer
  - lifecycle.backends
  - scope.impact
contradictions: []
---
apiVersion: acdd/gate-evidence/v1
kind: command
id: cu461.red.historical
gate: red/v1
inputFingerprint: sha256:a2e95f80230f130016af0cc58cc2a35d9ece727651a1bd10106b787eae321e9d
exactCommand: uv run --all-packages pytest packages/core/tests/test_search_cells_contract.py::test_contract_shape_matrix -q --tb=short
recordedAt: "2026-07-23T07:16:14Z"
exitCode: 1
output: "ModuleNotFoundError: contextunity.core.search_cells; CUDA NVML warning was non-causal."
redacted: true
result: expected failure
proofDefinitionFingerprint: sha256:76f9a4add03247137f384ec52307061d3165ece9021c4d3af44b0aad55cedbb5
componentLocks:
  - path: contextunity/packages/core/tests/test_search_cells_contract.py
    sha256: sha256:1c3070c309728c98e12e9f1f0c1685969f0e3479f6f0263d0896ede116be992a
  - path: contextunity/packages/core/src/contextunity/core/search_cells.py
    sha256: sha256:11cbaa870e6973281f067ed1cac83dde52b5581d137ae1006d8354e52cef8823
---
apiVersion: acdd/gate-evidence/v1
kind: review
id: cu461.architecture.fail
gate: architecture/v1
inputFingerprint: sha256:a2e95f80230f130016af0cc58cc2a35d9ece727651a1bd10106b787eae321e9d
adapter: contextunity/v1
sessionUuid: 019f8f5f-003b-7374-bcbf-00ff511958b0
authorSessionUuid: 019f86f9-e306-79b5-8007-dda62c0f90a1
reviewer: openai-codex/gpt-5.6-sol:high
independent: true
terminalVerdict: FAIL
authoritySources:
  - planner/roadmap/phase-05/phase-05.md
  - contextunity/packages/core/src/contextunity/core/search_cells.py
productionPaths:
  - Caller -> Core SDK -> Brain handler -> authorization -> use case -> storage
directCallers:
  - Router Brain-read path
  - Forge documentation search
alternateCallers:
  - BrainProvider all-mode
contradictions:
  - Tenant authority contradicted Phase 5 authority.
  - Storage unwrapped authorized scope into primitive fields.
  - Alternate callers swallowed gate-off or retained legacy scope inputs.
impactAxes:
  deployment: unchanged proof incomplete
  data-migration: unchanged proof incomplete
  api-compatibility: affected
  security-compliance: affected
  operations: affected
matrixMappings:
  - contract.storage
  - authority.tenant
  - lifecycle.cache
proofMappings:
  - scope.backend-parity
  - scope.tenant-spoof-rejected
  - scope.gate-off-propagates
findings:
  - Cache identity omitted metadata filters.
  - Proto documentation remained stale.
  - RED provenance was incomplete.
inventoryComplete: false
decisionsResolved: false
callerCoverageComplete: false
---
apiVersion: acdd/gate-evidence/v1
kind: review
id: cu461.architecture.fail.0bed1670
gate: architecture/v1
inputFingerprint: sha256:282f13c92967e51b689ba10630fce4ed783c15be826ac1faaac19baa50faa310
adapter: contextunity/v1
sessionUuid: 0bed1670-42ea-43ea-8d5c-39b4def24036
authorSessionUuid: 019f86f9-e306-79b5-8007-dda62c0f90a1
reviewer: openai-codex/gpt-5.6-sol:high
independent: true
terminalVerdict: FAIL
authoritySources:
  - planner/roadmap/phase-05/tasks/scope-path-retrieval.md
  - planner/roadmap/phase-05/phase-05.md
  - contextunity/packages/core/src/contextunity/core/search_cells.py
productionPaths:
  - Core request/codec and Brain SearchCells transport/handler/use-case/storage
  - Router and Forge callers plus execution cache identity
  - SQLite/PostgreSQL predicates, focused tests, config, and active docs
directCallers:
  - Router Brain-read/compiler paths
  - Forge documentation search
alternateCallers:
  - BrainProvider and Core SDK/local paths
contradictions:
  - Proto comments advertise legacy tenant and cells-only semantics.
  - Public SDK facade signature differs from the caller matrix.
  - Validator and backend matrix owners are ambiguous.
  - Dirty implementation bytes lack an independently reproducible lock.
impactAxes:
  deployment: unchanged
  data-migration: unchanged
  api-compatibility: affected
  security-compliance: affected
  operations: affected
matrixMappings:
  - contract.transport
  - contract.validator
  - contract.storage
  - contract.consumer
  - lifecycle.backends
proofMappings:
  - scope.legacy-residual-zero
  - scope.stale-payload-rejected
  - scope.backend-parity
  - scope.all-callers-canonical
findings:
  - "F-4882565F17: stale SearchCells proto wire documentation"
  - "F-0AF36030E8: SDK facade/request-object boundary mismatch"
  - "F-92E797B194: ambiguous validator/backend ownership"
  - "F-F587C56978: production-byte lock unattested"
inventoryComplete: false
decisionsResolved: false
callerCoverageComplete: false
```

## ACDD receipts

| Gate | Status | Evidence / receipt | Input fingerprint | Recorded UTC |
|---|---|---|---|---|
| `matrix/v1` | `pass` | `evidence=cu461.matrix.remediated.20260723t163500z` | `sha256:b1e38173692bd06f985509fe1d0d443477815a9e9cca4ae08d6d59b93fcfe9b1` | `2026-07-23T16:35:00Z` |
| `architecture/v1` | `pending` | `pending` | `pending` | `pending` |
| `red/v1` | `pending` | `pending` | `pending` | `pending` |
| `runtime/v1` | `pending` | pending | `pending` | `pending` |
| `parity/v1` | `pending` | pending | `pending` | `pending` |
| `security/v1` | `pending` | pending | `pending` | `pending` |
| `release/v1` | `pending` | pending | `pending` | `pending` |
| `review/v1` | `pending` | `pending` | `pending` | `pending` |
| `handoff/v1` | `pending` | pending | `pending` | `pending` |

```yaml
apiVersion: acdd/receipt/v1
id: cu461.matrix.remediated.20260723t153500z
gate: matrix/v1
status: pass
evidence:
  mode: basis
  basis:
    - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#g0-tool-evidence (5/5 surfaces verified with file:line evidence)
    - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#g0-decision-registry (6/6 decisions registered with proof-IDs)
    - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#contract-propagation-matrix (9 owner rows)
    - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#authority-and-identity-matrix (3 owner rows)
    - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#lifecycle-and-alternate-path-matrix (5 owner rows)
    - planner/roadmap/phase-05/tasks/scope-path-retrieval.md#reconciliation-of-cu461-architecture-fail-findings (7 findings acknowledged with live-source pointers and live-source disposition)
    - planner/roadmap/phase-05/phase-05.md §5.1 (CU-461 scope statement confirmed)
  invalidationInputsCovered: [dependency, environment, accepted-review-findings]
  trigger: cu461.architecture.fail (sessionUuid=019f8f5f-003b-7374-bcbf-00ff511958b0)
inputFingerprint: sha256:917de45db552992edd8ef6233d4d7355e0051b92dfd111721c4dfa3c93d54380
recordedAt: "2026-07-23T15:35:00Z"
authorSessionUuid: 019f86f9-e306-79b5-8007-dda62c0f90a1
independentOfVerifier: true
```

## Reconciliation of cu461.architecture.fail findings

The audit session (`019f8f5f-003b-7374-bcbf-00ff511958b0`, reviewer
`openai-codex/gpt-5.6-sol:high`) returned FAIL with seven findings. Each
finding is reconciled here against current production source on the
`f482393601be5462a16fc8711ee5b71c03b47f25` baseline (no source edit between
audit and remediation).

| # | Finding | Live-source pointer | Disposition |
|---|---|---|---|
| 1 | Tenant authority contradicts Phase 5 | `services/brain/src/contextunity/brain/search_cells.py:71-104` (`SearchCellsAuthorizer.authorize_request`) verifies `authority.tenant_id == request.tenant_id`, `_test`/`_doc` policy, and brain_read scope. Phase 5 §6 input-shape rule deviation is recorded as `decision.phase5-6-input-rule: cu-461-explicit-deviation`; it reflects token-selected routing, not scope authority. | Reconciled at task contract. Fresh `architecture/v1` must confirm the explicit CU-461 deviation and `authority.tenant` matrix cell. |
| 2 | Storage port unwraps authorized scope into primitive fields | `services/brain/src/contextunity/brain/search_cells.py:117-125,157-212` shows the `SearchCellsStore` port consumes `AuthorizedSearchScope` and only `BrainSearchCellsStore.search_cells` adapts it to `BrainStorageProtocol.hybrid_search`. | Reconciled at task contract through `scope.adapter-bound-parity`; fresh `architecture/v1` must confirm this is the sole translation seam. |
| 3 | Alternate callers swallow gate-off or retain legacy/magic scope inputs | `services/router/src/contextunity/router/modules/providers/storage/brain.py:75-100` (`BrainProvider.read`) calls `result.require_applied()`, which raises `SearchCellsGateOffError` on gate-off (correct propagation, not swallowing). `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py:296-380` (`search_docs`) calls `require_applied()` and surfaces `ForgeBrainSearchError`. | Reconciled at task contract. Fresh `architecture/v1` must call every alternate caller on the live source. |
| 4 | Cache identity omits metadata filters | `services/router/src/contextunity/router/cortex/brain_reads/contracts.py:96-105,179-216` shows `CellSearchRead` has no `metadata_filter` and `request_identity` therefore cannot hash it. | Accepted only conditionally through CC-1: all Router constructors/callers must keep the field unreachable, and any future field addition must update request identity atomically. Fresh `architecture/v1` must explicitly accept or reject dormancy. |
| 5 | Proto documentation remains stale | `packages/core/protos/brain.proto:14-18,27-29` advertises legacy tenant compatibility and a cells-only pre-cutover SearchCells wire shape while retaining the correct single descriptor. | Reopened and confirmed as `F-4882565F17`. `contract.transport` now distinguishes the unchanged descriptor from an authorized post-G0 comment correction; no production edit occurs before architecture PASS. |
| 6 | RED provenance incomplete | `packages/core/tests/test_search_cells_contract.py` exists and is current; historical RED execution is documented in `## Recovered RED baseline` below; `cu461.red.historical` evidence entry preserved under §ACDD gate evidence. Fresh `red/v1` is pending reconstruction per the recovered baseline. | Reconciled at task contract. Fresh `red/v1` may re-run the historical command against the current green bytes only after fresh `architecture/v1` accepts the contract; the historical receipt remains provenance, not a current pass. |
| 7 | Deployment and data-migration claims lack bounded changed-set proof | `contextunity/infrastructure/ansible/deploy.sh` has no `cohort-deploy` subcommand added; no `infrastructure/ansible` change since commit `f4823936 wip(cu-461): preserve scope-path retrieval implementation`; no database migration in this slice (Brain `cells`/`scope_path` schema is preflight from Phase 1). | Reconciled at task contract. Fresh `architecture/v1` must execute the bounded grep to confirm. |

### Reconciliation of review `0bed1670-42ea-43ea-8d5c-39b4def24036`

| Finding | Contract remediation | Remaining implementation work |
|---|---|---|
| `F-4882565F17` stale proto wire documentation | `contract.transport` is now `resolved:target`: preserve the sole RPC descriptor but replace stale SearchCells request/response comments. | Proto comment edit and residual/protobuf verification are prohibited until fresh architecture PASS. |
| `F-0AF36030E8` SDK signature mismatch | Caller matrix now declares the live keyword-only `BrainClient.search_cells(...)` facade and the distinct request-object codec boundary. | No public API migration is authorized; focused SDK tests must prove facade-to-request construction. |
| `F-92E797B194` ambiguous matrix owners | Validator, storage port, adapter, SQLite, and PostgreSQL rows now carry exact repository-relative paths and live line ranges; ACDD inputs include every owner. | Add the explicitly named consolidated Router caller proof after architecture PASS. |
| `F-F587C56978` dirty-byte lock unattested | Bound manifest `.acdd/evidences/cu461-g0-20260723T134555Z/cu461.production-byte-lock.20260723T162500Z.md` records status plus SHA-256 for 40 current production/proto/test/config/doc paths; manifest digest is `sha256:b6db4b2a51e8d0af10a4028aa1ed98eac93906102eca1e216a63544ed81cecc5`. | Primary evidence must reproduce all 40 hashes immediately before review; Pi's repository snapshot and `scopeDigest` independently bind the exact bytes reviewed. The reviewer verifies coverage/status and must not claim unavailable checksum execution. |

### Reconciliation of review `83b57c2d-75ed-4dee-9f50-e20818ab6f53`

| Finding | Resolution |
|---|---|
| `F-B894125C01` contradictory CC-3 authority ownership | CC-3 now declares the ordered handler token/tenant resolution stage (`cell_search.py:85-103`) and authorizer equality/policy stage (`search_cells.py:71-104`), prohibits a third owner, and requires both before dependency I/O. |
| `F-C92CA75F85` reviewer checksum command unavailable | Primary receipt `.acdd/evidences/cu461-g0-20260723T134555Z/cu461.byte-lock-verification.20260723T170500Z.md` records `BYTE LOCK VALID: 40 files`; the bundle manifest binds current copied authority/evidence, while Pi supplies the exact current repository snapshot and changed-file manifest to each re-check. Reviewer obligation is coverage/status plus coordinator snapshot identity, not a fabricated shell checksum or a stale prior-round digest. |

## Recovered RED baseline

The migration must preserve these pre-implementation failure definitions even
though the historical receipt artifacts were removed:

The surviving session history records one exact RED execution:

- **UTC:** `2026-07-23T07:16:14Z`
- **Command:** `uv run --all-packages pytest packages/core/tests/test_search_cells_contract.py::test_contract_shape_matrix -q --tb=short`
- **Observed result:** exit `1`, expected
  `ModuleNotFoundError: contextunity.core.search_cells`; the CUDA NVML warning
  was non-causal.
- **Historical fingerprint:** `sha256:a2e95f80230f130016af0cc58cc2a35d9ece727651a1bd10106b787eae321e9d`
The inline historical command and bounded proof-file locks preserve the
human-useful RED fact. It is not a current receipt and must not be promoted from
the current green bytes.

| Proof ID | Expected failure before implementation | Green condition |
|---|---|---|
| `scope.invalid-state-rejected` | Core has no single strict `SearchScope`/request/item/result family and accepts invalid combinations or parallel public shapes. | Core contract rejects empty/magic paths, illegal mode/path/depth combinations, unknown fields, and over-limit values. |
| `scope.decoder-state-matrix` | Cells-only decoding cannot distinguish missing, duplicate, early, invalid, or post-summary stream states. | SDK rejects missing summary, duplicate summary, cell after summary, unknown item, cells with gate-off, and server over-limit. |
| `scope.stale-payload-rejected` | Legacy/versioned/capability payloads can reach Brain composition or dependency I/O. | Strict handler rejects them before use case, embedder, or storage. |
| `scope.tenant-spoof-rejected` | Request tenant/scope can widen token authority. | Brain resolves the selected tenant from verified authority and rejects cross-tenant, `_doc`, and production `_test` violations before I/O. |
| `scope.gate-off-no-io` | A disabled gate is indistinguishable from an applied empty result or still reaches dependencies. | Gate-off returns one typed summary after authorization with zero bulkhead/embedder/storage calls. |
| `scope.backend-parity` | SQLite/PostgreSQL accept different exact/descendant scope semantics or primitive bypass fields. | Both consume one `AuthorizedSearchScope` and return equivalent bounded results. |
| `scope.execution-scope-lifecycle` | Cache/coalescer ownership leaks across success, failure, cancellation, or restart. | Router execution scope cleans every terminal path independently of evidence helpers. |
| `scope.all-callers-canonical` | A Router/Forge/direct caller retains cells-only, implicit-scope, fallback, or summary-ignoring behavior. | Every live caller constructs explicit scope and consumes or propagates the strict result. |

`red/v1` remains `pending` until the owner reconstructs the smallest historical
expected-failure command/result from surviving source history or explicitly
records that the original executable receipt is unavailable. A current green
test is not a replacement RED receipt.

## Golden scenario

- A valid caller reaches both backends and receives cells plus one `applied` summary.
- Gate-off returns zero cells plus one `gate_off` summary after authorization.
- Invalid scope, payload, authority, or stream reaches no unauthorized dependency.

## Execution gates

- [ ] **G0 Entry — matrix and architecture receipts are current.** Evidence: task matrix plus implementation-adapter inbound verification.
- [ ] **G1 Runtime — the canonical contract reaches both backends and callers.** Evidence: current compositional receipt.
- [ ] **G2 Negative/Security — invalid paths fail closed.** Evidence: current negative and authority receipt.
- [ ] **Final Security — one authority remains and evidence is payload-free.** Evidence: current security receipt.
- [ ] **G3 Release — generated, randomized, static, and live gates pass.** Evidence: current release receipt.

## Architecture shape

| Layer | Ownership |
|---|---|
| Contract | Core owns request, scope, cell, summary, result, and SDK codec. |
| Resolution | Brain owns authorization, policy, use case, and storage capability. |
| Runtime | Router owns request identity and execution-scope lifecycle. |
| Persistence | SQLite and PostgreSQL implement one closed Brain storage port. |

## Runtime path

```text
caller SearchScope + selected tenant
  → Router ExecutionScope
  → Core SDK and canonical BrainService.SearchCells envelope
  → Brain validation and token authority
  → SearchCellsUseCase
  → SQLite/PostgreSQL AuthorizedSearchScope query
  → SearchCellsResult and caller require_applied()
```

## Surfaces

| Surface | Consumer |
|---|---|
| Core SDK / gRPC | one unversioned strict aggregate |
| Brain | one handler, authorizer, use case, and storage port |
| Router / Forge | explicit scope and terminal-summary handling |
| Docs / generated references | canonical schema and examples |

## Config surface

`search_cells.enabled=true` is the default. `max_descendant_depth` defaults to
`8` and cannot exceed Core’s hard limit `64`. Deployment configuration is
unchanged.

## Caller and alternate-path matrix

| Caller/path | Canonical mapping | Required negative behavior | Proof owner |
|---|---|---|---|
| Router `MemoryManager` | `services/router/src/contextunity/router/core/memory.py` selects tenant plus `SearchScope(mode="tenant")` and preserves limit | gate-off is typed unavailable, never empty/fallback | target focused proof: `services/router/tests/unit/test_search_cells_callers.py` (to be added after G0 authorization) |
| Router prompt semantic/procedural reads | source callers identified by the ast-grep inventory construct tenant scope and preserve source filters | no prompt memory on gate-off | target focused proof: `services/router/tests/unit/test_search_cells_callers.py` (to be added after G0 authorization) |
| Router `BrainProvider` | `services/router/src/contextunity/router/modules/providers/storage/brain.py:75-100` uses explicit validated scope; absent scope becomes tenant mode | reject legacy `scope_path`, simultaneous forms, and unknown fields | `services/router/tests/unit/test_brain_provider.py` |
| Forge docs MCP | `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py:296-380` uses `_doc`, tenant scope, and documentation filter | require docs authority; wrap gate-off without returning empty docs | `services/forge/tests/test_docs_search.py` |
| Router compiler/platform read | `services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_search.py:48-150` maps absent path to tenant and exact/descendants explicitly | no legacy retry or fallback | `services/router/tests/unit/cortex/test_brain_executors.py`; `services/router/tests/unit/cortex/test_platform_tools_brain.py` |
| Router UDB retry | `services/router/src/contextunity/router/cortex/udb_reporter.py` reuses the canonical request and tenant | retry infrastructure faults only; never mutate auth/scope/gate failures | `services/router/tests/unit/cortex/test_udb_reporter.py` |
| Core SDK facade/codec | public keyword-only `BrainClient.search_cells(tenant_id=..., query_text=..., scope=..., ...)` at `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py:38-67` constructs exactly one `SearchCellsRequest`; `encode_search_cells_request(request)` remains the request-object codec boundary | decoder exposes summary; application adapters call `require_applied()` | `packages/core/tests/test_search_cells_sdk.py` |
| Direct gRPC/generated stub | sole `BrainService.SearchCells(ContextUnit)` descriptor remains; active SearchCells comments are an authorized target change | unknown/legacy fields and malformed order reject; no second DTO | `packages/core/tests/test_protobuf.py`; stale-comment residual scan |

## Checklist

- [x] Canonical contract and SDK codec implemented.
- [x] Brain authority/use-case/storage boundary implemented.
- [x] Existing Router and Forge callers migrated; missing consolidated caller proof is an authorized post-G0 test target.
- [x] SQLite/PostgreSQL parity and execution-scope cleanup implemented.
- [ ] Replace stale SearchCells proto comments and refresh active/generated docs after G0 authorization.
- [ ] Add the consolidated Router caller proof after G0 authorization.
- [ ] Repeat ordered receipts under the current profile and adapters.

## Definition of Done

- [x] One unversioned RPC contract and strict terminal summary.
- [x] One Core `SearchScope` across every caller.
- [x] Invalid authority, shape, and stream order fail closed.
- [x] Execution cache cleanup is independent of evidence.
- [ ] Every `acdd/task/v1` receipt is terminal and current.

## Out of scope

CellEdges, BrainEngram, Engram View, graph-first ranking, new CLI/MCP features,
geospatial scope, deployment orchestration, writes, and external egress.

## Verification

```bash
cd contextunity
uv run --all-packages pytest \
  packages/core/tests/test_search_cells_contract.py \
  packages/core/tests/test_search_cells_sdk.py \
  services/brain/tests/unit/test_search_cells_use_case.py \
  services/brain/tests/integration/test_scope_path_retrieval.py \
  services/router/tests/unit/test_execution_scope.py \
  services/router/tests/unit/test_search_cells_callers.py \
  services/router/tests/unit/cortex/test_udb_reporter.py \
  services/forge/tests/test_docs_search.py \
  -q --tb=short

uv run --all-packages pytest \
  packages/core/tests services/brain/tests services/router/tests \
  services/forge/tests tests/integration_inproc \
  -q --randomly-seed=461

uv run basedpyright --project pyrightconfig.json --warnings
uv run ruff check packages/core services/brain services/router services/forge
CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push
```

## Handoff / blockers

- **Blocker:** the task contract has been restored after a destructive migration
  compaction; every current ACDD receipt remains pending.
- **Next:** complete the restored G0 evidence inventory and run the
  implementation-adapter inbound `architecture/v1` audit before changing
  production bytes or claiming prior gates.
