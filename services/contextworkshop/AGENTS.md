# ContextWorkshop — Agent instructions

Developer Experience (DX) Platform: project scaffolding, Base UI, CI/CD pipelines, token minting. 

- **Entry**: `services/contextworkshop/` (CLI contextworkshop, deployment generation)
- **Status**: Transitioning to Dynamic Push architecture scoping (DX + Scaffolding).
- **Docs**:
  - plans: `plans/unity/` (deployment and CI/CD plans live here)
  - service reference: `services/contextworkshop/contextworkshop-fulldoc.md` (create when implementation starts)
- **Trackers**:
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`

## Rules specific to contextworkshop
- **CRITICAL**: Before writing code, you MUST read and follow `rules/contextworkshop-rules.md`.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
- `rules/contextworkshop-rules.md` (Specific constraints for the **contextworkshop** domain)
