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
- Manual HTTP: run `contextunity local up --mcp`, then connect to `http://127.0.0.1:8301/mcp`. This mode uses the same dedicated Brain endpoint and starts no Router, Worker service, Forge HTTP, or Temporal process.
- Full local platform/TUI: run `contextunity local up` with a separate `contextunity tui`. Its normal Brain endpoint is separate from the dedicated MCP endpoint.
- Create credentials only with `contextunity local init` or `contextunity local auth login`. Forge/MCP may forward them but must never mint them.
- The MCP launcher owns the in-process Worker PATH L `_doc` enrichment loop. It calls its Brain subprocess through gRPC; only Brain opens `CU_BRAIN_SQLITE_PATH`.

Codex project config:

```toml
[mcp_servers.contextunity]
command = "uv"
args = ["run", "--env-file", ".env", "contextunity", "local", "mcp"]
cwd = "/absolute/path/to/ContextUnity/contextunity"
startup_timeout_sec = 20
tool_timeout_sec = 180
```

Codex starts STDIO servers with the session. HTTP `url` configuration does not start the server.

## Select documentation sources

Never add source-path constants in Forge. Resolve paths relative to `FORGE_WORKSPACE_ROOT` and keep them inside that root.

Preview, then sync through the operational CLI:

```bash
contextunity-forge docs sources \
  --path contextunity/docs --path planner/roadmap
contextunity-forge docs refresh \
  --path contextunity/docs --path planner/roadmap --path planner/plans/active
```

Choose the smallest roots relevant to the task. Use `FORGE_DOC_ROOTS` only for
stable operator defaults; explicit CLI `--path` values override them for one
refresh. Only Markdown files are accepted; symlinks, traversal, and oversized
files fail closed.

The command queues the refresh and returns a job ID immediately.
`contextunity local mcp` processes queued refreshes automatically. Accepted
refreshes are fire-and-forget. Use `get_doc_job_status` or
`contextunity-forge docs status JOB_ID` only after an error or suspected stall. Use
`contextunity-forge docs worker --once` only when no MCP supervisor is running.
Use `--force` once after upgrading an older index to backfill embeddings.
After refresh, require representative `search_docs` results to have non-zero
scores and `index_status=ready`; `missing` means the MCP lifecycle must be
restarted or Brain's embedding capability is unavailable. Planner/source files
remain authority over indexed BrainCells.

## MCP tools

- Docs: `search_docs`, `get_doc`, `enqueue_doc_refresh`,
  `get_doc_job_status`. Status is diagnostic, not a mandatory enqueue follow-up.
Filesystem discovery, ingestion, full-corpus lists/statistics, lint, and tests
are deliberately absent from MCP. Use CLI or repository scripts so these
operations can run independently of agent tool calls.

## Discovery health gate

Before relying on Forge docs for a task, call one bounded `search_docs` query
and require a non-zero score plus `index_status=ready`. Use
`contextunity-forge docs stats` only for explicit corpus diagnostics. If search fails with an import error for a symbol that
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
[`contextunity-development` evidence routing](../../plugins/contextunity-dev/skills/contextunity-development/references/evidence-routing.md):

1. Re-query/rebuild the relevant Code Map selector and inspect source
   pointers.
2. For a Forge import error on a live symbol, restart `contextunity local mcp`
   once and repeat the discovery health gate.
3. Reinject the smallest affected documentation paths through MCP
   `enqueue_doc_refresh` or `contextunity-forge docs refresh --path …`.
   Changed revisions normally need no force; use `--force` only if the current
   revision remains stale after the first accepted refresh.
4. A discrepancy is a valid suspected-staleness reason to inspect that specific
   queue job. Require non-zero `search_docs` evidence with `index_status=ready`
   before citing the refreshed result.
5. Queue Planner-only MemPalace changed-set sync after Planner documents
   stabilize; never mine or sync ContextUnity source into MemPalace.

## Forge CLI

Use `contextunity-forge docs refresh|status|worker|sources|staleness|stats` for documentation
maintenance and full-corpus work. Use `status`, `traces`, `memory`, and `events`
for other operator-readable or JSON output. Both CLI and MCP call Brain APIs;
never read Brain SQLite directly.

## Verification

1. Confirm exactly one Brain endpoint owns the configured local SQLite.
2. Enqueue with `contextunity-forge docs refresh --path ...`, let the supervised
   worker consume it, then require `contextunity-forge docs status JOB_ID` to report
   `completed` with no failed files.
3. Run one bounded `search_docs` query and require `score>0` plus
   `index_status=ready`. Use `contextunity-forge docs stats` only for explicit
   full-corpus diagnostics.
4. Treat missing bearer, rejected path, and unreachable Brain as failures; do not bypass Brain tenant policy.
