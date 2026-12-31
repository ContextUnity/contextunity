---
id: BKL-CORE-012
title: "Extension compatibility contract: supported platform range, import surface, and release migration notes"
doc_type: backlog
status: planned
services:
  - core
  - sdk
  - commerce
  - rag
kind: question
priority: high
problem: "Extension repositories (Commerce, Knowledge Base) pin platform versions by hand and import internal modules. P-205 moves clients into contextunity-sdk and removes extension concepts from Core, and B-002 removes MatchDuckDB, but no contract states which imports are public, which platform range an extension may declare, or where breaking changes are announced."
trigger: "When P-205 extracts the SDK (0.8), or earlier if an extension release breaks on a platform lockstep release."
depends_on:
  - P-205
owners:
  - docs/development/extension-compatibility.md
---

# Extension compatibility contract

Define in a new `docs/development/extension-compatibility.md`, linked from `docs/development/release.md`:

- The public import surface extensions may use (`contextunity.sdk`, Core
  contract modules) and everything that is internal.
- How an extension declares its supported platform range and how the platform
  CI checks known extensions against a release candidate.
- A per-release migration table (old import -> new import, removed RPCs, renamed
  manifest sections) that extension repositories follow.
- Where extension-owned manifest sections live after Core removes
  extension-specific concepts (P-205 `core-extension-concept-removal`).
