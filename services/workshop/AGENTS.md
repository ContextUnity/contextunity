# cu.workshop — Agent instructions

Developer Experience (DX) Platform: project scaffolding, Base UI, CI/CD pipelines, token minting. 

- **Entry**: `services/workshop/` (CLI cu.workshop, deployment generation)
- **Status**: Transitioning to Dynamic Push architecture scoping (DX + Scaffolding).
- **Docs**:
  - plans: `plans/unity/` (deployment and CI/CD plans live here)
  - service reference: `services/workshop/cu.workshop-fulldoc.md` (create when implementation starts)
- **Trackers**:
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`

## Rules specific to cu.workshop
- **CRITICAL**: Before writing code, you MUST read and follow `rules/cu.workshop-rules.md`.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
- `rules/cu.workshop-rules.md` (Specific constraints for the **cu.workshop** domain)
