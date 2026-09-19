# ContextUnity Handoff Add-on

Before ContextUnity derived-surface work, load
`contextunity-forge-mcp-tools`; it owns the Forge MCP procedure and evidence
semantics.

- Use only the MCP server whose configured `cwd` is the active checkout. Do not
  override the Forge workspace root or create a per-worktree Brain runtime.
- Begin with its bounded Doctor route. `refresh="never"` is snapshot evidence;
  `unchecked_source` is normal and never proves a failed rebuild.
- When current graph evidence is required, follow its one-build route: enqueue
  one `code_map_build`, observe the terminal job status, then query the exact
  owner with `refresh="auto"`. Do not use a `refresh="never"` result as the
  post-build verdict.
- If the bounded auto query remains stale, record a Code Map coverage gap and
  verify the live source and required tests. Do not poll indefinitely or queue
  the same revision again.
- After source and documentation stabilize, call `session_checkpoint` once for
  the exact settled changed set. Queue `_doc` refresh only for changed Markdown
  that requires `_doc` discovery; never sync ContextUnity source/docs to
  MemPalace.

For Planner changes, use the Planner-owned exact changed-set MemPalace workflow.
