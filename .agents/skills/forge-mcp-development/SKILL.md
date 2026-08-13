---
name: forge-mcp-development
description: Run and operate ContextUnity Forge MCP and Forge CLI for agent-assisted development. Use when configuring the shared local MCP runtime, querying the _doc tenant, queueing documentation refresh, running the durable CLI worker, or checking documentation sources, staleness, and statistics.
---

# Forge MCP Development

## Start the correct runtime

- Codex/IDE automatic lifecycle (STDIO): configure `contextunity local mcp`.
  Concurrent sessions borrow one managed Brain on `forge.mcp_brain_port`
  (default `50151`); the final live borrower stops it. The default lease path
  is a shared per-user directory beneath the system temporary root, deliberately
  independent of `XDG_RUNTIME_DIR`, so Codex and Grok discover the same managed
  Brain. Set `CU_FORGE_MCP_RUNTIME_BASE_DIR` only to choose an explicit shared
  alternative.
- All Forge processes in that runtime share aggregate admission defaults of 12
  tool calls, 2 heavy subprocess/static-proof calls, and 4 workspace-event
  long-polls. Tune them with `forge.mcp_capacity_global`,
  `forge.mcp_capacity_heavy`, and `forge.mcp_capacity_long_poll`; incompatible
  borrowers fail before serving tools. `FORGE_MCP_CAPACITY` is retryable with
  bounded jitter and does not require reconnecting the MCP channel.
- Manual HTTP: run `contextunity local mcp --http`, then connect to `http://127.0.0.1:8301/mcp`. HTTP calls require the bearer configured in `CU_FORGE_MCP_BEARER`; `FORGE_DOCS_SERVICE_BEARER` is a worker-only documentation-writer credential.
- Full local platform/TUI: run `contextunity local up` with a separate `contextunity tui`. Its normal Brain endpoint is separate from the dedicated MCP endpoint.
- STDIO requires no user/operator credential. The CLI owns one mode-`0600`,
  endpoint-scoped runtime signing secret and mints only a bounded `_doc` service
  bearer. Only managed Brain receives the secret; Forge/workers receive the
  bearer, and the launcher exits five minutes before expiry for a clean
  host-managed restart. Forge itself never mints.
- The MCP launcher supervises a sanitized documentation jobs-worker subprocess.
  The worker calls the managed Brain through gRPC; only Brain opens
  `CU_BRAIN_SQLITE_PATH`.

Codex project config:

```toml
[mcp_servers.contextunity]
command = "uv"
args = ["run", "contextunity", "local", "mcp"]
cwd = "/absolute/path/to/ContextUnity/contextunity"
startup_timeout_sec = 20
tool_timeout_sec = 180
```

Codex starts STDIO servers with the session. HTTP `url` configuration does not start the server.

### Worktree-local Kilo runtime

Run Forge MCP from the worktree checkout without loading the canonical checkout's
`.env`. Local stdio trusts the OS user and must not require
`CU_PLATFORM_SECRET`, `CU_TOKEN`, or operator profile credentials. Defaults use
a shared per-user Brain lease and runtime directory; worktree isolation is not
implicit. Give every concurrently active worktree its own Brain SQLite path,
loopback port, and MCP runtime base directory so its lease and write contract
cannot collide with the canonical checkout or another worktree.

Before starting Kilo in a new worktree, install the complete local vector
runtime without pruning other workspace packages:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv sync --all-packages --extra local-vectors
```

Use a worktree-local `.kilo/kilo.json` entry shaped like this, replacing the
paths, port, and slug with values unique to that worktree:

```json
{
  "mcp": {
    "contextunity": {
      "type": "local",
      "command": [
        "uv", "run", "--directory", "/absolute/worktree/path",
        "contextunity", "local", "mcp"
      ],
      "environment": {
        "CU_BRAIN_SQLITE_PATH": "/home/user/.contextunity/brain_mcp_<worktree>.sqlite3",
        "CU_FORGE_MCP_BRAIN_PORT": "<unique-loopback-port>",
        "CU_FORGE_MCP_RUNTIME_BASE_DIR": "/tmp/contextunity-<worktree>",
        "FORGE_WORKSPACE_ROOT": "/absolute/worktree/path"
      },
      "enabled": true,
      "timeout": 60000
    }
  }
}
```

Do not use `--env-file` here. If startup reports missing `sqlite-vec`,
`onnxruntime`, `huggingface_hub`, or `tokenizers`, the worktree environment was
synced without `--extra local-vectors`; fix the environment rather than
disabling MCP embedding enrichment.

## Select documentation sources

Never add source-path constants in Forge. Resolve paths relative to `FORGE_WORKSPACE_ROOT` and keep them inside that root.

Queue the smallest admissible supported source path through the operational CLI:

```bash
contextunity-forge docs refresh \
  --path docs/runbooks/forge-provisioning.md
