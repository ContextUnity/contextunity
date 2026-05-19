# Phase Readiness Contract

Every implementation phase in ContextUnity (Phase 1–8) MUST prove readiness before completion using the **Agentic Contract-Driven Development (ACDD)** methodology. This ensures no half-baked state is merged into the mainline, and that all features are immediately usable by both humans and AI agents.

## The ACDD Loop (Per Feature)

Every feature developed in a phase must pass through the ACDD loop:
1. **Golden Scenario First:** Observable success defined (via tests or explicit acceptance cases) before implementation.
2. **Contract Documentation Second:** Goal, I/O, invariants, and failure behaviors documented for humans.
3. **Interface Third:** The smallest usable surface (CLI, API, UI, or Config) defined.
4. **Agent Skill Fourth:** A structured skill created in `.agents/skills/` so agents know how to use the feature.
5. **Development Last:** Implementation proceeds only when the target is clear, tests pass, and the skill is executable.

## Required System Proofs for Completion

Beyond the feature-level ACDD loop, the phase as a whole must prove:
1. **Rollback Rule:** Explicit instructions to revert the phase on catastrophic failure.
2. **Tenant Isolation Proof:** Tests asserting that data/execution context cannot bleed between tenants.
3. **Performance & Reliability Baseline:** Benchmarks ensuring the change does not regress SLAs.
4. **Observability & Debug Proof:** Log emission, tracing spans, and UniversalDebugBus integration verification.
5. **No-Change / Failure-State Proof:** Tests verifying system stability and idempotent behavior.
