---
id: BKL-BRAIN-006
title: "pg0 Embedded PostgreSQL as Alternative Local Brain Backend"
doc_type: backlog
status: planned
services:
  - brain
  - cli
kind: idea
priority: low
problem: "Maintaining strict SQLite vs PostgreSQL storage parity (RLS, ltree, pgvector, FTS) across 8+ duplicated store modules carries ongoing maintenance cost; an embedded Postgres runtime (pg0) could unify local and production SQL."
trigger: "Evaluate if pg0 packaging (with pgvector/ltree) becomes lightweight and reliable enough on Linux/macOS to simplify local-prod Brain parity."
depends_on:
  - B-502
---

# `pg0` Embedded PostgreSQL as Alternative Local Brain Backend

## Idea Summary

Evaluate running an embedded PostgreSQL (`pg0`) instance for `contextunity local up` as an optional or future replacement for `SqliteBrainStore`, potentially eliminating SQLite↔Postgres dialect divergence (RLS, `ltree`, `pgvector`, `tsvector`) while keeping zero external Docker setup for developers.
