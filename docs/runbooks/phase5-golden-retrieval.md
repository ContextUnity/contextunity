# Phase 5 golden retrieval and Consolidation runbook

The Phase 5 golden path uses one exact tenant scope. It reads canonical
SearchCells, traverses current CellEdges, starts Brain-owned Consolidation,
executes the Worker activity path, reads the committed Engram and derived View,
and injects the result through Router GraphFirst retrieval.

## Search authorized Cells

Use `contextunity memory cells search --help` to inspect the canonical Cell
search command and its required selector options. Supply the required tenant
selector and query. Select `tenant`, `exact`, or `descendants` scope mode;
`exact` requires `--scope-path`, while `descendants` also requires
`--scope-max-depth`.

```bash
contextunity memory cells search \
  --tenant tenant-a \
  --query "deployment policy" \
  --scope-mode descendants \
  --scope-path project \
  --scope-max-depth 2 \
  --source-type documentation \
  --limit 10
```

The command forwards one bounded canonical `SearchCells` request to Brain. It
renders canonical Cells in order followed by exactly one terminal summary.
Use `--json` when automation needs the same ordered Cells and summary in JSON.
Brain verifies `brain:read` and the tenant selector against the bearer token
before use-case I/O. A rejected selector, credential, or RPC exits non-zero and
does not produce success data. A `gate_off` summary is a terminal policy result;
do not bypass it through another caller.

## Explain bounded retrieval

Use `contextunity memory retrieve --help` to inspect the canonical retrieval
options. The admitted command form requires `--explain` and never renders raw
context items, facts, or evidence references.

```bash
contextunity memory retrieve \
  --explain \
  --query "deployment policy" \
  --scope-mode exact \
  --scope-path project.release
```

Brain derives tenancy from the bearer token. The command renders the canonical
redacted explanation: a graph-first result or at most one vector fallback. An
unavailable result exits non-zero rather than becoming an empty success; a
degraded or `no_evidence` explanation remains distinct in the canonical output.

## Enable the production gates

Enable the exact Brain, Router, and Worker tenant policies before starting a
run. Gate outcomes remain owner-specific:

- Disabled Brain Consolidation or Worker Consolidation returns terminal
  `gate_off` and does not dispatch Worker activity work.
- Disabled Engram View leaves a canonical Engram eligible to commit, but its
  projection is unavailable.
- Disabled Router GraphFirst disables retrieval injection and Router uses its
  configured fallback path.
- Disabled CellEdges makes the typed edge APIs return their gate-off result.

Use the canonical operator command to start a bounded Consolidation request:

```bash
contextunity brain consolidate trigger --help
```

The request contains an authorized `SearchScope` and closed evidence references.
It does not accept Cell payloads, a Worker-generated scope, or a documentation
write credential.

## Verify the result

Read the Brain-owned run and the committed Engram through the canonical API or
CLI. A successful run has a committed Engram and, when the Engram View gate is
enabled, a projection tied to the same parent identity. A JSON `fallback_used`
projection is an accepted typed codec outcome when TOON cannot meet its savings
gate; it preserves the parent Engram and View identity. Router reads the one
composite Brain retrieval surface; it does not reconstruct a primitive
SearchCells, CellEdge, or Engram sequence locally.

Publish one bounded success record and one bounded no-evidence explanation
through the source-managed documentation lifecycle under the `_doc` tenant.
The writer needs a tenant-scoped `docs:write` token and uses
`IngestDocument` with the documentation source path. Replace the active source
revision with its expected revision when publishing both records for the same
path, then read both documentation Cells through `QueryCells`. Do not use
`UpsertCell` or raw Cell mutation for manifest-owned documentation. A user-bound
reader supplies its matching user ID to `QueryCells`; a tenant-wide read is
denied for that token.

## Fail closed

| Result | Operator action |
|---|---|
| successful `committed` | Read the persisted Engram and parent-pinned View, then verify Router `RetrieveContext`. |
| `gate_off` | Enable the owning policy only after confirming its tenant allowlist. Do not retry through another caller. |
| `no_change` / `no_evidence` | Record the terminal receipt and publish its distinct bounded `_doc` explanation. Supply current authorized evidence; do not create an Engram directly. |
| `review_required` | Resolve the stale, widened, or incompatible evidence reference and start a new bounded request. |
| Worker `failed` | Inspect the redacted Brain run and linked Worker fault evidence. Repair the owning dependency before retrying. |
| documentation write denied | Use a `_doc`-scoped `docs:write` token. A denied write leaves the source lifecycle unchanged. |
| JSON `fallback_used` | Treat insufficient TOON savings as an accepted typed JSON View outcome; retain the current parent Engram and View identity. |

Phase 7 owns WorkerTestMan and `TestRunRecord`. This runbook creates neither.
