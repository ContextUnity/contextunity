# Forge provisioning and local operation

## Preferred local MCP command

```bash
contextunity local mcp
```

Configure this command directly as a stdio MCP server in the agent host. It
starts or reuses Brain, starts Forge MCP, forwards the existing local credential,
and stops only processes it owns. Authenticate first with the normal local CLI
flow; MCP does not create credentials.

Use `contextunity local up --mcp` only when the full Brain/Router/Worker/Forge
stack plus HTTP MCP is required.

## Local checkout evidence tools

The trusted `contextunity local mcp` stdio server also exposes:

- `code_map_build` to enqueue a durable Code Map refresh and `code_map_query` for bounded reads;
- `ast_grep_search` for bounded read-only structural search;
- `session_checkpoint` to rebuild the index once when source changes and enqueue
  changed `contextunity/docs/**` metadata for Forge `_doc` refresh.

These tools resolve only Forge's configured ContextUnity Git worktree, execute
fixed-argv Git/`ast-grep` commands, and use the XDG cache (default
`~/.cache/contextunity/workspaces/<workspace-id>/`). They never stage, commit,
rewrite, or ingest source inline. `FORGE_WORKSPACE_TOOLS_ENABLED=false` removes
all local workspace tools from the stdio server; `FORGE_LOCAL_EVIDENCE_ENABLED` remains a
deprecated compatibility alias. HTTP/SSE never registers them, including
when `FORGE_MCP_INSECURE=1` is used for a loopback development process.

`session_checkpoint` returns an explicit partial/blocked receipt if the Code
Map has parse errors or the documentation queue rejects work. A deleted/renamed
Markdown source is one ordered cleanup/refresh queue job; the worker rechecks
that an old source remains absent and atomically removes only exact, hash-matched
`_doc` chunks.

## Standalone Forge

```bash
python -m contextunity.forge
python -m contextunity.forge mcp
python -m contextunity.forge mcp --http
```

The first command serves the dashboard, the second uses stdio, and the third
binds HTTP MCP. Standalone processes require explicit Brain endpoint and auth
configuration.

## Documentation queue commands

All commands enqueue metadata and return a job ID; a large
`session_checkpoint` receipt returns every bounded batch in `job_ids`. They never
run a worker or open a source in the caller process. `contextunity local mcp`
normally supervises the one workspace-scoped generic consumer. Use
`jobs worker --once` only for diagnosis when that supervisor is absent;
`docs worker --once` remains a deprecated compatibility alias.

```bash
# Refresh one current workspace-relative doc or root.
contextunity-forge docs refresh --path contextunity/docs/runbooks/forge-provisioning.md

# Queue cleanup for an absent monorepo-relative source.
contextunity-forge docs delete --source-path docs/obsolete.md

# Queue old-source cleanup plus one new workspace-relative source refresh.
contextunity-forge docs rename \
  --from-source-path docs/obsolete.md \
  --path contextunity/docs/replacement.md

# Inspect one accepted job or run the lock-aware worker only when unsupervised.
contextunity-forge docs status JOB_ID
contextunity-forge jobs worker --once
```

The corresponding authenticated HTTP/stdio metadata tools are
`enqueue_doc_refresh`, `enqueue_doc_delete`, `enqueue_doc_rename`, and
`get_doc_job_status`. Delete sources must be normalized `docs/**/*.md` paths;
missing/recreated, stale-hash, path-escape, or queue failures fail closed.

## Documentation roots

Set `FORGE_WORKSPACE_ROOT` to the workspace and supply a comma-separated
`FORGE_DOC_ROOTS` list or explicit MCP tool paths. Every source must also remain
inside the ContextUnity monorepo. Forge rejects sibling Planner roots, path
escapes, symlinks, non-Markdown files, and oversized sources. Planner semantic
retrieval is owned by the MemPalace `planner` wing.

Do not point Forge at SQLite. Configure the Brain endpoint; Brain is the sole
database owner. For local CLI modes the shared default is
`~/.contextunity/brain_local.sqlite3` unless `CU_BRAIN_SQLITE_PATH` is configured.

## Local insecure profile

`FORGE_MCP_INSECURE=1` relaxes HTTP development bind/startup checks only.
HTTP/SSE still requires a verified per-request Bearer ContextToken, including on
loopback. stdio uses its separate OS-user launcher trust boundary. Do not use the
flag for production exposure.

## Validation

```bash
uv run pytest services/forge/tests
```

Verify health, authenticated Brain search/write, documentation refresh status,
and a rejected path outside `FORGE_WORKSPACE_ROOT`. Planning evidence is kept
under `../planner/plans/complete/forge/` and any current active Forge plan.
