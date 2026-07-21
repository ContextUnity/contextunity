# Phase 1 Kickoff Backlog

> Historical kickoff package. Do not create issues or infer current work from
> this file; use the current planner roadmap and task journals.

Status: Phase 0 handoff complete
Owner issue: CU-242
Target phase: Phase 1

## Purpose

This is the starter backlog for Phase 1. It packages the first implementation
tasks without starting implementation from Phase 0.

Phase 1 has two gates:

- CP-1a: storage and Blackboard parity chain; this unblocks Phase 2.
- CP-1b: local mode, CLI, and docs seed; this closes Phase 1.

## Starter Linear Issues To Create For Phase 1

| Suggested issue | Gate | Scope |
| --- | --- | --- |
| CP-1 storage reset migration | CP-1a | Apply canonical storage rename/drop policy and rollback proof. |
| Brain Blackboard storage baseline | CP-1a | TTL, prune, batch read, invalid scope handling, metrics. |
| Brain SDK Blackboard parity | CP-1a | Add `BrainClient.write_blackboard` and `BrainClient.read_blackboard`. |
| Router Blackboard tool integration | CP-1a | Prove Router platform tools call real SDK/service behavior. |
| Router compiler invariants regression | CP-1a | Preserve manifest-driven compile, secure wrapping, tool result telemetry. |
| RLS tenant isolation proof | CP-1a | Prove cross-tenant read/write isolation for Blackboard/cells. |
| BrainCell canonical namespace proof | CP-1a | Ensure `cells` and `scope_path` are canonical after preflight. |
| Phase 2 BrainSynapse handoff | CP-1a | Document existing `synapses` schema/payload status and missing public RPCs. |
| PassByRef baseline | CP-1b | Add reference convention, resolve path, and typed reference errors. |
| DLQ-0 baseline | CP-1b | Persist bounded metadata for unavailable negative-path ingestion. Per ADR-0014, replay targets idempotent UDB occurrence ingestion rather than a generic Event Journal. |
| ContextUnit provenance baseline | CP-1b | Preserve trace IDs, parent unit IDs, and no-change/error provenance. |
| Local bootstrap smoke | CP-1b | `contextunity local up` runs Brain/Router/Worker + lightweight Shield (HMAC seam) posture. |
| Docs-as-memory fixture | CP-1b | Seed/search docs through BrainCell-compatible `cells` path. |
| CLI/test bootstrap parity | CP-1b | Keep CLI commands contract-bound and validate via SDK/gRPC APIs. |

## Dependencies

1. CP-1a storage reset must happen before new public memory APIs teach canonical names.
2. Brain SDK Blackboard parity must precede Router no-mock integration.
3. RLS proof must run after canonical schema exists.
4. Phase 2 may start only after CP-1a passes.
5. CP-1b may proceed in parallel but cannot close before CP-1a passes.

## Non-Goals

- Do not implement Phase 1 in this handoff.
- Do not create full BrainSynapse public RPCs in Phase 1 kickoff.
- Do not claim ShieldSigner/Ed25519/AOT production hardening before Phase 6.
- Do not productize full docs ingestion before later ForgeLibrarian phases.

## Source Links

- `contextunity/docs/phase1_storage_reset_handoff.md`
- `planner/roadmap/phase-01/phase-01.md`
- `planner/roadmap/phase-00/phase-00.md`