```

Choose the smallest roots relevant to the task. Use `FORGE_DOC_ROOTS` only for
stable operator defaults; explicit CLI `--path` values override them for one
refresh. Only `.md`, `.py`, `.proto`, `.yaml`, and `.yml` sources are accepted;
symlinks, traversal, and oversized files fail closed.

The command queues the refresh and returns a job ID immediately.
`contextunity local mcp` processes queued refreshes automatically. Accepted
refreshes are fire-and-forget. Use `get_doc_job_status` or
`contextunity-forge docs status JOB_ID` only after an error or suspected stall. Use
`contextunity-forge jobs worker --once` only when no MCP supervisor is running.
Use `--force` once after upgrading an older index to backfill embeddings.
After refresh, require representative `search_docs` results to have non-zero
scores and the expected current `revision_id`. A zero-result search reports no
ranked current record, not a `missing` index state; after an accepted refresh,
diagnose the MCP lifecycle, worker, or embedding capability. Planner/source
files remain authority over indexed BrainCells.

## MCP tools

- Docs: local stdio `search_docs(query, limit)` and
  `get_doc(source_path, offset, limit)` read canonical current source records;
  `enqueue_doc_refresh` and `get_doc_job_status` maintain queue metadata. Status
  is diagnostic, not a mandatory enqueue follow-up.
- Code inspection: use `code_map_inspect` for one exact current symbol when a
  review needs digest-verified bounded source, direct relationships, and direct
  or shortest exact indirect test evidence. Indirect evidence is compact and
  capped while reporting its total and truncation state. The source remains
  live checkout authority; stale digest mismatches fail closed instead of
  returning a snippet.
- Structural exploration: use `ast_grep_search` with either a raw pattern or
  the closed `call`/`function`/`class` construct shorthand. When the Code Map is
  current, each match includes its smallest exact enclosing Python symbol for a
  direct follow-up with `code_map_inspect`. Use `discover` for bounded searches
  across symbol names, parameter names, qualified calls, decorators, and string
  literal terms indexed without storing complete source bodies.
- Architecture: use `code_map_overview` for component/module topology,
  exact/high-confidence cross-component boundaries, fan-in/fan-out hotspots,
  direct-test coverage, heuristic-edge concentration, and module import cycles.
  Follow a `directly_untested` hotspot with `code_map_inspect` before concluding
  that no indirect regression evidence exists.
- Expert graph analysis: use local-only `code_map_analyze` for one bounded
  read-only `SELECT` or `WITH` query. Allowlisted tables are `nodes`, `edges`,
  `edge_relations`, `files`, `errors`, `metadata`, and `resolution_coverage`.
  Useful `nodes` columns include `id`, `kind`, `name`, `qualname`, `path`,
  `line`, `end_line`, `is_test`, `language`, `generated`, and `details`;
  `edge_relations` exposes `id`, `src`, `dst`, `kind`, `path`, `line`,
  `evidence`, and `confidence`. The sandbox denies writes, PRAGMA, ATTACH,
  schema reads, and unallowlisted functions, and enforces VM, time, row,
  column, and byte budgets.
Filesystem discovery, ingestion, full-corpus lists/statistics, lint, and tests
are deliberately absent from MCP. Use CLI or repository scripts so these
operations can run independently of agent tool calls.

## Discovery health gate

Before relying on Forge docs for a task, call one bounded `search_docs` query
and require a non-zero score plus the expected current `revision_id`. If search fails with an import error for a symbol that
exists in the current checkout, the long-lived Forge MCP process is stale after
a source/API change. Restart the client-managed `contextunity local mcp`
process, then repeat the health gate. Do not refresh the index, silently fall
back to broad grep, or treat the failure as missing documentation until the
runtime has been restarted once.

## Cross-source discrepancy guard

When Forge `_doc`, Planner MemPalace, Code Map, and live source disagree
while implementing a task, live source plus accepted ADR/Planner authority wins;
do not code from a stale secondary result. Stop the affected edit and follow the
 mandatory guard in
[test-failure recovery](../../../docs/testing/test-failure-recovery.md):

1. Re-query/rebuild the relevant Code Map selector and inspect source
   pointers.
2. For a Forge import error on a live symbol, restart `contextunity local mcp`
   once and repeat the discovery health gate.
3. Reinject the smallest affected documentation paths through MCP
   `enqueue_doc_refresh` or `contextunity-forge docs refresh --path …`.
   Changed revisions normally need no force; use `--force` only if the current
   revision remains stale after the first accepted refresh.
4. A discrepancy is a valid suspected-staleness reason to inspect that specific
   queue job. Require non-zero `search_docs` evidence with the new `revision_id`
   before citing the refreshed result.
5. Queue Planner-only MemPalace changed-set sync after Planner documents
   stabilize; never mine or sync ContextUnity source into MemPalace.

## Forge CLI

Use `contextunity-forge docs refresh|delete|rename|status` for documentation
queue maintenance. Use `contextunity-forge jobs worker --once` only when no MCP
supervisor owns the worker. Both CLI and MCP call Brain APIs; never read Brain
SQLite directly.

## Verification

1. Confirm exactly one Brain endpoint owns the configured local SQLite.
2. Enqueue with `contextunity-forge docs refresh --path ...` and let the
   supervised worker consume it. Inspect `contextunity-forge docs status JOB_ID`
   only after an error or suspected stall.
3. Run one bounded `search_docs` query and require `score>0` plus the expected
   current `revision_id`.
4. Treat missing bearer, rejected path, and unreachable Brain as failures; do not bypass Brain tenant policy.
