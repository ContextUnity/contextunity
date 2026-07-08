# ForgeLibrarian Docs Seed — Phase 1 → Phase 8 Handoff

Status: seed proven, ForgeLibrarian product behavior not started
Target phase: Phase 8 (ContextForge / ForgeLibrarian / observability)
Source: `planner/roadmap/phase-01/phase-01.md` §1.9, §12 "Documentation and ForgeLibrarian handoff"

## What Phase 1 proves

Documentation fragments can be stored and queried as BrainCells through the canonical `cells` path,
using the Phase 3 BrainCell/documentation ingestion API — there is no separate "docs storage model."

- **Fixture and tests**: `services/brain/tests/unit/test_docs_as_memory.py`. Inserts a real documentation
  fragment (the PassByRef section of `planner/roadmap/phase-01/phase-01.md` §1.5, milestone 09) through
  `contextunity.brain.docs_ingest.ingest_documentation_cell()`, which writes a canonical documentation
  BrainCell via `upsert_cell`, then retrieves it via `query_cells`. Proven against both SQLite (default)
  and live Postgres (`BRAIN_TEST_DSN`-gated).
- **Metadata convention**: documentation-specific fields (`doc_type`, `source_path`, `source_hash`, `symbol`, `section`) live in
  the existing `metadata` JSONB column — no dedicated `phase`/`doc_type` schema columns were added or are
  needed. Any future ForgeLibrarian indexing metadata should follow the same pattern.
- **`_doc` tenant**: reserved in Phase 0 (`planner/roadmap/00_OVERVIEW.md`, `phase-00.md` Decision #1) as
  the canonical documentation tenant. It is an ordinary `tenant_id` string as far as storage/RLS is
  concerned — nothing in `schema.py` or the RLS policies special-cases it. `TestDocTenantIsolation` in the
  fixture above proves `_doc` gets exactly the same cross-tenant isolation as any project tenant, in both
  directions (doc content invisible from other tenants, other tenants' content invisible from `_doc`).
  **This means `_doc` is enabled**, not pending — the milestone 11 checklist's fallback condition ("use a
  project tenant and mark `_doc` pending" if auth/RLS didn't prove safe) did not need to be exercised.
- **Existing Forge docs surface**: `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py` already
  registers `search_docs`/`get_doc`/`list_docs`/`doc_stats` MCP tools, defaulting to the `_doc` tenant
  (`services/forge/src/contextunity/forge/config.py`'s `brain_tenant` field) and calling
  `BrainClient.search()` — which goes through the real `Search` RPC → `hybrid_search()` → `cells`, not a
  separate docs index. `services/forge/src/contextunity/forge/lab/mcp/tools/ingestion.py`'s
  `_discover_docs()` scans `AGENTS.md` files on disk and ingests them via the same `Upsert` RPC path
  (`IngestionService.ingest_document()`). Both predate this milestone and were verified, not built, here.

## What Phase 8 (ForgeLibrarian) still needs to add

Phase 1 seeds the storage substrate only — it does not productize a docs UI/MCP workflow beyond the
existing raw `search_docs`/`get_doc`/`list_docs`/`doc_stats` tools. ForgeLibrarian is expected to add:

- Richer docs ingestion: auto-discovery beyond `AGENTS.md` (e.g. `docs/**/*.md`, `planner/**/*.md`),
  incremental re-indexing on change, and structured chunking tuned for documentation (vs. the generic
  chunking `IngestionService` already does for other content types).
- A dedicated docs browsing/search UI inside ContextForge Forge Mode (today's MCP tools are agent-facing
  only, no dashboard page).
- Staleness/freshness tracking beyond the existing `check_staleness`/`cleanup_stale` MCP tool stubs
  referenced in `docs/runbooks/view-operations.md`.
- Any `_doc`-tenant-specific access policy beyond ordinary RLS, if Phase 8 decides docs need different
  visibility rules than a normal project tenant (nothing in Phase 1 requires this — `_doc` today behaves
  like any other tenant).

## Do not reopen

- The `_doc` tenant name and its "ordinary tenant, no special-casing" RLS posture — proven safe in Phase 1,
  changing it later should be a deliberate Phase 8 decision, not an incidental one.
- The `metadata` JSONB convention for documentation fields — do not add dedicated columns for `doc_type`/
  `section`/etc. without an explicit reason (query performance at a scale Phase 1 doesn't need to plan for).
- The canonical docs ingestion/query primitives (`ingest_documentation_cell` / `upsert_cell` / `query_cells`
  via `cells`) — Phase 8 should build richer ingestion/UI on top of these, not replace them with a parallel
  docs-specific storage path or write documentation BrainCells through `upsert_graph`.
