---
name: contextunity-acdd
description: >-
  ContextUnity adapter pointer for acdd-flow and acdd-kilo: load `.acdd/kilo.yaml`
  and the current `.acdd/guidance/` file.
---

# ContextUnity Adapter

Canonical binding: [`.acdd/kilo.yaml`](../../../.acdd/kilo.yaml).
Repository guidance: [`.acdd/guidance/`](../../../.acdd/guidance/).
Lifecycle semantics: global `acdd-flow`. Contract reservation/verify/admission:
`acdd-kilo` only.

## Always-on boundaries

1. Load workspace, repository, and owning package/service `AGENTS.md` files.
2. Run commands from the owning Git repository.
3. Planner owns scope/status/evidence; live code, contracts, and tests own
   runtime truth.
4. Keep one task per session. Preserve unowned dirty-worktree changes and obtain
   explicit user approval before commit, push, checkout, or restore.
5. Production, test, proto, config, and manifest mutation requires digest-bound
   Contract admission. A schema or helper without a production caller or an
   owner-linked defer is not admitted.

## Just-in-time guidance

Choose from [`.acdd/guidance/skill-routing.md`](../../../.acdd/guidance/skill-routing.md).
Load the smallest current-state file, never the whole lifecycle bundle.

Files under `.agents/skills/contextunity-acdd/references/` are compatibility
copies only. Prefer `.acdd/guidance/` when both exist.

## Design / contract

Before implementation, use `.acdd/guidance/evidence-routing.md`, load
[`contextunity-code-map`](../contextunity-code-map/SKILL.md), and fill the
Planner execution contract. Unresolved decision rows, duplicate authority, or
missing production callers block admission.

`contract-verify` is the independent `acdd-kilo` verifier child against the
Planner task and cited live paths. Settled Build review is `acdd-flow` Review
through adapter `finalReviewers`, not a historical review-host argv.

## Verification, review, and closure

Do not load `.acdd/guidance/testing.md` until a named gate is about to run.
Every pytest invocation uses the quiet narrow form in repository `AGENTS.md`.
Do not load review or handoff guidance until those gates are current.

Risk route is adapter `risk.localReviewWhen` plus `commands.build` /
`commands.handoff`. Durable, SQL, schema, or RLS claims require
`env CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push` when the adapter liveChecks
apply.

## Done

Only the guidance for the current lifecycle state was loaded; the production
slice is reachable through the composition root; persist and reread share one
canonical snapshot; prove-unchanged documentation remains honest; required
reviews and Planner status are current.
