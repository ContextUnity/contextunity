---
name: contextunity-acdd
description: "ContextUnity adapter for ACDD v1: select one lifecycle reference at a time, complete G0 before edits, and close through evidence-bound testing and review."
---

# ContextUnity Adapter

Use this adapter after loading `acdd-workflow` through the workspace binding. Detailed
procedures live in `references/`; load the smallest current-state section or
reference, never the whole lifecycle bundle.

## 1. Always-on boundaries

1. Load workspace, repository, and owning package/service `AGENTS.md` files.
2. Run commands from the owning Git repository.
3. Planner owns scope/status/evidence; live code, contracts, and tests own
   runtime truth.
4. Keep one task per session. Preserve unowned dirty-worktree changes and obtain
   explicit user approval before commit, push, checkout, or restore.
5. A task that selects `acdd/v1` follows the core profile and requires an
   independent `architecture/v1` PASS before implementation. Historical legacy
   tasks keep their declared G0 acceptance rule. Production code, tests, proto,
   config, and manifests remain prohibited until that task-specific gate passes.

## 2. Just-in-time reference contract

Choose from the table below based on the **current lifecycle state**. Do not read
`skill-routing.md` for normal routing; it is a compatibility index for humans and
legacy callers. Do not preload a later-state reference “for awareness”.

| Current state | Load now | Do not load yet |
|---|---|---|
| Discover/select task | No ContextUnity procedure reference | G0, testing, review, handoff |
| Activate / collect G0 evidence | `evidence-routing.md`; load `evidence-freshness.md` only on an actual disagreement | testing, review, handoff |
| Design new feature/product flow | `acdd.md` | testing, review, handoff |
| Diagnose bug/regression | generic plugin `diagnose`; `diagnosis.md` only if ContextUnity-specific isolation is needed | testing, review, handoff |
| Required test failure, flake, warning, timeout, process/suite-order disagreement | `test-failure-recovery.md` | testing/release, review, handoff |
| Contract/type/config seam | `contract-boundaries.md` | testing, review, handoff |
| Architecture/control-plane/persistence/async risk | `architecture-review.md` as the primary procedure or one support | testing, review, handoff |
| Authz/Shield/security contour | `security.md` as one support | testing, review, handoff |
| Red/green implementation | generic plugin `tdd`; load `documentation.md` only for the named documentation contract or a detected documentation finding | release/review/handoff |
| Documentation contract, stale/unclear/duplicate docs, or retrieval miss | `documentation.md` | testing, review, handoff |
| Component/compositional/release gates | `testing.md` | review and handoff |
| Local or multi-model review | `review.md` | handoff |
| Closure/checkpoint | `handoff.md`; load operations/docs references only for an actually changed derived surface | none |

Loading rules:

- Select one primary procedure and at most two domain supports.
- Prefer a requested heading/line range over a full reference. If `skill_read`
  returns an index, request only the needed section/subtree; otherwise use a
  bounded `ctx_read` range around the named heading.
- Load a reference once per lifecycle state. Re-read only when its file changed
  or contradictory evidence requires its specific freshness section.
- A link inside a reference is not an instruction to recursively load it. Follow
  it only when its stated trigger occurs.
- Record unavailable evidence; never replace a failed semantic/structural query
  with broad workspace grep.

## 3. G0 and implementation

At G0, use `evidence-routing.md` and exactly one task procedure. Fill the Planner
execution contract, typed matrices, proof IDs, generated review scope, exact gate
commands, and tool evidence. Unresolved decision rows, duplicate authority,
missing production callers, or a missing independent `architecture/v1` PASS
blocks profile-task edits. A historical legacy task may use only the acceptance
mode its declared contract allowed. Never auto-escalate G0 to `pi_review_agents`
or a separate process/session.

After G0, use focused red-green-refactor. Before `edit`, fresh-read the smallest
owning range. Bound search to one repository/subtree and at most 20 results;
after a miss, widen one dimension with a recorded reason. Use small unique edit
matches and rebuild a stale patch after any mismatch.

Load operational references only on their trigger:

- Forge/doc queue work → `operations-forge.md` plus
  `concurrency-and-queues.md` when a queue/supervisor is touched.
- Docker/Compose → `operations-docker.md`.
- Documentation contract, detected documentation finding, generated API/repo map, or docs refresh → `documentation.md`.
- Dual-repo commit preparation after user approval → `commit-workflow.md`.
- Product-specific seams → one file under `references/workflows/`.

## 4. Verification, review, and closure

Do not load `testing.md` until a component, compositional, static, or release gate
is about to run. Do not load `review.md` until the intended diff and required
gates are stable. Do not load `handoff.md` until closing or checkpointing.

Risk route:

```text
standard: focused → component/static → exact gate → local review → handoff
high-risk: focused/compositional → combined/exact → local review → fixes/gates
           → user-approved pi-review-agents → differential → handoff
```

Any accepted finding or changed code/test/config/generated/dependency input
invalidates the affected receipt and requires its declared regression gate.
A no-op review does not justify rerunning an unchanged exact gate.
Before invoking `pi-review-agents`, Herdr/multi-model review, retries, another
model/reasoning configuration, or a separate process/session, obtain explicit
user approval. Generic “continue” is not approval. If an approved
`pi-review-agents` run is unavailable, do not retry or substitute another heavy
mechanism without renewed approval. A bounded primary `code-review` may be used
without claiming a runner differential; record any user-accepted residual
review-mechanism risk. No review waiver can replace failed tests, missing
runtime/security evidence, or known blockers.

## Done

Only the reference for the current lifecycle state was loaded; the production
slice is reachable; negative/compositional evidence and required reviews are
current; blockers and Planner status are honest.
