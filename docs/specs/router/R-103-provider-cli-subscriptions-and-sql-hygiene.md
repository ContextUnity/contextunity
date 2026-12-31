---
id: R-103
title: "Provider CLI Subscription Virtualization, Invocation Gateway Split, and SQL Hygiene"
spec: contract
doc_type: contract
status: planned
services:
  - router
release: "0.6"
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
  - "INV-OPERATOR-LOCAL-ONLY: CLI subscription adapters (claude, codex, gemini) execute strictly in operator-local single-user loopback mode and fail closed in shared server, multi-tenant, or scheduled Worker deployments."
  - "INV-SUBSCRIPTION-ACCOUNTING: Subscription-backed executions record billing_mode='subscription' with token counts preserved and cost_micros=None (never $0.00), bypassing Level 3 monetary preflight while enforcing Level 1 token and context limits."
  - "INV-STREAM-NORMALIZATION: Subprocess stdout streams normalize into canonical AsyncIterator[ModelStreamEvent] with ModelQuotaExhaustedError failover to configured pool candidates and zero raw credential ingestion."
  - "INV-SQL-READONLY-DEFENSE: validate_sql_syntax rejects mutating DDL/DML keywords (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE, CREATE, GRANT, REVOKE) and oversized queries before database execution."
acceptance_criteria:
  - "AC-1: GIVEN the 1,573-LOC invocation_gateway.py monolith WHEN transport dispatch is extracted along cohesive domain seams THEN invocation_gateway.py drops below 900 prod LOC with zero accounting or stream regression across services/router/tests/models/."
  - "AC-2: GIVEN local developer mode with C0 router.yml models.cli_subscriptions.enabled=true (default false) WHEN ModelRegistry resolves a supported provider model THEN the CLI adapter streams normalized ModelStreamEvent items with billing_mode='subscription', cost_micros=None, and fails over to API candidates on ModelQuotaExhaustedError; GIVEN shared server, multi-tenant, or scheduled Worker deployment mode THEN resolution fails closed without spawning subprocesses."
  - "AC-3: GIVEN an LLM-generated SQL string containing mutating DDL/DML keywords or exceeding the configured query length cap WHEN validate_sql_syntax runs THEN validation rejects it while valid SELECT/WITH CTE analytical queries pass, and sql_visualizer bounds rows before serialization with explicit truncation metadata instead of slicing serialized JSON (AUD-002 U2-097; 0 hits on ARCH-JSON-NO-SERIALIZED-SLICE in sql_visualizer.py)."
  - "AC-4: GIVEN repeated Router model/budget/retry fakes and scenarios in services/router/tests/unit/models/ (test_budget.py, test_retry_executor.py) WHEN consolidated onto typed services/router/tests/unit/_factories/ and @pytest.mark.parametrize matrices THEN all model unit suites pass with zero lost edge cases (folded from retired P-307)."
required_skills:
  - acdd
  - contract-planning
  - test-suite-rules
  - code-quality
---

# Provider CLI Subscription Virtualization, Invocation Gateway Split, and SQL Hygiene

## Outcome and Purpose

Enable operator-local execution against personal/enterprise CLI subscriptions (`claude`, `codex`, `gemini` CLI) without polluting shared project manifests (`contextunity.project.yaml`), decompose transport dispatch cleanly out of the 1,573-LOC `invocation_gateway.py` monolith before layering new adapters on top of it, and close the remaining defense-in-depth gap in the live `validate_sql_syntax()` (`cortex/compiler/platform_tools/helpers/sql.py`, called by `sql_validate.py`, `sql_verifier.py`, and `sql_visualizer.py`). The separate dead `modules/tools/sql.py` tool module (audit `R13`) is deleted by [R-104](R-104-router-runtime-hardening.md), not hardened here.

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
target: "Extract transport dispatch helpers from the 1,573-LOC invocation_gateway.py monolith into gateway_transport.py while preserving existing accounting, streaming, and pool behavior"
contract_revision: 1
max_net_loc: 380
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/models/invocation_gateway.py
  - services/router/src/contextunity/router/modules/models/gateway_transport.py
  - services/router/tests/models/test_invocation_gateway.py
status: planned
invariants:
  - "INV-STREAM-NORMALIZATION"
