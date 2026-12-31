---
id: P-204
title: AG-UI Transport, A2UI Projection, and GridViewSpec Protocol Alignment
doc_type: contract
status: planned
services:
- core
- router
release: '0.8'
depends_on:
- P-101
- R-104
guidance:
  hitl: pro
owners:
- services/router/src/contextunity/router/modules/protocols/
- packages/core/src/contextunity/core/sdk/protocols/
- services/router/tests/unit/test_agui_protocol.py
- services/router/tests/unit/test_a2ui_projection.py
- services/router/tests/unit/test_grid_presenter_seam.py
invariants:
- 'INV-AGUI-ENVELOPE-PRESERVED: AG-UI events travel strictly inside ContextUnit.payload without altering ContextUnit gRPC envelope or ContextToken authentication; AG-UI never becomes durable Execution Trace, UDB, or OTel storage.'
- 'INV-A2UI-DETERMINISTIC-DATA: A2UI projections and GridViewSpec custom events carry only deterministic Python/API-sourced numbers and pure JSON-compatible data, never LLM-fabricated metrics or ORM/request objects.'
- 'INV-A2UI-CLOSED-BOUNDARY: A2UI and AG-UI boundary models use strict closed typing (frozen=True, extra=''forbid'', Literal event variants) replacing permissive stub models.'
---

# AG-UI Transport, A2UI Projection, and GridViewSpec Protocol Alignment

## Outcome and Purpose

Replace the current 21-line `A2UIWidget(extra="ignore")` stub and minimal AG-UI mapper in `services/router/src/contextunity/router/modules/protocols/` with the production 3-layer UI protocol alignment (`grid-view-spec` + `A2UI` projection + `AG-UI` transport inside `ContextUnit.payload`):

1. **AG-UI transport contract (`router/modules/protocols/agui/`)**: typed AG-UI event stream inside `ContextUnit.payload["agui"]` including `Custom(name="grid_view", value=...)`, streaming text/progress/citation/surface lifecycle events, and clean SSE projection without duplicating Execution Trace or OTel contracts.
2. **A2UI catalog & projection layer (`router/modules/protocols/a2ui.py`)**: strict, closed Pydantic v2 A2UI surface lifecycle and `GridViewSpec` -> A2UI projection adapter (no competing page-builder contract; `GridViewTemplate` explicitly marked host-rendered/custom).
3. **Reusable presenter seam (Track D)**: shared deterministic `platform:grid_presenter` / helper boundary so multiple consumers (Commerce, RAG, Traverse, future Ghost) emit validated `GridViewSpec` / A2UI surfaces without copying column/formatting policy.

---

## Tasks in this milestone

### task: agui-typed-contextunit-transport

```yaml
task_ref: agui-typed-contextunit-transport
target: "Harden AG-UI event models and ContextUnit.payload['agui'] mapping with closed typed variants and GridViewSpec custom event framing"
contract_revision: 1
depends_on:
  - P-101
  - R-104:router-dead-code-layering-and-perf
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/protocols/agui/
  - services/router/tests/unit/test_agui_protocol.py
status: planned
invariants:
  - "INV-AGUI-ENVELOPE-PRESERVED"
  - "INV-A2UI-CLOSED-BOUNDARY"
acceptance_criteria:
  - "GIVEN a Router graph stream emitting text, progress, citation, or GridViewSpec custom events WHEN mapped via ContextUnit AG-UI mapper THEN ContextUnit.payload['agui'] carries strictly validated closed event variants without mutating ContextUnit envelope or auth fields."
  - "GIVEN malformed or unknown AG-UI event fields WHEN validated at the protocol boundary THEN validation fails closed rather than silently ignoring extra keys."
subtasks:
  - subtask_ref: closed-agui-event-models
    title: "Define closed typed AG-UI event union including Custom grid_view payload framing"
  - subtask_ref: router-agui-stream-tests
    title: "Add unit and stream mapping tests covering valid events, citations, and fail-closed rejection"
```

### task: a2ui-catalog-and-gridview-projection

```yaml
task_ref: a2ui-catalog-and-gridview-projection
target: "Replace the A2UIWidget stub with closed A2UI surface lifecycle models and deterministic GridViewSpec -> A2UI projection adapter"
contract_revision: 1
depends_on:
  - agui-typed-contextunit-transport
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/protocols/a2ui.py
  - services/router/src/contextunity/router/modules/protocols/__init__.py
  - services/router/tests/unit/test_a2ui_projection.py
status: planned
invariants:
  - "INV-A2UI-DETERMINISTIC-DATA"
  - "INV-A2UI-CLOSED-BOUNDARY"
acceptance_criteria:
  - "GIVEN a pure JSON-compatible GridViewSpec payload WHEN projected via the A2UI adapter THEN it emits valid closed A2UI surface create/update/delete messages preserving deterministic values and marking GridViewTemplate blocks as host-rendered."
  - "GIVEN unknown fields or non-JSON/ORM objects in an A2UI widget/projection input WHEN validated THEN the boundary rejects fail-closed (no extra='ignore')."
subtasks:
  - subtask_ref: a2ui-closed-surface-models
    title: "Implement closed A2UI surface lifecycle and catalog descriptor models replacing A2UIWidget stub"
  - subtask_ref: gridview-to-a2ui-projector
    title: "Implement deterministic GridViewSpec -> A2UI projection with unit tests"
```

### task: shared-grid-presenter-seam

```yaml
task_ref: shared-grid-presenter-seam
target: "Expose typed deterministic presenter helper seam for emitting AG-UI/A2UI GridViewSpec surfaces across platform consumers"
contract_revision: 1
depends_on:
  - a2ui-catalog-and-gridview-projection
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/protocols/
  - packages/core/src/contextunity/core/sdk/protocols/
  - services/router/tests/unit/test_grid_presenter_seam.py
status: planned
invariants:
  - "INV-A2UI-DETERMINISTIC-DATA"
  - "INV-AGUI-ENVELOPE-PRESERVED"
acceptance_criteria:
  - "GIVEN deterministic tabular/KPI records from a host/tool result WHEN passed through the presenter seam THEN an authenticated AG-UI/A2UI surface payload is produced without invoking an LLM for numeric aggregation."
subtasks:
  - subtask_ref: presenter-contract-and-helper
    title: "Wire deterministic presenter contract emitting validated AG-UI Custom grid_view / A2UI payloads"
  - subtask_ref: presenter-seam-tests
    title: "Add end-to-end protocol seam tests proving deterministic data preservation and envelope isolation"
```
