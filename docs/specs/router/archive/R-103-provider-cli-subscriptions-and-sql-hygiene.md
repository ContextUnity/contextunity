---
id: R-103
title: Provider CLI Subscription Virtualization, Invocation Gateway Split, and SQL Hygiene
spec: contract
doc_type: contract
status: completed
services:
- router
release: '0.6'
depends_on: []
guidance:
  hitl: pro
owners:
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/src/contextunity/router/modules/models/gateway_transport.py
- services/router/src/contextunity/router/modules/models/types.py
- services/router/src/contextunity/router/modules/models/base.py
- services/router/src/contextunity/router/modules/models/registry/
- services/router/src/contextunity/router/modules/models/llm/
- services/router/src/contextunity/router/modules/models/budget.py
- services/router/src/contextunity/router/modules/models/langchain_gateway.py
- services/router/src/contextunity/router/modules/models/model_io_capture.py
- services/router/src/contextunity/router/core/config/models.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py
- services/router/tests/models/
- services/router/tests/unit/_factories/
- services/router/tests/unit/models/test_budget.py
- services/router/tests/unit/models/test_retry_executor.py
- services/router/tests/unit/cortex/test_sql_validation.py
invariants:
- 'INV-OPERATOR-LOCAL-ONLY: CLI subscription adapters (claude, codex, gemini) execute strictly in operator-local single-user loopback mode and fail closed in shared server, multi-tenant, or scheduled Worker deployments.'
- 'INV-SUBSCRIPTION-ACCOUNTING: Subscription-backed executions record billing_mode=''subscription'' with token counts preserved and cost_micros=None (never $0.00), bypassing Level 3 monetary preflight while enforcing Level 1 token and context limits.'
- 'INV-STREAM-NORMALIZATION: Subprocess stdout streams normalize into canonical AsyncIterator[ModelStreamEvent] with ModelQuotaExhaustedError failover to configured pool candidates and zero raw credential ingestion.'
- 'INV-SQL-READONLY-DEFENSE: validate_sql_syntax rejects mutating DDL/DML keywords (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE, CREATE, GRANT, REVOKE) and oversized queries before database execution.'
acceptance_criteria:
- 'AC-1: GIVEN the 1,573-LOC invocation_gateway.py monolith WHEN transport dispatch is extracted along cohesive domain seams THEN invocation_gateway.py drops below 900 prod LOC with zero accounting or stream regression across services/router/tests/models/.'
- 'AC-2: GIVEN local developer mode with C0 router.yml models.cli_subscriptions.enabled=true (default false) WHEN ModelRegistry resolves a supported provider model THEN the CLI adapter streams normalized ModelStreamEvent items with billing_mode=''subscription'', cost_micros=None, and fails over to API candidates on ModelQuotaExhaustedError; GIVEN shared server, multi-tenant, or scheduled Worker deployment mode THEN resolution fails closed without spawning subprocesses.'
- 'AC-3: GIVEN an LLM-generated SQL string containing mutating DDL/DML keywords or exceeding the configured query length cap WHEN validate_sql_syntax runs THEN validation rejects it while valid SELECT/WITH CTE analytical queries pass, and sql_visualizer bounds rows before serialization with explicit truncation metadata instead of slicing serialized JSON (AUD-002 U2-097; 0 hits on ARCH-JSON-NO-SERIALIZED-SLICE in sql_visualizer.py).'
- 'AC-4: GIVEN repeated Router model/budget/retry fakes and scenarios in services/router/tests/unit/models/ (test_budget.py, test_retry_executor.py) WHEN consolidated onto typed services/router/tests/unit/_factories/ and @pytest.mark.parametrize matrices THEN all model unit suites pass with zero lost edge cases (folded from retired P-307).'
required_skills:
- acdd
- contract-planning
- test-suite-rules
- code-quality
closure:
  status: completed
  closed_at: 2026-12-31T21:14:31.542Z
  target_base: main
  target_base_commit: 1841b19b712c10a88ba42bce925bdcc6e9d03112
  task_receipts:
    invocation-gateway-transport-decomposition:
      run_id: R-103-20261231161453-1397359-1
      node_cursor: root:invocation-gateway-transport-decomposition.deliver
      gate_id: deliver
      worker_id: deliver-r103-gateway
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 6af41e12867c7415d2378765edf9c50fac37f2bb
      committed_oid: 66049d8733c94965d8c7d425571011cc27cb8af2
      accepted_at: 2026-12-31T17:16:01.444Z
      need_proofs:
        invocation-gateway-transport-decomposition.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 190/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=3d224bd94abc85ff8e53096c389e8e98a002d5b4;candidate=6af41e12867c7415d2378765edf9c50fac37f2bb;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (14 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.file_growth] services/router/src/contextunity/router/modules/models/gateway_transport.py:674 — production lines new file -> 674 (limit 600)'
            - '[edit_pulse.new_file] services/router/src/contextunity/router/modules/models/gateway_transport.py:1 — new file absent at the baseline'
            - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:151 — new public callable `is_fail_closed_observer`'
            - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:156 — new public callable `notify_started`'
            - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:170 — new public callable `notify_succeeded`'
            - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:184 — new public callable `notify_failed`'
            - |-
              [xray.reuse_hint] services/router/src/contextunity/router/modules/models/invocation_gateway.py:766: cross-package reuse_hint (45% similar): 'stream_attempt' resembles 'stream_agent' at packages/core/src/contextunity/core/sdk/client.py:498 (3 inbound callers) — `async def stream_agent(
                      self,
                      graph_name: str,
                      payload: ContextUnitPayload | None = None,
                      metadata: JsonDict | None = None,
                  ) -> AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]]:`
            - |-
              [xray.reuse_hint] services/router/src/contextunity/router/modules/models/invocation_gateway.py:807: cross-package reuse_hint (45% similar): 'stream' resembles 'stream_agent' at packages/core/src/contextunity/core/sdk/client.py:498 (3 inbound callers) — `async def stream_agent(
                      self,
                      graph_name: str,
                      payload: ContextUnitPayload | None = None,
                      metadata: JsonDict | None = None,
                  ) -> AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]]:`
            - '[xray.cochange] untouched sibling ''services/router/tests/models/test_base_classifier.py'' relates to ''services/router/tests/models/test_invocation_gateway.py'' (22 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/tests/unit/models/test_budget.py'' relates to ''services/router/tests/models/test_invocation_gateway.py'' (19 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/tests/models/test_invocation_fallback_gateway.py'' relates to ''services/router/tests/models/test_invocation_gateway.py'' (15 shared commits/callees)'
            execution_digest_salt: index_generation=966b9abd174b5cb30ac2f18820f944564dca3a458dcc72524999b008bade67aa;live_files_digest=34f8f3ecf7ac88291c2672d14bd63c73f7f9938264eab6352c98c1d157649144
      rollup:
        verified_invariants:
          applicable:
          - INV-STREAM-NORMALIZATION
          verified: []
    provider-cli-subscription-adapters:
      run_id: R-103-20261231161453-1397359-1
      node_cursor: root:provider-cli-subscription-adapters.deliver
      gate_id: deliver
      worker_id: deliver-r103-cli
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 300b26b97450c5f3a92394304c07524992b4a14f
      committed_oid: 6fa193f00887d7386fc27c6d354d06f3c97eff85
      accepted_at: 2026-12-31T18:41:35.543Z
      rollup:
        verified_invariants:
          applicable:
          - INV-OPERATOR-LOCAL-ONLY
          - INV-SUBSCRIPTION-ACCOUNTING
          - INV-STREAM-NORMALIZATION
          verified: []
    router-models-unit-factories-and-matrices:
      run_id: R-103-20261231161453-1397359-1
      node_cursor: root:router-models-unit-factories-and-matrices.deliver
      gate_id: deliver
      worker_id: deliver-r103-factories
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 06aa553099018c190327c4133718299e141b73e2
      committed_oid: ad8412bfaef56fc0f9c0cb680e79ea8af03aa95f
      accepted_at: 2026-12-31T19:25:40.171Z
      rollup:
        verified_invariants:
          applicable:
          - INV-STREAM-NORMALIZATION
          verified: []
    sql-readonly-defense-hardening:
      run_id: R-103-20261231161453-1397359-1
      node_cursor: root:sql-readonly-defense-hardening.deliver
      gate_id: deliver
      worker_id: deliver-r103-sql
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 57d09158aaedb5ca57e9b731c3b305a3d7f3bf8b
      committed_oid: 451c5c9925bb0d03b1e37e9e02b42e0426c85bfe
      accepted_at: 2026-12-31T17:10:13.463Z
      need_proofs:
        sql-readonly-defense-hardening.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 92/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=724d3a6befb0665226400225574fba69a2d5a40a;candidate=57d09158aaedb5ca57e9b731c3b305a3d7f3bf8b;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (12 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py:360 — new public callable `fit_rows_to_budget`'
            - '[xray.reuse_hint] services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py:92: reuse_hint (51% similar): ''is_debug'' resembles ''get_router_fault_spool'' at services/router/src/contextunity/router/cortex/fault_spool.py:50 (16 inbound callers) — `def get_router_fault_spool() -> FaultSpool:`'
            - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql_verifier.py'' relates to ''services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py'' (8 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql_planner.py'' relates to ''services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py'' (6 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/cortex/config_resolution.py'' relates to ''services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py'' (6 shared commits/callees)'
            execution_digest_salt: index_generation=c9ee11b6455dbcd0252a7c8b983fb6c434ac2b7ba8eb90157dbac63499c62c0c;live_files_digest=16ae6d9a022fa3e3f32fff1052cbc6430326a04e4cbc14759099c8c5cee5435c
      rollup:
        verified_invariants:
          applicable:
          - INV-SQL-READONLY-DEFENSE
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-STREAM-NORMALIZATION
      - INV-OPERATOR-LOCAL-ONLY
      - INV-SUBSCRIPTION-ACCOUNTING
      - INV-SQL-READONLY-DEFENSE
      verified: []
    decisions:
    - |-
      R-103 Architectural Blueprint Decisions (wave0-r103):

      1. Task 1 (invocation-gateway-transport-decomposition, Wave 0, max_net_loc=380):
         - Extract cohesive single-attempt transport, budget reservation/settlement, and fail-closed observer dispatch lifecycle from invocation_gateway.py (1,573 prod LOC -> <=900 prod LOC) into lower-layer gateway_transport.py (unidirectional DAG: invocation_gateway -> gateway_transport -> base/budget/types/streaming/pricing; zero cycles).
         - Eliminate the 43-line duplicated attempt lifecycle across _generate_attempt, _classify_attempt, stream_attempt, and invoke_tool_bound plus the 3 duplicated observer notification helpers between CompositeModelInvocationObserver and ModelInvocationGateway. Preserve 100% of public signatures and __all__ exports across all 131 inbound callers.

      2. Task 2 (provider-cli-subscription-adapters, Wave 1, depends_on=Task 1, max_net_loc=460, 2 subtasks):
         - C0 config only: add frozen extra='forbid' CliSubscriptionsSettings (default enabled=False) under ModelsConfig.cli_subscriptions in router/core/config/models.py. Zero edits to contextunity.project.yaml / packages/core/manifest/.
         - Single-owner fail-closed posture guard (INV-OPERATOR-LOCAL-ONLY): require cli_subscriptions.enabled=True, resolve_auth_runtime_posture(...).is_local (local_mode=True), loopback Router bind host (127.0.0.1/localhost/::1), single-user/non-multi-tenant posture (len(router.tenants) <= 1 and no explicit tenant Shield secret binding), and non-Worker deployment before constructing or spawning any subprocess. Raise SecurityError/ConfigurationError fail-closed without spawning.
         - Subprocess adapters under modules/models/llm/cli/ (claude-cli/*, codex-cli/*, gemini-cli/*): BaseLLM implementations using asyncio.create_subprocess_exec (never shell=True/os.system), sanitized minimal env with zero raw API-key/secret ingestion, core.parsing.json_loads stream parsing into canonical ModelStreamEvent (TextDeltaEvent, FinalTextEvent, UsageEvent), cancellation-safe terminate->kill->wait reaping, and quota-exhaustion mapping to ModelQuotaExhaustedError (reusing existing ModelPoolExecutor._execute_fallback failover at pool_executor.py:285-287 without touching pool_executor.py).
         - Accounting (INV-SUBSCRIPTION-ACCOUNTING): add BillingMode = Literal['api', 'subscription'] to types.py; UsageStats.billing_mode defaults to 'api', forbids non-None cost fields when 'subscription', and short-circuits UsageStats.estimate_cost() when 'subscription' (protecting ModelStream._record in streaming.py without touching streaming.py). Subscription models bypass Level 3 monetary preflight while enforcing Level 1 token/context bounds in gateway_transport/invocation_gateway.
         - [COORDINATION / SCOPE NOTICE @coordinator]: Making SafeModelTelemetryRecord.cost_micros int | None (matching INV-SUBSCRIPTION-ACCOUNTING 'cost_micros=None, never $0.00' on gateway telemetry) affects two static callers outside R-103 owners: services/router/src/contextunity/router/modules/models/langchain_gateway.py:100,116 and services/router/src/contextunity/router/modules/models/model_io_capture.py:338 (verified zero overlap with active wave0-p001 / wave0-p309). Recommend admitting those 2 files into R-103 owners + Task 2 scope before Task 2 build so basedpyright --warnings passes with zero type errors and zero $0.00 fabrication.

      3. Task 3 (sql-readonly-defense-hardening, Wave 0, max_net_loc=220):
         - Harden helpers/sql.py:validate_sql_syntax(sql, *, max_length=DEFAULT_MAX_SQL_LENGTH) with fail-closed length cap, comment/literal lexical stripping, and case-insensitive word-boundary DDL/DML blocklist (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE, CREATE, GRANT, REVOKE) while preserving valid SELECT/WITH CTE queries and backward-compatible 1-arg signature.
         - Close AUD-002 U2-097 completely: replace serialized JSON slicing in helpers/sql.py:326 and sql_visualizer.py:236 with pre-serialization row/payload bounding emitting valid JSON + explicit truncated/total_rows metadata, and attach explicit truncated/total_rows metadata on table components at sql_visualizer.py:275,373,432 (0 hits on ARCH-JSON-NO-SERIALIZED-SLICE). Add focused matrix tests in services/router/tests/unit/cortex/test_sql_validation.py.

      4. Task 4 (router-models-unit-factories-and-matrices, Wave 2, depends_on=Task 2, max_net_loc=320):
         - Per ADR-0025, extract typed zero-Any/zero-cast shared fakes/builders (>=2 test module callers) into services/router/tests/unit/_factories/ and consolidate test_budget.py (1,323 LOC -> <=950 LOC, 6 -> 0 duplicate warnings) and test_retry_executor.py (859 LOC -> <=650 LOC) onto @pytest.mark.parametrize matrices with zero lost edge cases and zero weakened assertions.

      5. AUD-002 Audit Disposition:
         - Adopted: U2-097 (active, owner_spec=R-103 -> Task 3); U2-104 partial first split (invocation_gateway.py 1,573 -> <900 LOC -> Task 1; <600 LOC remains P-304).
         - Untouched (other owners): U2-105 (R-104), U2-109 (P-304).
         - Kept in backlog (out-of-scope cross-service sweeps, zero new violations in R-103): U2-070, U2-073, U2-082.
    - '{"approved_max_net_loc": 560, "reason": "Audited diff for #282: +503 prod net LOC (+43 over 460) consists of cohesive 2-module llm/cli/ split (transport.py 179L + adapters.py 249L) plus +74 net LOC across 9 admitted files with zero shadow logic, invocation_gateway.py at 895L <= 900, 330 tests and 44/44 mutations passing. Approved 560 for review-fix headroom."}'
    - '{"approved_max_net_loc": 620, "reason": "Raising budget headroom 560 -> 620 to cleanly remediate #295 (atomic process-group/lifetime cleanup boundary without post-reap PGID race + lazy per-candidate API pricing check so unpriced API fallback does not block eligible subscription primary) without compressing code or exceeding invocation_gateway.py 900-LOC cap."}'
    - 'Coordinator dispositions for integration_review #312: (1) Item 1 (RunRecorder/TraceUsageWire integer cost_micros): confirmed packages/core/sdk/types.py (TraceUsageWire.cost_micros: int) and router/modules/observability/{run_evidence,run_recorder,external_telemetry}.py (NormalizedUsage.cost_micros: int, ExternalSpan sum invariant, run_evidence.py owned by parallel wave0-p001) are outside R-103 owners. Approved preserving billing_mode=''subscription'' + cost_micros=None across all R-103 surfaces (UsageStats, SafeModelTelemetryRecord, LangChainGateway, BudgetManager), translating None->0 strictly at the integer-only RunRecorder.record_model_end wire boundary, documenting this boundary in docs/architecture/router-architecture.md, and deferring TraceUsageWire/NormalizedUsage billing_mode + optional cost_micros schema migration to a Core+Observability follow-up. (2) Item 2 (helpers/sql.py): fix SQL identifier boundaries to (?<![A-Za-z0-9_$]) / (?![A-Za-z0-9_$]) and add batch CTE test in test_sql_validation.py. (3) Item 3 (Task 4 LOC targets): explicitly waive the <=950/<=650 blueprint LOC targets because ACDD''s error-level syntax.weakened_assertion forbids removing existing test function names (AC-4 satisfied at -121 net LOC with >=2-caller Any/cast-free _factories/models.py and zero lost assertions); require polish to clear the remaining block-duplicate warning at test_budget.py:616. (4) Item 4 (router-architecture.md): fix Gemini system policy description to match transport.py:63 (no system .toml policy file and no unexpected error inspecting the path).'
    deferred_findings:
    - 'Deferred from R-103 #312 Item 1: extend canonical Core+Observability trace wire schema (TraceUsageWire, NormalizedUsage, ExternalSpan, RunRecorder.record_model_end) with explicit billing_mode and optional cost_micros: int | None so per-attempt persisted trace evidence distinguishes unpriced subscription attempts from bash.00 API attempts without breaking sum(span.cost_micros) == total_cost_micros.'
  metrics_summary:
    decisions_count: 4
    deferred_findings_count: 1
    failed_traces: 3
    passed_traces: 24
    schema_version: 1
    task_receipts_count: 4
    tasks_cancelled: 0
    tasks_completed: 4
    tasks_total: 4
    total_claims: 37
    total_review_cycles: 7
    total_traces: 29
---

# Provider CLI Subscription Virtualization, Invocation Gateway Split, and SQL Hygiene

## Outcome and Purpose

Enable operator-local execution against personal/enterprise CLI subscriptions (`claude`, `codex`, `gemini` CLI) without polluting shared project manifests (`contextunity.project.yaml`), decompose transport dispatch cleanly out of the 1,573-LOC `invocation_gateway.py` monolith before layering new adapters on top of it, and close the remaining defense-in-depth gap in the live `validate_sql_syntax()` (`cortex/compiler/platform_tools/helpers/sql.py`, called by `sql_validate.py`, `sql_verifier.py`, and `sql_visualizer.py`). The separate dead `modules/tools/sql.py` tool module (audit `R13`) is deleted by [R-104](../R-104-router-runtime-hardening.md), not hardened here.

## Quantified Baseline and Target

- `services/router/src/contextunity/router/modules/models/invocation_gateway.py`: **`1,573` LOC -> `<= 900` prod LOC** after extracting transport dispatch into `gateway_transport.py` (behavior-preserving split in Task 1 before feature work in Task 2).
- Supported operator-local CLI subscription adapters (`claude`, `codex`, `gemini`): **`0` -> `3` normalized adapters**, gated fail-closed behind C0 `models.cli_subscriptions.enabled=true` (default `false`) and loopback-only posture.
- `helpers/sql.py` (`346` LOC, `validate_sql_syntax` at line `239`): **`0` DDL/DML blocklist / length-cap guards -> full word-boundary DDL/DML blocklist (`DROP`, `TRUNCATE`, `ALTER`, `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `GRANT`, `REVOKE`) + configurable max length cap**.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Split monolith before feature edits | Per `docs/specs/AGENTS.md` rule 3, `invocation-gateway-transport-decomposition` lands as a pure structural refactor before `provider-cli-subscription-adapters` adds CLI transports, keeping each task under `500` net LOC. |
| Operator-local fail-closed boundary | CLI subscription transports are configured strictly in C0 `router.yml` (never in shared `contextunity.project.yaml`) and fail closed in multi-tenant, shared server, or Worker contexts. |
| Narrowed owners | `owners:` lists exact model/SQL paths rather than the entire `modules/models/` directory to prevent false overlaps with sibling specs. |

---

## Tasks in this specification

### task: invocation-gateway-transport-decomposition

```yaml
task_ref: invocation-gateway-transport-decomposition
target: Extract transport dispatch helpers from the 1,573-LOC invocation_gateway.py monolith into gateway_transport.py while preserving existing accounting, streaming, and pool behavior
scope:
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/src/contextunity/router/modules/models/gateway_transport.py
- services/router/tests/models/test_invocation_gateway.py
tags:
- default
invariants:
- INV-STREAM-NORMALIZATION
acceptance_criteria:
- GIVEN the extracted transport dispatch seam in gateway_transport.py WHEN services/router/tests/models/test_invocation_gateway.py runs THEN all accounting, fallback, and streaming behaviors remain identical and invocation_gateway.py drops below 900 prod LOC.
contract_revision: 1
status: completed
receipt:
  run_id: R-103-20261231161453-1397359-1
  node_cursor: root:invocation-gateway-transport-decomposition.deliver
  gate_id: deliver
  worker_id: deliver-r103-gateway
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 6af41e12867c7415d2378765edf9c50fac37f2bb
  committed_oid: 66049d8733c94965d8c7d425571011cc27cb8af2
  accepted_at: 2026-12-31T17:16:01.444Z
  need_proofs:
    invocation-gateway-transport-decomposition.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 190/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=3d224bd94abc85ff8e53096c389e8e98a002d5b4;candidate=6af41e12867c7415d2378765edf9c50fac37f2bb;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (14 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.file_growth] services/router/src/contextunity/router/modules/models/gateway_transport.py:674 — production lines new file -> 674 (limit 600)'
        - '[edit_pulse.new_file] services/router/src/contextunity/router/modules/models/gateway_transport.py:1 — new file absent at the baseline'
        - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:151 — new public callable `is_fail_closed_observer`'
        - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:156 — new public callable `notify_started`'
        - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:170 — new public callable `notify_succeeded`'
        - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/modules/models/gateway_transport.py:184 — new public callable `notify_failed`'
        - |-
          [xray.reuse_hint] services/router/src/contextunity/router/modules/models/invocation_gateway.py:766: cross-package reuse_hint (45% similar): 'stream_attempt' resembles 'stream_agent' at packages/core/src/contextunity/core/sdk/client.py:498 (3 inbound callers) — `async def stream_agent(
                  self,
                  graph_name: str,
                  payload: ContextUnitPayload | None = None,
                  metadata: JsonDict | None = None,
              ) -> AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]]:`
        - |-
          [xray.reuse_hint] services/router/src/contextunity/router/modules/models/invocation_gateway.py:807: cross-package reuse_hint (45% similar): 'stream' resembles 'stream_agent' at packages/core/src/contextunity/core/sdk/client.py:498 (3 inbound callers) — `async def stream_agent(
                  self,
                  graph_name: str,
                  payload: ContextUnitPayload | None = None,
                  metadata: JsonDict | None = None,
              ) -> AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]]:`
        - '[xray.cochange] untouched sibling ''services/router/tests/models/test_base_classifier.py'' relates to ''services/router/tests/models/test_invocation_gateway.py'' (22 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/tests/unit/models/test_budget.py'' relates to ''services/router/tests/models/test_invocation_gateway.py'' (19 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/tests/models/test_invocation_fallback_gateway.py'' relates to ''services/router/tests/models/test_invocation_gateway.py'' (15 shared commits/callees)'
        execution_digest_salt: index_generation=966b9abd174b5cb30ac2f18820f944564dca3a458dcc72524999b008bade67aa;live_files_digest=34f8f3ecf7ac88291c2672d14bd63c73f7f9938264eab6352c98c1d157649144
  rollup:
    verified_invariants:
      applicable:
      - INV-STREAM-NORMALIZATION
      verified: []
```

Pure structural decomposition separating transport dispatch from gateway orchestration
so CLI subscription transports plug into a clean seam without inflating the monolith.

### task: provider-cli-subscription-adapters

```yaml
task_ref: provider-cli-subscription-adapters
target: Implement operator-local claude/codex/gemini CLI subscription BaseLLM adapters with ModelStreamEvent normalization, billing_mode='subscription', ModelQuotaExhaustedError pool failover, and fail-closed server guards
scope:
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/src/contextunity/router/modules/models/gateway_transport.py
- services/router/src/contextunity/router/modules/models/types.py
- services/router/src/contextunity/router/modules/models/base.py
- services/router/src/contextunity/router/modules/models/registry/
- services/router/src/contextunity/router/modules/models/llm/
- services/router/src/contextunity/router/modules/models/budget.py
- services/router/src/contextunity/router/modules/models/langchain_gateway.py
- services/router/src/contextunity/router/modules/models/model_io_capture.py
- services/router/src/contextunity/router/core/config/models.py
- services/router/tests/models/
- services/router/tests/unit/models/test_budget.py
depends_on:
- invocation-gateway-transport-decomposition
tags:
- default
invariants:
- INV-OPERATOR-LOCAL-ONLY
- INV-SUBSCRIPTION-ACCOUNTING
- INV-STREAM-NORMALIZATION
acceptance_criteria:
- GIVEN local developer mode with C0 router.yml models.cli_subscriptions.enabled=true (default false) WHEN ModelRegistry resolves a supported provider model THEN the CLI adapter streams normalized ModelStreamEvent items with billing_mode='subscription', cost_micros=None, and fails over to API candidates on ModelQuotaExhaustedError.
- GIVEN shared server, multi-tenant, or scheduled Worker deployment mode WHEN CLI subscription transport is requested THEN resolution fails closed without spawning subprocesses.
contract_revision: 2
status: completed
subtasks:
- subtask_ref: cli-stdio-adapters-and-stream-normalization
  title: Implement claude/codex/gemini CLI stdio BaseLLM adapters and ModelStreamEvent normalization with zero raw credential ingestion
  status: completed
  evidence: claude/codex/gemini BaseLLM adapters over one stdio runner; test_cli_subscription.py normalization, redacted failures, timeout/cancel/aclose reaping; mutations killed. Flags/event shapes from docs, not exercised against live CLIs
- subtask_ref: subscription-accounting-and-fail-closed-guards
  title: Wire billing_mode='subscription' (cost_micros=None), ModelQuotaExhaustedError pool failover, and fail-closed non-local deployment guards
  status: completed
  evidence: CliSubscriptionsSettings default off, operator-local guard, billing_mode/cost_micros=None, quota failover; posture, accounting and Level1/Level3 matrices; mutations killed
receipt:
  run_id: R-103-20261231161453-1397359-1
  node_cursor: root:provider-cli-subscription-adapters.deliver
  gate_id: deliver
  worker_id: deliver-r103-cli
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 300b26b97450c5f3a92394304c07524992b4a14f
  committed_oid: 6fa193f00887d7386fc27c6d354d06f3c97eff85
  accepted_at: 2026-12-31T18:41:35.543Z
  rollup:
    verified_invariants:
      applicable:
      - INV-OPERATOR-LOCAL-ONLY
      - INV-SUBSCRIPTION-ACCOUNTING
      - INV-STREAM-NORMALIZATION
      verified: []
```

### task: sql-readonly-defense-hardening

```yaml
task_ref: sql-readonly-defense-hardening
target: Harden validate_sql_syntax with case-insensitive word-boundary DDL/DML keyword blocklist and configurable query length cap, and replace serialized JSON slicing in sql_visualizer.py with structured pre-serialization bounding (AUD-002 U2-097)
scope:
- services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py
- services/router/tests/unit/cortex/test_sql_validation.py
tags:
- default
invariants:
- INV-SQL-READONLY-DEFENSE
acceptance_criteria:
- GIVEN an LLM-generated SQL string containing DDL/DML keywords (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE, CREATE, GRANT, REVOKE) or exceeding the configured length cap WHEN validate_sql_syntax runs THEN validation rejects it while valid SELECT/WITH CTE analytical queries pass.
- GIVEN large SQL result sets in sql_visualizer.py WHEN formatted THEN rows are bounded before JSON serialization with explicit truncated metadata and 0 hits on ARCH-JSON-NO-SERIALIZED-SLICE.
contract_revision: 1
status: completed
receipt:
  run_id: R-103-20261231161453-1397359-1
  node_cursor: root:sql-readonly-defense-hardening.deliver
  gate_id: deliver
  worker_id: deliver-r103-sql
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 57d09158aaedb5ca57e9b731c3b305a3d7f3bf8b
  committed_oid: 451c5c9925bb0d03b1e37e9e02b42e0426c85bfe
  accepted_at: 2026-12-31T17:10:13.463Z
  need_proofs:
    sql-readonly-defense-hardening.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 92/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=724d3a6befb0665226400225574fba69a2d5a40a;candidate=57d09158aaedb5ca57e9b731c3b305a3d7f3bf8b;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (12 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.new_public_symbol] services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py:360 — new public callable `fit_rows_to_budget`'
        - '[xray.reuse_hint] services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py:92: reuse_hint (51% similar): ''is_debug'' resembles ''get_router_fault_spool'' at services/router/src/contextunity/router/cortex/fault_spool.py:50 (16 inbound callers) — `def get_router_fault_spool() -> FaultSpool:`'
        - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql_verifier.py'' relates to ''services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py'' (8 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql_planner.py'' relates to ''services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py'' (6 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/cortex/config_resolution.py'' relates to ''services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py'' (6 shared commits/callees)'
        execution_digest_salt: index_generation=c9ee11b6455dbcd0252a7c8b983fb6c434ac2b7ba8eb90157dbac63499c62c0c;live_files_digest=16ae6d9a022fa3e3f32fff1052cbc6430326a04e4cbc14759099c8c5cee5435c
  rollup:
    verified_invariants:
      applicable:
      - INV-SQL-READONLY-DEFENSE
      verified: []
```

### task: router-models-unit-factories-and-matrices

```yaml
task_ref: router-models-unit-factories-and-matrices
target: Extract shared typed Router model fakes/builders into services/router/tests/unit/_factories/ and consolidate test_budget.py (1,323 LOC) and test_retry_executor.py (859 LOC) onto @pytest.mark.parametrize matrices (folded P-307 Router models slice)
scope:
- services/router/tests/unit/_factories/
- services/router/tests/unit/models/test_budget.py
- services/router/tests/unit/models/test_retry_executor.py
depends_on:
- provider-cli-subscription-adapters
tags:
- default
invariants:
- INV-STREAM-NORMALIZATION
acceptance_criteria:
- GIVEN repeated fakes and scenarios in test_budget.py and test_retry_executor.py WHEN consolidated onto typed _factories/ helpers (>= 2 callers, zero Any/cast) and @pytest.mark.parametrize matrices THEN all model unit tests pass with zero lost edge cases and zero syntax.weakened_assertion regressions.
contract_revision: 1
status: completed
receipt:
  run_id: R-103-20261231161453-1397359-1
  node_cursor: root:router-models-unit-factories-and-matrices.deliver
  gate_id: deliver
  worker_id: deliver-r103-factories
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 06aa553099018c190327c4133718299e141b73e2
  committed_oid: ad8412bfaef56fc0f9c0cb680e79ea8af03aa95f
  accepted_at: 2026-12-31T19:25:40.171Z
  rollup:
    verified_invariants:
      applicable:
      - INV-STREAM-NORMALIZATION
      verified: []
```
