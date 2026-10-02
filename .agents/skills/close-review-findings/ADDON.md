# ContextUnity Close-Review Add-On

Load this add-on after the global `close-review-findings` skill for findings in
the ContextUnity monorepo. It supplies repository routes and does not replace
the global attribution, invariant-clustering, regression, or closure procedure.

## Authority And Routes

1. Read the repository and owning package/service `AGENTS.md` files.
2. Read the current task scope and relevant accepted ADRs when the finding
   is task-bound. Live source and tests own runtime truth.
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
clause or accepted ADR, source owner and impact result, production caller,
focused regression, mutation check, and required review result. Findings that
contradict the approved plan or an explicitly deferred plan stay
`invalid` or `plan-deferred`; do not delete the required behavior.

Keep ContextUnity source, tests, and docs out of MemPalace corpus synchronization.
