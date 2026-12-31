---
id: R-401
title: Router Agent Token Economics, OTel Metrics, Reconciliation, and Release Gates
doc_type: contract
status: planned
services:
- router
- worker
release: '0.12'
depends_on:
- W-201
- P-002
guidance:
  hitl: pro
owners:
- services/router/src/contextunity/router/modules/observability/otlp_profile.py
- services/router/src/contextunity/router/modules/observability/run_evidence.py
- services/router/src/contextunity/router/modules/models/budget.py
- services/router/src/contextunity/router/modules/models/data/
- services/worker/src/contextunity/worker/testman/economics_gate.py
- services/router/tests/models/test_economics_otel.py
- services/router/src/contextunity/router/modules/observability/reconciliation.py
- services/router/tests/observability/test_usage_reconciliation.py
- services/worker/tests/test_economics_gate.py
invariants:
- 'INV-ECON-TRACE-AUTHORITY: Normalized Router invocation records committed in Brain Execution Trace remain the sole source of truth for per-run usage and cost; OTel metrics are operational aggregation only and exporter failures never fail user runs.'
- 'INV-ECON-PROVENANCE-PRICING: Cost calculation uses an operator-owned versioned pricing snapshot with explicit provenance; subscription executions keep cost_micros=None and are never conflated with $0.00 metered runs.'
- 'INV-ECON-RECONCILIATION-GATE: Release economics gates fail closed when provider usage, Router records, Brain totals, and exported metric observations diverge beyond declared rounding tolerance or when quality-weighted thresholds regress.'
---

# Router Agent Token Economics, OTel Metrics, Reconciliation, and Release Gates

## Outcome and Purpose

Turn token economics into a measured runtime and release-engineering contract over `ModelInvocationGateway`, `RunRecorder`, Brain Execution Trace, OTLP export, and `WorkerTestMan` (`W-201`): export bounded OTel Metrics (including cache-read, cache-creation, reasoning, and audio token breakdowns), reconcile totals across boundaries, and enforce reproducible cost/quality release gates.

Sibling boundary: the ContextUnity ACDD repository exports its own OTLP
telemetry for ACDD task runs. That exporter is ACDD-owned; this milestone covers
Router model-invocation metrics only, and the two share no instruments or code.

---

## Tasks in this milestone

### task: otel-economics-metrics-and-pricing-provenance

```yaml
task_ref: otel-economics-metrics-and-pricing-provenance
target: "Emit bounded OTel token/cost metrics from normalized Router invocation records with versioned pricing snapshot provenance"
contract_revision: 1
depends_on:
  - P-002
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py
  - services/router/src/contextunity/router/modules/observability/run_evidence.py
  - services/router/src/contextunity/router/modules/models/budget.py
  - services/router/src/contextunity/router/modules/models/data/
  - services/router/tests/models/test_economics_otel.py
status: planned
invariants:
  - "INV-ECON-TRACE-AUTHORITY"
  - "INV-ECON-PROVENANCE-PRICING"
acceptance_criteria:
  - "GIVEN metered and subscription model invocations WHEN recorded through RunRecorder and OTLP profile THEN OTel counters/histograms emit bounded-cardinality input/output/cache/reasoning/audio usage with pricing provenance while keeping subscription cost_micros=None."
  - "GIVEN an unavailable OTLP collector WHEN a graph executes THEN user execution and Brain Execution Trace commit succeed without failure."
subtasks:
  - subtask_ref: otel-token-metrics-instruments
    title: "Add bounded OTel metrics counters and histograms over normalized RunRecorder usage"
  - subtask_ref: versioned-pricing-snapshot-provenance
    title: "Enforce versioned model_pricing.yaml provenance and subscription vs metered separation"
```

### task: usage-reconciliation-and-testman-economics-gate

```yaml
task_ref: usage-reconciliation-and-testman-economics-gate
target: "Build deterministic provider-Router-Brain-OTel usage reconciliation verifier and WorkerTestMan economics release gate"
contract_revision: 1
depends_on:
  - otel-economics-metrics-and-pricing-provenance
  - W-201
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/observability/reconciliation.py
  - services/worker/src/contextunity/worker/testman/economics_gate.py
  - services/router/tests/observability/test_usage_reconciliation.py
  - services/worker/tests/test_economics_gate.py
status: planned
invariants:
  - "INV-ECON-TRACE-AUTHORITY"
  - "INV-ECON-RECONCILIATION-GATE"
acceptance_criteria:
  - "GIVEN provider usage, Router invocation records, Brain Execution Trace totals, and exported OTel observations WHEN reconciliation runs THEN matching totals pass and any dropped metric or accounting drift fails the gate."
  - "GIVEN a reproducible WorkerTestMan corpus with cost and quality thresholds WHEN an economics release gate executes THEN regressions fail closed."
subtasks:
  - subtask_ref: cross-boundary-usage-reconciler
    title: "Implement deterministic provider <-> Router <-> Brain <-> OTel usage reconciliation verifier"
  - subtask_ref: testman-economics-release-gate
    title: "Wire economics thresholds into W-201 WorkerTestMan EvaluationSummary release gate"
```
