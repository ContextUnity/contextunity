---
title: "Phase Readiness Contract"
doc_type: contract
---

# Phase Readiness Contract

## Completion evidence authority

Every implementation phase in ContextUnity (Phases 1–10) MUST prove readiness
before completion through an approved architecture plan, implementation, focused
proof, independent review, and repository gates. Phase 0 doctrine/governance
outputs use an explicit retrospective evidence map. Runtime callers require
separate evidence before merge or handoff to the next phase.

> [!IMPORTANT]
> Invariant: A completion claim requires evidence for the production path and
> its negative behavior; a passing isolated helper test does not establish
> runtime readiness.

**Enforcement (implementation + tasks):**

| Artifact | Path |
|----------|------|
| Architecture completeness | [delivery readiness](../architecture/delivery-readiness.md) |
| Test and gate selection | [`TESTS.md`](../../TESTS.md) |
| Independent review | [independent review](independent-review.md) |

## Delivery Loop (Per Feature)

Every feature developed in a phase must pass through this loop:
1. **Coverage analysis:** map existing gRPC/CLI/MCP/tests; prefer reuse over a second surface.
2. **Golden Scenario First:** Observable success defined (via tests or explicit acceptance cases) before implementation; include gate-off / fail-closed.
3. **Contract Documentation Second:** Goal, I/O, invariants, and failure behaviors documented for humans.
4. **Interface Third:** Primary surface is **gRPC and/or CLI**; **MCP only as needed** through its owning standalone service. Graph/Worker when execution is job-driven. Not “agent skill file only.”
5. **Agent usability (optional layer):** coding-agent skill *or* MCP tool only when agents must operate the feature; not required for pure storage seams.
6. **Development Last:** Implementation and focused tests after the architecture
   plan is settled; run the required verification lane before claiming done.

## Required System Proofs for Completion

Beyond the feature-level delivery loop, the phase as a whole must prove:
1. **Rollback Rule:** Explicit instructions to revert the phase on catastrophic failure.
2. **Tenant Isolation Proof:** Tests asserting that data/execution context cannot bleed between tenants.
3. **Performance & Reliability Baseline:** Benchmarks ensuring the change does not regress SLAs.
4. **Observability & Debug Proof:** A bounded graph/run proves Brain Execution Trace persistence; an applicable negative path proves idempotent UDB occurrence ingestion or its bounded metadata-only DLQ-0 fallback. OTel export is tested only when configured and cannot replace either product record. Domain evidence stays with its explicit owner.
5. **No-Change / Failure-State Proof:** Tests verifying system stability and idempotent behavior.
