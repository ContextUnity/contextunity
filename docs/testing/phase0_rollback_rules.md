# Phase 0 Rollback and Change Control Rules

This document specifies how changes to the Phase 0 doctrine (naming, authority, boundaries) are managed and rolled back.

## 1. Change Control Requirements
Any modification to Phase 0 artifacts must include:
- A documented reason for the shift.
- A scan of impacted downstream artifacts (e.g., if renaming a concept, all related `phase-*.md` documents must be updated).
- An update entry in `planner/roadmap/progression.md`.

## 2. Rollback Triggers
Roll back a Phase 0 change if:
- It introduces an unresolvable contradiction with the `ContextUnity_Manifest`.
- It breaks the `Source Authority Stack` (e.g., creating a local override that obscures a canonical rule).
- It creates a regression in Agent boundaries (e.g., accidentally permitting uncontrolled egress).

## 3. Rollback Procedure
1. Revert the markdown file to the previous stable commit.
2. Search and revert any downstream updates that applied the flawed rule.
3. Add a post-mortem note in `planner/roadmap/progression.md`.

## 4. Examples
- **Terminology Rollback:** If `ContextUnit` was mistakenly renamed to `PromptTask`, revert the `canonical_vocabulary.md` and run `git revert` on the associated commits.
- **Tenant Doctrine Change:** If a new tenant rule is added, it *must* immediately generate a follow-up ticket for Phase 1 to write a test asserting the new isolation boundary.
