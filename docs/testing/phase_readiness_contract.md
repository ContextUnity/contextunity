# Phase Readiness Contract

Every implementation phase in ContextUnity (Phases 1–10) MUST prove readiness before completion using the **Agentic Contract-Driven Development (ACDD)** methodology. Phase 0 doctrine/governance outputs use an explicit retrospective evidence map rather than inventing runtime callers. This prevents half-wired work from being merged or handed to the next phase.

**Enforcement (implementation + tasks):**

| Artifact | Path |
|----------|------|
| Task shape + DoD (incl. ACDD checkboxes) | `planner/roadmap/TASK_DEFINITION_OF_DONE.md` |
| New task template | `planner/.acdd/templates/task.md` |
| Open-task shape check | `python3 planner/.acdd/scripts/check_task_shape.py --strict` |
| Agent skill | `contextunity/.agents/skills/contextunity-acdd/SKILL.md` |
| Workflow | `plugins/acdd-workflow/skills/acdd-task/SKILL.md` plus explicit task and implementation adapters |

## The ACDD Loop (Per Feature)

Every feature developed in a phase must pass through the ACDD loop:
1. **Coverage analysis:** map existing gRPC/CLI/MCP/tests; prefer reuse over a second surface.
2. **Golden Scenario First:** Observable success defined (via tests or explicit acceptance cases) before implementation; include gate-off / fail-closed.
3. **Contract Documentation Second:** Goal, I/O, invariants, and failure behaviors documented for humans.
4. **Interface Third:** Primary surface is **gRPC and/or CLI**; **MCP only as needed** (Forge/admin/docs consumers). Graph/Worker when execution is job-driven. Not “agent skill file only.”
5. **Agent usability (optional layer):** coding-agent skill *or* MCP tool only when agents must operate the feature; not required for pure storage seams.
6. **Development Last:** Implementation via TDD when the target is clear; full gate per ContextUnity ACDD testing procedure when claiming done.

## Required System Proofs for Completion

Beyond the feature-level ACDD loop, the phase as a whole must prove:
1. **Rollback Rule:** Explicit instructions to revert the phase on catastrophic failure.
2. **Tenant Isolation Proof:** Tests asserting that data/execution context cannot bleed between tenants.
3. **Performance & Reliability Baseline:** Benchmarks ensuring the change does not regress SLAs.
4. **Observability & Debug Proof:** A bounded graph/run proves Brain Execution Trace persistence; an applicable negative path proves idempotent UDB occurrence ingestion or its bounded metadata-only DLQ-0 fallback. OTel export is tested only when configured and cannot replace either product record. Domain evidence stays with its explicit owner.
5. **No-Change / Failure-State Proof:** Tests verifying system stability and idempotent behavior.
