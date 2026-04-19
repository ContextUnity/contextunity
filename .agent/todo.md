# Active Task Plans

## Discovery & Pre-flight
- [ ] Review `code_quality/SKILL.md` before executing new code logic
- [ ] If this session touched paths under `docs/`, `tests/`, `packages/`, `services/`, or `extensions/`: run `python3 .agent/skills/mempalace_files_changed/scripts/mempalace_sync.py`, file new docs with MemPalace `mempalace_add_drawer`, update `.agent/lessons.md` or diary (see `AGENTS.md` → MEMPALACE HYGIENE)

## Open Work (Priority Grouped)

### ✅ Router — Unified Graph Architecture (`high_unified_graph_architecture.md`)
- [x] Phases 1–8 complete. Master plan finalized 2026-04-17.
- Remaining work → subordinate plans (Commerce EXT, Autonomous Gen, Drop LangChain).
### 🟥 Brain — Flat Memory Architecture (`high_flat_memory_architecture.md`)
- [ ] **A.4-A.6** Blackboard TTL + `brain_blackboard_*` tools + tests
- [ ] **B.1-B.12** `agent_experiences` table, Q-value system, fault classification, reward signals
- [ ] **C.1-C.9** `pipeline: memory:` injection, retrieval tiers, auto-extract
- [ ] **D.1-D.12** `memory_synthesis` Temporal workflow + dream cycle activities
- [ ] **E-G** Spatial search, seed data, View admin UI, MCP tools

### 🟡 Commerce Extension (`_extensions/commerce/high_manifest_integration.md`)
- [x] Phases 1–3: manifest multi-graph (5 graphs), federated handlers, template resolution, 0 Router deps
- [ ] **2.5** Integration validation: federated tools execute correctly end-to-end via BiDi (needs live services)
- [ ] **Phase 4** Worker workflows via manifest (gardener/enricher/matcher schedules → Temporal)

### 🟢 News Engine — closed (`_extensions/news_engine/high_manifest_integration.md`)
- Option B ✅. Extension removed. Content tools wired in Router. Consumer migration → Pink Pony project.
