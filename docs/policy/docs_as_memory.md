# Documentation as Brain memory

ContextForge can parse supported document-source files into documentation cells
and write them to the Brain `_doc` tenant. CU-487's canonical source-lifecycle
owner is Brain's `SourceLifecycleUseCase` in
`services/brain/src/contextunity/brain/source_lifecycle/__init__.py`; Forge
document admission is defined by
`services/forge/src/contextunity/forge/documentation/sources.py`.

## Implemented behavior

- Forge scans only paths supplied to the tool or roots configured through
  `FORGE_DOC_ROOTS`, and every accepted source must live inside the ContextUnity
  monorepo. Planner plans and roadmaps belong to the MemPalace `planner` wing.
- Every requested path is resolved below the launcher-validated, server-owned
  workspace and the ContextUnity monorepo root. Sibling Planner paths,
  symlinks, escapes, unsupported extensions, and oversized files are rejected.
  The accepted `DOCUMENT_SOURCE_EXTENSIONS` are `.md`, `.py`, `.proto`, `.yaml`,
  and `.yml`.
- Source text is chunked by headings and assigned stable source metadata.
- Explicit `[DOC:<type>]` markers are validated. Unsupported markers fail;
  untagged prose is not treated as a typed code-documentation marker.
- Forge sends generic document-source ingestion through Brain `IngestDocument`; typed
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

For a local agent host, run `contextunity local mcp`; it defaults to stdio and
starts or reuses a per-user shared Brain lease. Worktree isolation requires
each validated worktree to retain its own Forge workspace cache, jobs journal,
and Code Map snapshot; it does not require unique Brain SQLite, loopback-port,
or MCP runtime-base configuration.
The CLI creates a private endpoint-scoped runtime signing secret and bounded
`_doc` reader and writer bearers, so no user/operator credential or configured
platform secret is required. Only Brain receives the signing secret; stdio Forge
receives the reader bearer, the jobs worker alone receives the writer bearer,
and Forge never mints credentials. Configure ContextUnity documentation roots through
`FORGE_DOC_ROOTS` or pass explicit monorepo paths to the MCP toolset. Forge
rejects `planner/`; synchronize Planner changes through the Planner-only
MemPalace changed-set workflow.

The writer bearer remains worker-only in ordinary operation. Its sole bounded
exception is guarded local stdio Forge and that docs worker receiving it only to
synchronously purge one admitted local orphan worktree; it is not a general
documentation-write capability and HTTP MCP never receives it.

Canonical documentation identity is source-based: `DocumentSourceRef.document_key`
is `forge:<workspace-id>:<workspace-path>`, each accepted revision has immutable
`source_revision_id`, and records have stable `source_record_key`. MCP reads
validate those fields, `source_record_ordinal`, and reference `locator/anchor`;
semantic search applies the workspace `source_key_prefix` before ranking. Retired
`service/doc_type/source_group/chunk_index` metadata is not reconstructed.

`contextunity local mcp --http` selects the loopback HTTP MCP transport. Every
HTTP call requires the bearer configured in `CU_FORGE_MCP_BEARER`; the
documentation-writer bearer remains worker-only. Use plain `contextunity local
up` for the normal full local platform.

## Planned governance

Approval workflows, lifecycle transitions, public/internal/restricted access
tiers, and a dedicated documentation-builder role remain target behavior until
their runtime callers and reject-path tests exist.
