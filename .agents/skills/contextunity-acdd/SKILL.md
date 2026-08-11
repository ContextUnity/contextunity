---
name: contextunity-acdd
description: >-
  ContextUnity implementation procedure for acdd/task/v1: select one lifecycle
  reference at a time, pass design/contract before edits, and close through
  evidence-bound testing and review.
---

# ContextUnity Adapter

Use this procedure with [`acdd/AGENTS.md`](../../../../acdd/AGENTS.md) and the
ContextUnity implementation/review adapters. Detailed procedures live in
`references/`; load the smallest current-state section or reference, never the
whole lifecycle bundle.

## 1. Always-on boundaries

1. Load workspace, repository, and owning package/service `AGENTS.md` files.
2. Run commands from the owning Git repository.
3. Planner owns scope/status/evidence; live code, contracts, and tests own
   runtime truth.
4. Keep one task per session. Preserve unowned dirty-worktree changes and obtain
   explicit user approval before commit, push, checkout, or restore.
5. A task that selects `acdd/task/v1` must pass `design/v1` and `contract/v1`
   before production code, tests, proto, config, or manifests. Closed historical
   tasks may still use legacy gate labels; reopen onto `acdd/task/v1`.

## 2. Just-in-time reference contract

Choose from the table below based on the **current lifecycle state**. Do not read
`skill-routing.md` for normal routing; it is a compatibility index for humans.
Do not preload a later-state reference “for awareness”.

| Current state | Load now | Do not load yet |
|---|---|---|
| Discover/select task | No ContextUnity procedure reference | design/contract evidence, testing, review, handoff |
| Activate / collect design–contract evidence | `evidence-routing.md`; load `evidence-freshness.md` only on an actual disagreement | testing, review, handoff |
| Design new feature/product flow | `acdd.md` | testing, review, handoff |
| Diagnose bug/regression | generic plugin `diagnose`; `diagnosis.md` only if ContextUnity-specific isolation is needed | testing, review, handoff |
| Required test failure, flake, warning, timeout, process/suite-order disagreement | `test-failure-recovery.md` | testing/release, review, handoff |
| Contract/type/config seam | `contract-boundaries.md` | testing, review, handoff |
| Architecture/control-plane/persistence/async risk | `architecture-review.md` as the primary procedure or one support | testing, review, handoff |
| Authz/Shield/security contour | `security.md` as one support | testing, review, handoff |
| Red/green implementation | generic `tdd`; load `documentation.md` only for the named documentation contract or a detected documentation finding | review/handoff |
| Documentation contract, stale/unclear/duplicate docs, or retrieval miss | `documentation.md` | testing, review, handoff |
| Component/compositional/release gates | `testing.md` | review and handoff |
| Local or multi-model review | `review.md` | handoff |
| Closure/checkpoint | `handoff.md`; load operations/docs references only for an actually changed derived surface | none |

Loading rules:

- Select one primary procedure and at most two domain supports.
- Prefer a requested heading/line range over a full reference.
- Load a reference once per lifecycle state. Re-read only when its file changed
  or contradictory evidence requires its specific freshness section.
- A link inside a reference is not an instruction to recursively load it.
- Record unavailable evidence; never replace a failed semantic/structural query
  with broad workspace grep.

## 3. Design / contract and implementation

Before implementation, use `evidence-routing.md`, load
[`contextunity-code-map`](../contextunity-code-map/SKILL.md), and select exactly
one task procedure. Use Forge `code_map_query` for ContextUnity ownership,
boundaries, reverse impact, and dependency paths — **before** planning edits, to
falsify false premises about owners/callers. Fill the Planner execution
contract, typed matrices, proof IDs, generated review scope, exact gate
commands, and tool evidence. Unresolved decision rows, duplicate authority, or
missing production callers block edits until `design/v1` and `contract/v1` pass
via [`acdd/AGENTS.md`](../../../../acdd/AGENTS.md).

`contract-verify` runs against the Planner task document **and** cited live
paths under this monorepo (`chain-coverage`). Host: open both trees for read,
create `reviewerSessionUuid`, use the Planner `contract-verify` adapter,
register with `acdd review`. Do not treat separate git roots as a missing single
Pi dirty-tree route. Code review of the settled Build tree is `review/v1` here
after Build.

After contract PASS, use focused red-green-refactor (`build/v1`). Before `edit`,
fresh-read the smallest owning range. Bound search to one repository/subtree and
at most 20 results; after a miss, widen one dimension with a recorded reason.

Load operational references only on their trigger:

- Forge/doc queue work → `operations-forge.md` plus
  `concurrency-and-queues.md` when a queue/supervisor is touched.
- Docker/Compose → `operations-docker.md`.
- Documentation contract, detected documentation finding, generated API/repo map, or docs refresh → `documentation.md`.
- Dual-repo commit preparation after user approval → `commit-workflow.md`.
- Product-specific seams → one file under `references/workflows/`.

## 4. Verification, review, and closure

Do not load `testing.md` until a component, compositional, static, or release gate
is about to run. Every pytest invocation uses the quiet narrow form in
[`AGENTS.md` → Test invocation](../../../AGENTS.md#test-invocation-always)
(`-q --tb=line`; `--lf -q --tb=short` only after fail). Do not load `review.md`
until the intended diff and required gates are stable. Do not load `handoff.md`
until closing or checkpointing.

Risk route:

```text
standard: focused → component/static → exact gate → local review
          → .acdd/review.yaml (pi-review start) → handoff
high-risk: focused/compositional → combined/exact → local review → fixes/gates
           → .acdd/review.yaml (pi-review start) → re-review → handoff
```

Before local review, run bounded `code_map_query(operation="diff-impact",
profile="release")` against the caller-owned changed set and reconcile its exact
owners, risk reasons, and recommended gates with the declared review scope.

Any accepted finding or changed code/test/config/generated/dependency input
invalidates the affected receipt and requires its declared regression gate.
Terminal `review/v1` uses [`.acdd/review.yaml`](../../../.acdd/review.yaml)
exactly — write the request JSON, run that `argv`, verify status artifacts
(`references/review.md`). Do not invent `pi --print` / `pi-review --print` or
search the tree for a launcher. Follow one lineage until terminal; after
accepted fixes, launch a new independent review. Optional durable reports may be
filed under `audit/reviews/` during review/handoff — not a separate gate.

## Done

Only the reference for the current lifecycle state was loaded; the production
slice is reachable; negative/compositional evidence and required reviews are
current; blockers and Planner status are honest.
