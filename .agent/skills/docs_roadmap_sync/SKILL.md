---
name: docs_roadmap_sync
description: How to synchronize Open-Source Website Documentation with architectural implementation plans
---

# Docs Roadmap Sync Skill

This skill defines the strict procedure for synchronizing the public-facing documentation website (`docs/website/src/content/docs/`) with the internal architectural blueprints located in the `plans/` directory.

## ⚠️ Core Philosophy
- **No Hallucinations**: You must NEVER guess or assume stack choices (e.g., do not add "Tailwind CSS" or "REST APIs" if it is not explicitly written in the `.md` plan file).
- **Public Sandbox**: Do NOT leak client-specific implementations (e.g., CONTEXTMED or internal monorepo structures) into the public ecosystem documentation. Keep it strictly focused on ContextUnity modular features.
- **Single Source of Truth**: The `plans/` directory is the absolute authority for what is upcoming.
- **Code-to-Docs Sync Requirement**: Whenever you actively write or update implementation code (`src/` files) for a service, you MUST immediately update the corresponding `{service}-fulldoc.md` (e.g. `services/contextrouter/contextrouter-fulldoc.md`) and check off or update the corresponding architectural plan in the `plans/` directory. Code and docs MUST step forward together.

## Sync Procedure

When requested to update the documentation or roadmap based on plans, strictly follow these steps:

### 1. Plan Discovery
Scan the `plans/` directory for active architectural design documents.
Target directories include:
- `plans/brain/`
- `plans/router/`
- `plans/commerce/`
- `plans/core/`
- `plans/shield/`
- `plans/spatial/`
- `plans/unity/`
- `plans/view/`
- `plans/worker/`
- `plans/workshop/`
- `plans/zero/`

Ignore plans located in `done/` subdirectories unless specifically requested to audit completed implementations.

### 2. Information Extraction
For each active blueprint:
1. Identify the **Status** (e.g., Partially Implemented, Planned, Draft).
2. Extract the **Scope** (which ContextUnity service this belongs to).
3. Read the Core **Delta/Mechanism** (what is actually changing vs the current state). Do not skim — read the file explicitly.

### 3. Roadmap Updating
Update the central architectural roadmap at:
`docs/website/src/content/docs/core/roadmap.md`

- Categorize items into `## 🏗️ Partially Implemented` and `## 🔮 Planned Enhancements`.
- Clearly state the component prefix (e.g., `ContextRouter: Plugin Architecture`).
- Summarize the high-level goal in a professional, public-facing tone.

### 4. Component MDX Syncing
For every item added to the central roadmap, you **MUST** also update the individual component's index page.

Target files follow the pattern:
`docs/website/src/content/docs/{component}/index.mdx` (e.g., `docs/website/src/content/docs/router/index.mdx`)

Locate the section:
`### 🟡 Planned (In Progress)`

Append the new features to this list using bullet points.
- Ensure you do NOT duplicate the `### 🟡 Planned (In Progress)` header.
- Ensure the description matches the feature exactly as described in the blueprint.

### 5. Validation Checklist
- [ ] Did I hallucinate any CSS libraries or frameworks? (If yes, revert).
- [ ] Did I mention private client names like CONTEXTMED? (If yes, revert).
- [ ] Did I update both the central `roadmap.md` AND the specific service `index.mdx`? (Must be both).

## Adhering to Astro/Starlight Configs
If a completely new service is introduced (e.g., `ContextWorkshop` or `ContextSpatial`), ensure:
1. You create the folder and `index.mdx` in `docs/website/src/content/docs/{new_service}/index.mdx`.
2. You inject the service into the sidebar navigation tree inside `docs/website/astro.config.mjs` under the appropriate label (e.g., `Enterprise Services` or `Other Projects`).
