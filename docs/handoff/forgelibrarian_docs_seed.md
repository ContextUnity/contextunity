# ForgeLibrarian documentation seed handoff

> Historical handoff updated with the current implementation delta. Planner and
> source code are the current authority.

The original phase proved that documentation can use ordinary Brain cells in
the `_doc` tenant without a parallel storage model. That invariant remains:
documentation metadata lives in the existing metadata field and Forge reaches
Brain through authenticated gRPC.

## Current implementation

- Local stdio Forge MCP exposes bounded documentation search/get plus durable
  refresh, cleanup, and refresh-status surfaces implemented under
  `services/forge/src/contextunity/forge/lab/mcp/tools/`.
- Discovery is no longer limited to `AGENTS.md`. Callers supply explicit paths
  or configure `FORGE_DOC_ROOTS`; Markdown is scanned recursively beneath the
  launcher-validated, server-owned workspace.
- Path escape, symlink, file-type, and size checks fail closed.
- Markdown and supported API/proto/config/runbook sources normalize into complete
  canonical `CellSourceCommand` manifests and enter Brain through
  `IngestDocument`; retired direct chunk upserts are not used.
- Refresh can run in the background, while local CLI MCP can run the document
  embedding loop.
- `contextunity local mcp` provides the minimal Brain + Forge MCP stdio lifecycle
  with a shared launcher-managed Brain plus worktree-scoped cache, identity
  manifest, jobs journal, Code Map snapshot, and generated private runtime
  authority.

## Still not implemented

- a dedicated Forge dashboard documentation browser;
- enforced lifecycle transitions or visibility-tier authorization;
- any new reserved documentation tenant beyond the current `_doc` contract.

Do not reintroduce a Forge-owned documentation database, hard-coded repository
root list, or direct SQLite writer. Future UI/governance work should build on
the current Brain contract and explicit-root MCP toolset.
