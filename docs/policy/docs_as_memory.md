# Documentation as Brain memory

ContextForge can parse Markdown into documentation cells and write them to the
Brain `_doc` tenant. The current contract is implemented in
`packages/core/src/contextunity/core/documentation.py`, Brain documentation
authorization helpers, and Forge MCP documentation tools.

## Implemented behavior

- Forge scans only paths supplied to the tool or roots configured through
  `FORGE_DOC_ROOTS`, and every accepted source must live inside the ContextUnity
  monorepo. Planner plans and roadmaps belong to the MemPalace `planner` wing.
- Every requested path is resolved below both `FORGE_WORKSPACE_ROOT` and the
  ContextUnity monorepo root. Sibling Planner paths, symlinks, escapes,
  non-Markdown files, and oversized files are rejected.
- Markdown is chunked by headings and assigned stable source metadata.
- Explicit `[DOC:<type>]` markers are validated. Unsupported markers fail;
  untagged prose is not treated as a typed code-documentation marker.
- Forge sends generic Markdown ingestion through Brain `IngestDocument`; typed
  cell writers may use `UpsertCell` only when they already own the canonical
  BrainCell shape. Semantic retrieval uses `SearchCells`; bounded filtered
  listing uses `QueryCells`. There is no `StoreBrainCells` RPC.
- `_doc` authorization requires the tenant and `docs:read`/`docs:write` scopes.
  Canonical `_doc` records require the exact pair `cell_kind=documentation` and
  `source_type=documentation`: the former is semantic identity, while the latter
  records ingestion provenance.
- `visibility=internal` and `lifecycle=draft` are metadata defaults. A lifecycle
  state machine and visibility-tier authorization are not currently enforced.

Supported documentation types are defined by `ALLOWED_DOC_TYPES` in core. Do
not duplicate that list in integrations; import or validate against the shared
contract.

## Local Forge MCP flow

For a local agent host, run `contextunity local mcp`. It starts or reuses one
local Brain process and runs Forge MCP over stdio. The CLI uses the configured
Brain SQLite path and forwards the existing local credential; it does not mint
credentials. Configure additional ContextUnity documentation roots through
`FORGE_DOC_ROOTS` or pass explicit monorepo paths to the MCP toolset. Forge
rejects `planner/`; synchronize Planner changes through the Planner-only
MemPalace changed-set workflow.

`contextunity local mcp --http` selects the MCP-only foreground supervisor and
serves HTTP MCP on loopback. It does not start the full Router/Worker/dashboard
stack. Use plain `contextunity local up` for the normal full local platform.

## Planned governance

Approval workflows, lifecycle transitions, public/internal/restricted access
tiers, and a dedicated documentation-builder role remain target behavior until
their runtime callers and reject-path tests exist.
