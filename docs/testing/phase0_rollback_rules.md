---
title: "Phase 0 Rollback and Change Control Rules"
doc_type: contract
---

# Phase 0 Rollback and Change Control Rules

> Historical doctrine. Current changes are recorded in the current work record.

This document specifies how changes to the Phase 0 doctrine (naming, authority, boundaries) are managed and rolled back.

## 1. Change Control Requirements
Any modification to Phase 0 artifacts must include:
- A documented reason for the shift.
- A scan of impacted downstream artifacts (e.g., if renaming a concept, all related `phase-*.md` documents must be updated).
- An update in the current work record.

## 2. Rollback Triggers
Roll back a Phase 0 change if:
- It introduces an unresolvable contradiction with the typed project-manifest
  contract documented in [Manifest v1alpha8 Migration](../architecture/manifest-v1alpha8-migration.md).
- It breaks the `Source Authority Stack` (e.g., creating a local override that obscures a canonical rule).
- It creates a regression in Agent boundaries (e.g., accidentally permitting uncontrolled egress).

## 3. Rollback Procedure
1. Identify the last stable authority and the exact affected change.
2. Revert or correct downstream applications using an operator-approved version
   control change; do not discard unrelated working-tree edits.
3. Add the reason, impact, and verification to the current work record.

## 4. Examples
- **Terminology Rollback:** If `ContextUnit` was mistakenly renamed, restore the
  canonical vocabulary and all affected callers/contracts in one reviewed change.
- **Tenant Doctrine Change:** If a new tenant rule is added, it *must* immediately generate a follow-up ticket for Phase 1 to write a test asserting the new isolation boundary.
