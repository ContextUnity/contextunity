---
id: R-501
title: ContextProjection Production TOON Routing, EngramIndex Pinning, and Compression Analytics
doc_type: contract
status: planned
services:
- router
- brain
- core
- cli
- forge
release: '0.14'
depends_on:
- R-401
- B-202
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/toon/
- services/router/src/contextunity/router/toon_evaluation.py
- services/router/src/contextunity/router/cortex/context_projection.py
- services/brain/src/contextunity/brain/engram_index_pinning.py
- services/forge/src/contextunity/forge/analytics/compression.py
- services/router/tests/test_context_projection_toon.py
- services/brain/tests/test_engram_index_pinning.py
- services/router/src/contextunity/router/modules/observability/compression_metrics.py
- packages/cli/src/contextunity/cli/commands/toon.py
- tests/benchmarks/test_toon_compression.py
- services/forge/tests/test_compression_analytics.py
invariants:
- 'INV-TOON-LOSSLESS-FALLBACK: Production LosslessStructuredCodec[JsonValue] guarantees decode(encode(data)) == data; any codec error, token-saving miss, redaction, tenant, or source-hash failure falls back safely to JSON/Markdown and records a typed Execution Trace decision.'
- 'INV-ENGRAM-MARKDOWN-CANONICAL: BrainEngram Markdown remains the sole canonical durable truth; EngramIndex focus/expand/pin lives strictly within the active GraphRun and ContextToken scope and degrades to ref-only on budget overrun.'
- 'INV-PROJECTION-FLAGS-EXPLICIT: Production ContextProjection routing is governed by explicit C0 flags (compression.enabled, compression.router_enabled, both default false) with zero phase-flag derivation.'
---

# ContextProjection Production TOON Routing, EngramIndex Pinning, and Compression Analytics

## Outcome and Purpose

Promote Phase 5's `toon_evaluation.py` feasibility evidence into production `ContextProjection` routing (`CU-307` + `CU-305`): Core lossless TOON codec, Router `ProjectionResolver` (`semantic -> EngramIndex`, `tabular -> TOON`, `mixed -> dual`, JSON/Markdown safe fallback), observable `engram_index.pin.*` trace transitions, and reproducible token-savings benchmarks + Forge compression analytics.

`toon_evaluation.py` has no production caller today (audit `R18`). This
milestone either promotes its logic into `ContextProjection` or deletes it;
no evaluation-only module remains afterward. `ContextSeed` payloads ship in the
same release ([B-501](../brain/B-501-contextseed-universal-package-and-ecosystem-registry.md))
and are not a fixture here; seed lists join the projection once B-501 lands.

---

## Tasks in this milestone

### task: core-toon-codec-and-router-context-projection

```yaml
task_ref: core-toon-codec-and-router-context-projection
target: "Implement lossless Core TOON codec and Router ProjectionResolver over JSON, TOON, and Brain EngramIndexReader with fail-safe fallback"
contract_revision: 1
depends_on:
  - B-202
tags: [default]
scope:
  - packages/core/src/contextunity/core/toon/
  - services/router/src/contextunity/router/toon_evaluation.py
  - services/router/src/contextunity/router/cortex/context_projection.py
  - services/brain/src/contextunity/brain/engram_index_pinning.py
  - services/router/tests/test_context_projection_toon.py
  - services/brain/tests/test_engram_index_pinning.py
status: planned
invariants:
  - "INV-TOON-LOSSLESS-FALLBACK"
  - "INV-ENGRAM-MARKDOWN-CANONICAL"
  - "INV-PROJECTION-FLAGS-EXPLICIT"
acceptance_criteria:
  - "GIVEN compression.enabled=true and compression.router_enabled=true WHEN Router serializes eligible structured payloads (cells/edges/synapses/engram structured evidence/audit lists) THEN TOON encodes losslessly (decode(encode(x)) == x) while semantic Engram views use EngramIndexReader focus/expand with Markdown/JSON fallback."
  - "GIVEN gate-off posture or codec/hash/redaction/budget failure WHEN projection runs THEN JSON/Markdown fallback succeeds and emits typed projection/pin trace steps (engram_index.pin.set|degraded|stale|refreshed)."
subtasks:
  - subtask_ref: core-lossless-toon-codec
    title: "Implement Core LosslessStructuredCodec[JsonValue] with versioned schema/content-hash/token-count results"
  - subtask_ref: router-projection-resolver-and-engram-pinning
    title: "Wire Router ProjectionResolver, EngramIndexReader pinning/degradation, and explicit C0 compression flags"
```

### task: compression-benchmarks-and-forge-analytics

```yaml
task_ref: compression-benchmarks-and-forge-analytics
target: "Add reproducible TOON/EngramIndex token-savings benchmarks and bounded Forge compression analytics view"
contract_revision: 1
depends_on:
  - core-toon-codec-and-router-context-projection
  - R-401
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/observability/compression_metrics.py
  - services/forge/src/contextunity/forge/analytics/compression.py
  - packages/cli/src/contextunity/cli/commands/toon.py
  - tests/benchmarks/test_toon_compression.py
  - services/forge/tests/test_compression_analytics.py
status: planned
invariants:
  - "INV-TOON-LOSSLESS-FALLBACK"
acceptance_criteria:
  - "GIVEN fixed CP-10 fixture datasets (BrainCell, CellEdges, BrainSynapse, Engram View, _audit) WHEN compression benchmarks run THEN TOON achieves verified round-trip fidelity and target token savings (>=18%, target 25%+) within encode/decode latency budgets."
  - "GIVEN Forge compression analytics dashboard and CLI stats WHEN queried THEN bounded aggregate selection, focus/expand, pin-degradation, and fallback rates render with zero raw tenant payloads."
subtasks:
  - subtask_ref: cp10-compression-benchmark-suite
    title: "Build reproducible TOON and EngramIndex benchmark suite with latency and token-saving assertions"
  - subtask_ref: forge-compression-analytics-view
    title: "Expose aggregate ContextProjection metrics in Forge dashboard and CLI without raw payload leakage"
```
