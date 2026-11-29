---
id: BKL-CORE-006
title: "Project-owned agent skills (Brain document cells + sandboxed script execution)"
doc_type: backlog
status: planned
services:
  - core
  - brain
  - router
  - shield
  - worker
kind: idea
priority: medium
problem: "Projects currently read agent skills (SKILL.md + helper scripts) directly from disk and run scripts on the host outside platform governance; skills should reuse Brain's canonical document lifecycle for searchable procedures and Worker Sandman for untrusted script execution."
trigger: "Promote after Shield Effect Authorization/classification and Worker Sandman ephemeral sandboxing are delivered."
depends_on:
  - B-001
  - S-101
  - S-202
  - W-102
owners:
  - packages/core/src/contextunity/core/manifest/
  - services/brain/
  - services/worker/
---

# Project-owned agent skills (Brain document cells + sandboxed script execution)

## Distilled idea

- **No parallel skill store:** model skill text (`SKILL.md`, schemas, references) as ordinary source-backed Brain documents under the canonical ingestion/revision/tombstone lifecycle (CU-487) in a project tenant with a dedicated `cell_kind: skill` (not `_doc`).
- **Discovery & graph binding:** expose `list_skills` as a single bounded kind-filtered projection over `SearchCells` and allow graph nodes to bind skills declaratively via closed `extra.skills` in `contextunity.project.yaml` so skill context arrives on the node edge.
- **Governed executable scripts:** executable programs/data inside a skill are treated as byte-exact artifacts (never text-normalized), classified by Shield before execution, and run exclusively inside Worker `Sandman` with no host fallback.
- **Open reconciliation questions before admission:** exact `source_family` vs `cell_kind` axis, and how executable bytes are addressed when optional CAS is disabled (direct ADR-0015 refs must remain sufficient).
