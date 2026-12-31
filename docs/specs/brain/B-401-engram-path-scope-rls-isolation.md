---
id: B-401
title: Engram Path-Scope Least-Privilege RLS Isolation and Narrowing Selectors
doc_type: contract
status: planned
services:
- brain
- shield
- router
- cli
- core
release: '0.13'
depends_on:
- B-201
- S-002
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/tokens.py
- packages/core/src/contextunity/core/sdk/search_scope.py
- services/shield/src/contextunity/shield/scope_attenuation.py
- services/brain/src/contextunity/brain/rls/
- services/router/src/contextunity/router/cortex/scope_selector.py
- packages/cli/src/contextunity/cli/commands/engram_scope.py
- services/shield/tests/test_search_scope_claim.py
- services/router/tests/test_scope_selector.py
- services/brain/tests/test_engram_path_rls.py
invariants:
- 'INV-ENGRAM-PATH-RLS-INTERSECT: Shield signs an immutable maximum SearchScope claim into attenuated Brain read tokens; Router and CLI selectors may narrow that scope (monotone depth reduction; tenant cannot widen non-tenant scope) while Brain installs the intersected boundary as transaction-local PostgreSQL RLS context across engrams and all child tables.'
- 'INV-ENGRAM-PATH-RLS-FAILCLOSED: Connection pooling resets all transaction-local scope variables before reuse; missing, malformed, or widened scope claims fail closed across PostgreSQL RLS and SQLite application predicates.'
---

# Engram Path-Scope Least-Privilege RLS Isolation and Narrowing Selectors

## Outcome and Purpose

Deliver path-level least-privilege isolation (`H-platform-engram-path-scope-rls-isolation`) across `Core`, `Shield`, `Brain`, `Router`, and `CLI` so two subtrees (`finance.*` vs `engineering.*`) within the same tenant, user, and project are fenced at both token-attenuation and PostgreSQL RLS levels.

This is the first slice of the `B-40x` band (Engram path-scope RLS). It
precedes [B-301](B-301-context-snapshot-backup-and-restore-proof.md) in `0.13`
so the snapshot reader is built against the final RLS model.

---

## Tasks in this milestone

### task: shield-max-search-scope-and-caller-selectors

```yaml
task_ref: shield-max-search-scope-and-caller-selectors
target: "Bind an immutable non-widening maximum SearchScope claim in Core/Shield tokens and align Router/CLI selectors to narrow-only behavior"
contract_revision: 3
depends_on:
  - S-002
tags: [default]
scope:
  - packages/core/src/contextunity/core/tokens.py
  - packages/core/src/contextunity/core/sdk/search_scope.py
  - services/shield/src/contextunity/shield/scope_attenuation.py
  - services/router/src/contextunity/router/cortex/scope_selector.py
  - packages/cli/src/contextunity/cli/commands/engram_scope.py
  - services/shield/tests/test_search_scope_claim.py
  - services/router/tests/test_scope_selector.py
status: planned
invariants:
  - "INV-ENGRAM-PATH-RLS-INTERSECT"
acceptance_criteria:
  - "GIVEN a Shield-attenuated token carrying a restricted maximum SearchScope subtree WHEN Router or CLI selectors request a deeper subtree THEN the narrowed scope is accepted, while a wider subtree or a tenant-level widening fails closed and no selector field acts as authorization."
subtasks:
  - subtask_ref: shield-max-search-scope-claim
    title: "Add the non-widening maximum SearchScope signed claim in Core and Shield attenuation"
  - subtask_ref: narrow-only-caller-selectors
    title: "Remove authorization-acting selector fields in Router/CLI and keep narrow-only selection"
```

### task: brain-engram-aggregate-path-rls

```yaml
task_ref: brain-engram-aggregate-path-rls
target: "Install the intersected SearchScope as transaction-local PostgreSQL RLS across engrams and all child tables with pool-reset and SQLite predicate parity"
contract_revision: 1
depends_on:
  - shield-max-search-scope-and-caller-selectors
  - B-201
tags: [default]
scope:
  - services/brain/src/contextunity/brain/rls/
  - services/brain/tests/test_engram_path_rls.py
status: planned
invariants:
  - "INV-ENGRAM-PATH-RLS-INTERSECT"
  - "INV-ENGRAM-PATH-RLS-FAILCLOSED"
acceptance_criteria:
  - "GIVEN a token restricted to a SearchScope subtree WHEN it queries Engrams, Engram Views, or child revision/evidence/operation rows on PostgreSQL and SQLite THEN out-of-subtree rows are invisible at both the application and the RLS USING/WITH CHECK layers."
  - "GIVEN pooled PostgreSQL connections reused across requests WHEN scope context is reset or omitted THEN queries deny access fail-closed."
subtasks:
  - subtask_ref: brain-engram-aggregate-rls-policies
    title: "Add transaction-local scope RLS policies across engrams and child tables"
  - subtask_ref: pool-reset-and-sqlite-parity
    title: "Prove pool reset and SQLite application-predicate parity"
```