acceptance_criteria:
  - "GIVEN the extracted transport dispatch seam in gateway_transport.py WHEN services/router/tests/models/test_invocation_gateway.py runs THEN all accounting, fallback, and streaming behaviors remain identical and invocation_gateway.py drops below 900 prod LOC."
```

Pure structural decomposition separating transport dispatch from gateway orchestration
so CLI subscription transports plug into a clean seam without inflating the monolith.

### task: provider-cli-subscription-adapters

```yaml
task_ref: provider-cli-subscription-adapters
target: "Implement operator-local claude/codex/gemini CLI subscription BaseLLM adapters with ModelStreamEvent normalization, billing_mode='subscription', ModelQuotaExhaustedError pool failover, and fail-closed server guards"
contract_revision: 2
max_net_loc: 460
depends_on:
  - invocation-gateway-transport-decomposition
tags: [default]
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
status: planned
invariants:
  - "INV-OPERATOR-LOCAL-ONLY"
  - "INV-SUBSCRIPTION-ACCOUNTING"
  - "INV-STREAM-NORMALIZATION"
acceptance_criteria:
  - "GIVEN local developer mode with C0 router.yml models.cli_subscriptions.enabled=true (default false) WHEN ModelRegistry resolves a supported provider model THEN the CLI adapter streams normalized ModelStreamEvent items with billing_mode='subscription', cost_micros=None, and fails over to API candidates on ModelQuotaExhaustedError."
  - "GIVEN shared server, multi-tenant, or scheduled Worker deployment mode WHEN CLI subscription transport is requested THEN resolution fails closed without spawning subprocesses."
subtasks:
  - subtask_ref: cli-stdio-adapters-and-stream-normalization
    title: "Implement claude/codex/gemini CLI stdio BaseLLM adapters and ModelStreamEvent normalization with zero raw credential ingestion"
  - subtask_ref: subscription-accounting-and-fail-closed-guards
    title: "Wire billing_mode='subscription' (cost_micros=None), ModelQuotaExhaustedError pool failover, and fail-closed non-local deployment guards"
```

### task: sql-readonly-defense-hardening

```yaml
task_ref: sql-readonly-defense-hardening
target: "Harden validate_sql_syntax with case-insensitive word-boundary DDL/DML keyword blocklist and configurable query length cap, and replace serialized JSON slicing in sql_visualizer.py with structured pre-serialization bounding (AUD-002 U2-097)"
contract_revision: 1
max_net_loc: 220
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py
  - services/router/tests/unit/cortex/test_sql_validation.py
status: planned
invariants:
  - "INV-SQL-READONLY-DEFENSE"
acceptance_criteria:
  - "GIVEN an LLM-generated SQL string containing DDL/DML keywords (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE, CREATE, GRANT, REVOKE) or exceeding the configured length cap WHEN validate_sql_syntax runs THEN validation rejects it while valid SELECT/WITH CTE analytical queries pass."
  - "GIVEN large SQL result sets in sql_visualizer.py WHEN formatted THEN rows are bounded before JSON serialization with explicit truncated metadata and 0 hits on ARCH-JSON-NO-SERIALIZED-SLICE."
```

### task: router-models-unit-factories-and-matrices

```yaml
task_ref: router-models-unit-factories-and-matrices
target: "Extract shared typed Router model fakes/builders into services/router/tests/unit/_factories/ and consolidate test_budget.py (1,323 LOC) and test_retry_executor.py (859 LOC) onto @pytest.mark.parametrize matrices (folded P-307 Router models slice)"
contract_revision: 1
max_net_loc: 320
depends_on:
  - provider-cli-subscription-adapters
tags: [default]
scope:
  - services/router/tests/unit/_factories/
  - services/router/tests/unit/models/test_budget.py
  - services/router/tests/unit/models/test_retry_executor.py
status: planned
invariants:
  - "INV-STREAM-NORMALIZATION"
acceptance_criteria:
  - "GIVEN repeated fakes and scenarios in test_budget.py and test_retry_executor.py WHEN consolidated onto typed _factories/ helpers (>= 2 callers, zero Any/cast) and @pytest.mark.parametrize matrices THEN all model unit tests pass with zero lost edge cases and zero syntax.weakened_assertion regressions."
```
