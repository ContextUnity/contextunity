---
id: B-402
title: "Engram Path-Scope Least-Privilege RLS Isolation and Narrowing Selectors"
doc_type: contract
status: planned
services:
  - brain
  - shield
  - router
  - cli
  - core
release: "0.13"
owners:
  - packages/core/src/contextunity/core/tokens.py
  - packages/core/src/contextunity/core/sdk/search_scope.py
  - services/shield/src/contextunity/shield/scope_attenuation.py
  - services/brain/src/contextunity/brain/rls/
  - services/router/src/contextunity/router/cortex/scope_selector.py
  - packages/cli/src/contextunity/cli/commands/engram_scope.py
depends_on:
  - B-201
  - S-002
invariants:
  - "INV-ENGRAM-PATH-RLS-INTERSECT: Shield signs an immutable maximum SearchScope claim into attenuated Brain read tokens; Router and CLI selectors may narrow that scope (monotone depth reduction; tenant cannot widen non-tenant scope) while Brain installs the intersected boundary as transaction-local PostgreSQL RLS context across engrams and all child tables."
  - "INV-ENGRAM-PATH-RLS-FAILCLOSED: Connection pooling resets all transaction-local scope variables before reuse; missing, malformed, or widened scope claims fail closed across PostgreSQL RLS and SQLite application predicates."
---

# Engram Path-Scope Least-Privilege RLS Isolation and Narrowing Selectors

## Outcome and Purpose

Deliver path-level least-privilege isolation (`H-platform-engram-path-scope-rls-isolation`) across `Core`, `Shield`, `Brain`, `Router`, and `CLI` so two subtrees (`finance.*` vs `engineering.*`) within the same tenant, user, and project are fenced at both token-attenuation and PostgreSQL RLS levels.

---

## Tasks in this milestone

### task: shield-scope-claim-brain-path-rls-and-caller-narrowing

```yaml
task_ref: shield-scope-claim-brain-path-rls-and-caller-narrowing
target: "Bind immutable maximum SearchScope in Core/Shield tokens, enforce path-scope PostgreSQL RLS across the complete Engram aggregate + SQLite parity, and align Router/CLI narrowing selectors"
contract_revision: 2
depends_on:
  - B-201
  - S-002
tags: [default]
scope:
  - packages/core/src/contextunity/core/tokens.py
  - packages/core/src/contextunity/core/sdk/search_scope.py
  - services/shield/src/contextunity/shield/scope_attenuation.py
  - services/brain/src/contextunity/brain/rls/
  - services/router/src/contextunity/router/cortex/scope_selector.py
  - packages/cli/src/contextunity/cli/commands/engram_scope.py
  - services/brain/tests/test_engram_path_rls.py
  - services/shield/tests/test_search_scope_claim.py
  - services/router/tests/test_scope_selector.py
status: planned
invariants:
  - "INV-ENGRAM-PATH-RLS-INTERSECT"
  - "INV-ENGRAM-PATH-RLS-FAILCLOSED"
acceptance_criteria:
  - "GIVEN a Shield-attenuated token carrying a restricted maximum SearchScope subtree WHEN Router or CLI queries Engrams, Engram Views, or child revision/evidence/operation rows on PostgreSQL and SQLite THEN out-of-subtree rows are invisible at both app and Postgres RLS USING/WITH CHECK layers, and tenant/depth widening attempts fail closed."
  - "GIVEN pooled PostgreSQL connections reused across requests WHEN scope context is reset or omitted THEN queries deny access fail-closed."
subtasks:
  - subtask_ref: shield-max-search-scope-and-caller-selectors
    title: "Add non-widening maximum SearchScope claim in Core/Shield and remove any authorization-acting selector fields in Router/CLI"
  - subtask_ref: brain-engram-aggregate-path-rls
    title: "Install intersected transaction-local PostgreSQL RLS across engrams and all child tables with pool-reset and SQLite parity proofs"
```
