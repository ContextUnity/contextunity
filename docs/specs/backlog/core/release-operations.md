---
id: BKL-CORE-014
title: "Release operations: signed artifacts, image publishing, changelog, and release checklist"
doc_type: backlog
status: planned
services:
  - core
  - sdk
  - cli
kind: idea
priority: medium
problem: "Lockstep releases are documented in docs/development/release.md, but no milestone owns signed wheel and image publishing, SBOMs, a generated changelog from milestone receipts, or a release checklist that runs the P-303 gates before tagging."
trigger: "Before the first public PyPI release of the umbrella contextunity package (P-205, 0.8)."
depends_on:
  - P-205
  - P-302
owners:
  - docs/development/release.md
---

# Release operations

Candidate scope:

- Signed wheels and container images with pinned bases (P-302 pins the bases).
- SBOM generation and vulnerability scan gate.
- Changelog assembled from delivered milestone receipts.
- A release checklist that runs `acdd validate`, the pre-push gate, and the
  P-303 parity and baseline gates before a tag.
