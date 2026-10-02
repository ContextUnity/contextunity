---
title: "Independent Review"
doc_type: contract
---

# Independent Review

## Review authority

Reviewers evaluate the settled implementation against an approved architecture
plan; they do not choose architecture, authority, persistence, security, or
public-contract changes.

## Finding evidence

Freeze the base SHA, head SHA, and changed paths before launch. A finding states
severity, path, line, reachable scenario, violated invariant, and proof gap.
Synthesize findings by canonical owner once. Valid implementation defects return
to the builder; an architecture question requires an explicit user decision.

## Repair verification

Review does not replace runtime, negative, parity, live-storage, or release-gate
evidence. Preserve the raw review result and rerun affected review scope after a
repair.
