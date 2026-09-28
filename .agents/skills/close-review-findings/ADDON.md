# ContextUnity Close-Review Add-On

Load this add-on after the global `close-review-findings` skill for findings in
the ContextUnity monorepo. It supplies repository routes and does not replace
the global attribution, invariant-clustering, regression, or closure procedure.

## Authority And Routes

1. Read the repository and owning package/service `AGENTS.md` files.
2. Read the active Planner task and approved architecture plan when the finding
   is task-bound. Planner owns scope and evidence state; live source and tests
   own runtime truth.
3. Use the direct read-only `reviewer` agent and
   [independent review](../../../docs/testing/independent-review.md) for a
   frozen diff; do not invent task authority.
4. Locate the owning source and current callers, then validate exact syntax
   and runtime wiring in live files. Record inspection gaps before closure.
5. Run the focused test command from the repository `AGENTS.md`. Escalate only
   to the named component, compositional, or pre-push gate justified by the
   affected boundary.

## Closure Evidence

For each ContextUnity owner-cluster, record the approved architecture-plan
clause or Planner authority, source owner and impact result, production caller,
focused regression, mutation check, and required review result. Findings that
contradict the approved plan or an explicitly deferred plan stay
`invalid` or `plan-deferred`; do not delete the required behavior.

Do not sync ContextUnity source, tests, or docs into MemPalace. Planner-only
MemPalace sync remains a Planner repository procedure.
