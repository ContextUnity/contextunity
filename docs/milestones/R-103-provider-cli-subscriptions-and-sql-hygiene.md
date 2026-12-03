---
id: R-103
title: "Provider CLI Subscription Virtualization, Invocation Gateway Split, and SQL Hygiene"
doc_type: contract
status: planned
services:
  - router
release: "0.6"
owners:
  - services/router/src/contextunity/router/modules/models/
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py
depends_on: []
invariants:
  - "INV-OPERATOR-LOCAL-ONLY: CLI subscription adapters (claude, codex, gemini) execute strictly in operator-local single-user loopback mode and fail closed in shared server, multi-tenant, or scheduled Worker deployments."
  - "INV-SUBSCRIPTION-ACCOUNTING: Subscription-backed executions record billing_mode='subscription' with token counts preserved and cost_micros=None (never $0.00), bypassing Level 3 monetary preflight while enforcing Level 1 token and context limits."
  - "INV-STREAM-NORMALIZATION: Subprocess stdout streams normalize into canonical AsyncIterator[ModelStreamEvent] with QuotaExhaustedError failover to configured pool candidates and zero raw credential ingestion."
  - "INV-SQL-READONLY-DEFENSE: validate_sql_syntax rejects mutating DDL/DML keywords (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE, CREATE, GRANT, REVOKE) and oversized queries before database execution."
---

# Provider CLI Subscription Virtualization, Invocation Gateway Split, and SQL Hygiene

## Outcome and Purpose

Enable operator-local execution against personal/enterprise CLI subscriptions (`claude`, `codex`, `gemini` CLI) without polluting shared project manifests (`contextunity.project.yaml`), decompose transport dispatch cleanly out of the 1,573-LOC `invocation_gateway.py` monolith, and close the remaining defense-in-depth gap in the live `validate_sql_syntax()` (`cortex/compiler/platform_tools/helpers/sql.py`, called by `sql_validate.py`, `sql_verifier.py`, and `sql_visualizer.py`). The separate dead `modules/tools/sql.py` tool module (audit `R13`) is deleted by [R-104](R-104-router-runtime-hardening.md), not hardened here.

---

## Tasks in this milestone

### task: invocation-gateway-split-and-cli-subscriptions

```yaml
task_ref: invocation-gateway-split-and-cli-subscriptions
target: "Decompose invocation_gateway transport seam and add operator-local CLI subscription BaseLLM adapters with stream normalization and pool failover"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/models/invocation_gateway.py
  - services/router/src/contextunity/router/modules/models/registry/
  - services/router/src/contextunity/router/modules/models/llm/
  - services/router/src/contextunity/router/modules/models/budget.py
  - services/router/tests/models/
status: planned
invariants:
  - "INV-OPERATOR-LOCAL-ONLY"
  - "INV-SUBSCRIPTION-ACCOUNTING"
  - "INV-STREAM-NORMALIZATION"
acceptance_criteria:
  - "GIVEN local developer mode with C0 router.yml models.cli_subscriptions.enabled=true (default false) WHEN ModelRegistry resolves a supported provider model THEN the CLI adapter streams normalized ModelStreamEvent items with billing_mode='subscription', cost_micros=None, and fails over to API candidates on QuotaExhaustedError."
  - "GIVEN shared server, multi-tenant, or scheduled Worker deployment mode WHEN CLI subscription transport is requested THEN resolution fails closed without spawning subprocesses."
subtasks:
  - subtask_ref: gateway-transport-decomposition
    title: "Extract transport dispatch helpers from 1,573-LOC invocation_gateway.py without regressing accounting"
  - subtask_ref: cli-subscription-adapters
    title: "Implement claude/codex/gemini CLI stdio adapters, billing_mode='subscription', and fail-closed server guards"
```

### task: sql-readonly-defense-hardening

```yaml
task_ref: sql-readonly-defense-hardening
target: "Harden validate_sql_syntax with DDL/DML keyword blocklist and configurable query length cap"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py
  - services/router/tests/unit/cortex/test_sql_validation.py
status: planned
invariants:
  - "INV-SQL-READONLY-DEFENSE"
acceptance_criteria:
  - "GIVEN an LLM-generated SQL string containing DDL/DML keywords (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE, CREATE, GRANT, REVOKE) or exceeding the configured length cap WHEN validate_sql_syntax runs THEN validation rejects it while valid SELECT/WITH CTE analytical queries pass."
subtasks:
  - subtask_ref: sql-keyword-and-length-guard
    title: "Add case-insensitive word-boundary mutation keyword checks and configurable max length to validate_sql_syntax"
```
