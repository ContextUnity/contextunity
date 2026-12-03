---
title: "Router FaultSpool runbook"
doc_type: guide
---

# Router FaultSpool runbook

`FaultSpool` is Router-instance-local SQLite/WAL delivery durability for typed
Universal Debug Bus (UDB) failures. Each Router process uses its configured
local root for delivery persistence and replay.

## Enable or migrate

1. Leave `CU_ROUTER_UDB_ENABLED` off until the Brain UDB gate is available.
2. On the Router instance, configure a private durable local root under the
   service account (the development default is `.contextunity/fault-spool`).
   Use a durable local filesystem for that Router process.
3. Set `CU_ROUTER_UDB_ENABLED=true` and
   `CU_ROUTER_UDB_FAULT_SPOOL_ENABLED=true`. Router rejects an enabled UDB
   configuration without its local spool; it never falls back to mutable UDB
   JSONL.
4. To reconcile a historical Router UDB JSONL fallback, set
   `CU_ROUTER_UDB_FAULT_SPOOL_LEGACY_IMPORT_PATH` to one operator-controlled
   source. The source is rechecked safely and imported idempotently on startup;
   only exact typed Router UDB envelopes are accepted. Generic Worker DLQ JSONL
   is not an import source. Invalid rows are quarantined only by digest and
   reason code.
5. Start Router. A malformed, oversized, symlinked, non-regular, group/world
   writable, or traversing source fails startup before the Router port is bound.
   Correct the operator configuration or preserve the original file and remove
   the import setting; do not edit the source in place while Router is starting.

Normal direct UDB acknowledgement creates no spool row. After an unavailable
UDB delivery, Router appends the closed typed occurrence or recovery evidence
before returning its documented degraded product result. The same Router process
runs bounded replay with tenant-attenuated service authority.

## Inspect and operate

Use a token with `admin:read` for state. The CLI exposes only the read
commands:

```bash
contextunity fault-spool status --json
contextunity fault-spool list --limit 20 --json
```

Mutations require `admin:write` and are available only as Router gRPC RPCs
through the SDK
[`RouterClient`](../../packages/core/src/contextunity/core/sdk/clients/router/async_client.py)
methods `replay_fault_spool` (`ReplayFaultSpool`), `discard_fault_spool_record`
(`DiscardFaultSpoolRecord`, with record id, disposition id, and reason code),
and `purge_fault_spool_terminal_records` (`PurgeFaultSpoolTerminalRecords`).
The `contextunity` CLI has no replay, discard, or purge command.

`status`/`list` and Forge's `fault-spool-status`/`fault-spool-records` display
only bounded projections: no tenant IDs, delivery payload, filesystem path,
raw prompt, response, secret, or remote exception text. Forge is intentionally
read-only; it cannot replay, discard, or purge.

- `pending`: wait for the runner or request one bounded replay batch
  (`ReplayFaultSpool`).
- `poison`: inspect its bounded code/attempt metadata. Preserve it unless an
  authorized policy decision supplies an operator disposition receipt.
- `replayed`: Brain returned the typed `DebugCase` receipt. It will not replay.
- `discarded_by_policy`: an authorized operator stopped replay and the row keeps
  its disposition receipt.

## Retention and capacity

The C0 `terminal_retention_seconds` applies only to `replayed` and
`discarded_by_policy` records. `PurgeFaultSpoolTerminalRecords` records an immutable
actor/time/retention/batch receipt and removes at most one C0 batch of aged
terminal rows. Pending and poison rows are never deleted by retention. The
retention receipt table is itself bounded by C0.

If status is `near_limit` or `full`, first restore Brain UDB availability and
replay safely. Do not delete SQLite, WAL, SHM, or JSONL files manually. If an
item is truly non-replayable, use the explicit authorized
`DiscardFaultSpoolRecord` RPC;
only then can normal terminal retention remove it. A full spool fails a new
append closed and preserves prior deliveries.

## Rollback and incident handling

To stop new UDB production, set `CU_ROUTER_UDB_ENABLED=false` and deploy/restart
Router. This stops the replay runner but preserves the local SQLite/WAL rows
for later recovery. Do **not** set UDB enabled while disabling FaultSpool: the
configuration is intentionally rejected to prevent reopening the legacy mutable
JSONL fallback.

Before a host replacement, preserve the Router-owned spool root with its
owner-only permissions and restore it to the replacement Router instance as a
single-writer handoff. There is no multi-node or node-loss durability guarantee.
After recovery, re-enable both gates and inspect before replaying. Escalate
unexpected `udb.authorization_denied`, malformed, or persistent poison codes
with the associated bounded operator receipt and Router instance identity, not
with raw payloads.
