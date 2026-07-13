# Phase Readiness Contract

Every implementation phase in ContextUnity (Phase 1–8) MUST prove readiness before completion using the **Agentic Contract-Driven Development (ACDD)** methodology. This ensures no half-baked state is merged into the mainline, and that all features are immediately usable by both humans and AI agents.

**Enforcement (implementation + tasks):**

| Artifact | Path |
|----------|------|
| Task shape + DoD (incl. ACDD checkboxes) | `planner/roadmap/TASK_DEFINITION_OF_DONE.md` |
| New task template | `planner/roadmap/TASK_ACDD_TEMPLATE.md` |
| Open-task shape check | `python3 planner/roadmap/check_task_shape.py --strict` |
| Agent skill | `contextunity/.agents/skills/acdd-feature-development/SKILL.md` |
| Workflow | `contextunity/.agents/workflows/acdd-feature-development.md` (`/acdd`) |

## The ACDD Loop (Per Feature)

Every feature developed in a phase must pass through the ACDD loop:
1. **Coverage analysis:** map existing gRPC/CLI/MCP/tests; prefer reuse over a second surface.
2. **Golden Scenario First:** Observable success defined (via tests or explicit acceptance cases) before implementation; include gate-off / fail-closed.
3. **Contract Documentation Second:** Goal, I/O, invariants, and failure behaviors documented for humans.
4. **Interface Third:** Primary surface is **gRPC and/or CLI**; **MCP only as needed** (Forge/admin/docs consumers). Graph/Worker when execution is job-driven. Not “agent skill file only.”
5. **Agent usability (optional layer):** coding-agent skill *or* MCP tool only when agents must operate the feature; not required for pure storage seams.
6. **Development Last:** Implementation via TDD when the target is clear; full gate per `test-suite` skill when claiming done.

## Required System Proofs for Completion

Beyond the feature-level ACDD loop, the phase as a whole must prove:
1. **Rollback Rule:** Explicit instructions to revert the phase on catastrophic failure.
2. **Tenant Isolation Proof:** Tests asserting that data/execution context cannot bleed between tenants.
3. **Performance & Reliability Baseline:** Benchmarks ensuring the change does not regress SLAs.
4. **Observability & Debug Proof:** Log emission, tracing spans, and UniversalDebugBus integration verification.
5. **No-Change / Failure-State Proof:** Tests verifying system stability and idempotent behavior.
