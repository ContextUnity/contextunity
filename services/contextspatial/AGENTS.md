# ContextSpatial — Agent instructions

Geospatial intelligence layer: location indexing, spatial search, geographic data processing (planned).

- **Entry**: `services/contextspatial/`
- **Status**: Scaffold — package structure created, implementation planned.
- **Docs**:
  - plans: `plans/spatial/`
  - service reference: `services/contextspatial/contextspatial-fulldoc.md` (create when implementation starts)
- **Trackers**:
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`

## Rules specific to contextspatial
- **CRITICAL**: Before writing code, you MUST read and follow `rules/contextspatial-rules.md`.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
- `rules/contextspatial-rules.md` (Specific constraints for the **contextspatial** domain)
