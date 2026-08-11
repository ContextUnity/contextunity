# Cell-source migration and purge

This runbook covers the irreversible `0031_cell_source_lifecycle` release and
operator-authorized source purge. Never run these steps as a normal restart.

## Preflight

- Confirm this development-only clean-start target contains no production data.
  This cutover does not create, retain, restore, or require a backup and does
  not preserve legacy documentation data.
- Confirm the release contains migration `0031_cell_source_lifecycle` and the
  canonical `IngestDocument`/`DeleteDocument` wire.
- Run the repository residual gate. Any legacy document RPC, direct Cell/vector
  writer, compatibility alias, or ambiguous legacy provenance blocks release.
- Rediscover and normalize the complete configured Forge source set. A missing,
  changed, inaccessible, empty, duplicated, or invalid source blocks release.
- Run required live PostgreSQL/RLS/migration tests without skips.

Do not expose a DSN in a command, log, report, or shell history.

## Atomic release

From `contextunity/infrastructure` run:

```bash
./scripts/deploy.sh canonical-document-cutover
```

The named playbook owns the order:

1. stop Brain and all installed Forge document writers;
2. stage the release while restart handlers are disabled;
3. reject deployed legacy writer symbols;
4. require and apply edited migration `0031_cell_source_lifecycle` with the
   encrypted Brain PostgreSQL credential;
5. start Brain and require its named standard gRPC health service to report
   `SERVING`;
6. start Forge HTTP and durable jobs and verify both processes;
7. resume traffic only after all checks pass.

Partial host limits are rejected. On any preflight, migration, startup, or
verification failure, keep writers stopped. If Forge verification fails after
Brain starts, the playbook stops Brain again. There is no dual-writer,
mixed-version fallback, backup restore, or legacy-data recovery path. Correct
the release or clean the development database, then rerun the complete cutover.

The supported full-stack Compose entrypoint is `./scripts/cu-docker.sh start`.
It first stops every existing Brain and Forge document writer and proves none
remain running. Only then may `forge-document-preflight` complete before
`brain-migrate`; Brain waits for migration completion and health, and the Forge
processes start afterward. Direct `docker compose up` is reserved for the
documented infrastructure-only services because Compose dependencies cannot
quiesce containers that were already running.

## Purge

Logical delete is the default destructive operation. Purge additionally requires:

- token permission `brain:purge` alongside normal write authorization;
- operator setting `source_purge_enabled=true`;
- exact current revision CAS;
- a bounded complete Brain-owned dependency inventory;
- `PurgeDecision=allow`.

`deny`, `unknown`, timeout, overflow, or incomplete inventory fails closed and
must leave source state, revisions, manifest, Cells, embeddings, edges, and replay
state unchanged. A permitted purge deletes Brain-owned dependents child-first and
retains the source tombstone. It never deletes external CAS objects or implements
future governance/hold policy.

## Diagnostics

- Stale CAS: refresh the producer's immutable receipt; never query or patch a
  mutable Brain head from Forge.
- Receipt conflict: compare operation ID and complete result fields; do not
  overwrite the append-only Forge receipt.
- Currentness failure: inspect source state, current revision, manifest member,
  Cell provenance, and content hash as one invariant.
- RLS mismatch: reproduce with the application role and exact tenant/user
  settings. An admin-role success is not parity evidence.
- Failed migration or verification: preserve the first error and all receipts,
  leave writers stopped, and investigate offline.
