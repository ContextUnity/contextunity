---
id: B-502
title: Bidirectional Brain SQLite <-> PostgreSQL ContextSnapshot Migration and Historical Schema Retirement
doc_type: contract
status: planned
services:
- brain
- cli
release: '0.14'
depends_on:
- B-301
- B-201
- B-202
- B-401
- B-501
- S-302
guidance:
  hitl: pro
owners:
- services/brain/src/contextunity/brain/storage/migration/
- services/brain/src/contextunity/brain/backup/migrator.py
- packages/cli/src/contextunity/cli/commands/brain_migrate.py
- services/brain/tests/test_snapshot_migration.py
- tests/integration/brain/test_sqlite_postgres_migration.py
- services/brain/tests/test_schema_retirement.py
invariants:
- 'INV-BRAIN-MIGRATION-ATOMIC: Offline SQLite-to-PostgreSQL and PostgreSQL-to-SQLite Brain migrations run over the complete Brain schema inventory (including B-201 governance/threads, B-202 ContextRank/eval refs, B-401 Engram path-scope RLS, B-501 seeds/registry, and S-302 Brain retirement records), consume sealed ContextSnapshot/v1, commit into an empty target in one verified transaction, and verify canonical readback.'
- 'INV-BRAIN-HISTORICAL-RETIREMENT-SAFE: Legacy pre-CP-1 schema bridges and historical migration scripts are retired only after live bidirectional ContextSnapshot migration proves parity and explicit retention gates pass.'
---

# Bidirectional Brain SQLite <-> PostgreSQL `ContextSnapshot` Migration and Historical Schema Retirement

## Outcome and Purpose

Close Brain storage portability and schema cleanup in `0.14` (`CP-10B` M09, strictly after `B-201`, `B-202`, `B-301`, `B-401`, and the same-release Brain schema additions of [B-501](B-501-contextseed-universal-package-and-ecosystem-registry.md) (seeds, registry) and [S-302](../shield/S-302-tenant-erasure-authority.md) (`brain/retirement/`) freeze the complete Brain schema and RLS catalog): ship offline bidirectional SQLite ↔ PostgreSQL migrations over sealed `ContextSnapshot/v1`, then retire legacy pre-CP-1 historical rename bridges and superseded migration chains.

---

## Tasks in this milestone

### task: bidirectional-sqlite-postgres-snapshot-migration

```yaml
task_ref: bidirectional-sqlite-postgres-snapshot-migration
target: "Implement offline SQLite -> PostgreSQL and PostgreSQL -> SQLite Brain migrations over sealed ContextSnapshot/v1 across the complete Brain family and RLS catalog"
contract_revision: 3
depends_on:
  - B-301
  - B-201
  - B-202
  - B-401
  - B-501:brain-ecosystem-registry-and-lineage-view
  - S-302:brain-tenant-inventory-and-erasure-receipts
tags: [default]
scope:
  - services/brain/src/contextunity/brain/storage/migration/
  - services/brain/src/contextunity/brain/backup/migrator.py
  - packages/cli/src/contextunity/cli/commands/brain_migrate.py
  - services/brain/tests/test_snapshot_migration.py
  - tests/integration/brain/test_sqlite_postgres_migration.py
status: planned
invariants:
  - "INV-BRAIN-MIGRATION-ATOMIC"
acceptance_criteria:
  - "GIVEN a stopped SQLite or PostgreSQL Brain database WHEN migrated via ContextSnapshot/v1 into an empty target backend THEN all memory, governance, ProblemThread, ContextRank, tombstone, and Engram path-scope RLS structures round-trip atomically with verified canonical readback."
  - "GIVEN a non-empty target database, partial failure, or invalid snapshot digest WHEN migration runs THEN target remains untouched and fails closed."
subtasks:
  - subtask_ref: sqlite-to-postgres-migration
    title: "Implement atomic SQLite -> PostgreSQL offline ContextSnapshot migration and live PostgreSQL RLS readback proof"
  - subtask_ref: postgres-to-sqlite-migration
    title: "Implement atomic PostgreSQL -> SQLite offline ContextSnapshot migration and CLI command"
```

### task: historical-brain-schema-and-migration-retirement

```yaml
task_ref: historical-brain-schema-and-migration-retirement
target: "Retire obsolete historical Brain pre-CP-1 rename bridges and superseded migration chains after live bidirectional parity proof"
contract_revision: 2
depends_on:
  - bidirectional-sqlite-postgres-snapshot-migration
tags: [default]
scope:
  - services/brain/src/contextunity/brain/storage/migration/
  - services/brain/tests/test_schema_retirement.py
status: planned
invariants:
  - "INV-BRAIN-HISTORICAL-RETIREMENT-SAFE"
acceptance_criteria:
  - "GIVEN bidirectional ContextSnapshot migration passing live SQLite and PostgreSQL gates WHEN historical rename shims and legacy migration chains are removed THEN fresh initialization and snapshot restore pass cleanly with zero dead legacy table references."
subtasks:
  - subtask_ref: retire-legacy-brain-migrations
    title: "Remove obsolete pre-CP-1 rename bridges and superseded migration scripts with fresh-schema verification"
```
