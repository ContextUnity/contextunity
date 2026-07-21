# ForgeLibrarian documentation seed handoff

> Historical handoff updated with the current implementation delta. Planner and
> source code are the current authority.

The original phase proved that documentation can use ordinary Brain cells in
the `_doc` tenant without a parallel storage model. That invariant remains:
documentation metadata lives in the existing metadata field and Forge reaches
Brain through authenticated gRPC.

## Current implementation

- Forge MCP exposes documentation search, get/list/stats, refresh, staleness,
  cleanup, and refresh-status surfaces implemented under
  `services/forge/src/contextunity/forge/lab/mcp/tools/`.
- Discovery is no longer limited to `AGENTS.md`. Callers supply explicit paths
  or configure `FORGE_DOC_ROOTS`; Markdown is scanned recursively beneath
  `FORGE_WORKSPACE_ROOT`.
- Path escape, symlink, file-type, and size checks fail closed.
- Markdown is chunked by headings and sent through Brain `IngestDocument` into
  the configured documentation tenant; direct canonical writes use `UpsertCell`.
- Refresh can run in the background, while local CLI MCP can run the document
  embedding loop.
- `contextunity local mcp` provides the minimal Brain + Forge MCP stdio lifecycle
  and uses the same configured Brain SQLite path as local CLI operation.

## Still not implemented

- a dedicated Forge dashboard documentation browser;
- enforced lifecycle transitions or visibility-tier authorization;
- any new reserved documentation tenant beyond the current `_doc` contract.

Do not reintroduce a Forge-owned documentation database, hard-coded repository
root list, or direct SQLite writer. Future UI/governance work should build on
the current Brain contract and explicit-root MCP toolset.
