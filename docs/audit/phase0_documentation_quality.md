---
title: "Phase 0 Documentation Quality Baselines"
doc_type: guide
---

# Phase 0 Documentation Quality Baselines

> Historical Phase 0 baseline. Current documentation rules are in
> [docs/AGENTS.md](../AGENTS.md).

Even though Phase 0 does not ship runtime code, its documentation must meet strict quality gates. Future phases will inherit this baseline.

## 1. Quality Gates

- **Canonical Naming:** All documents must strictly use terms defined in `canonical_vocabulary.md`. Ad-hoc naming is rejected.
- **Navigation Intactness:** All relative links between `.md` files must be valid. Broken links fail the documentation build.
- **Rescan Traceability:** Every new architectural decision must trace back to the `Source Authority Stack` and Phase 0 doctrine.

## 2. Testability of Documentation
Documentation changes must be inherently "testable":
- Code examples and configurations provided in markdown must be syntactically valid.
- Checklists must be unambiguous (verifiable boolean states).

## 3. Review Checklists
### Naming Search
- [ ] Have you verified that no legacy terms (e.g., Plugin or VectorDB) slipped into the text?
### Navigation Check
- [ ] Do all markdown links resolve correctly?
### Rescan Trace
- [ ] Does this document respect the Source Authority Stack without duplicating core rules?
