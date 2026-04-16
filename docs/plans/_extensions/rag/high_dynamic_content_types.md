# Dynamic Content Types API & UI
**Initiative**: `extensions/rag`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
- **What are we building or modifying?**: Eliminating hardcoded knowledge domains (e.g., `video`, `book`, `web`) from the UI and API, substituting them with a dynamic `content_configs` architectural strategy.
- **Rationale & Impact (MANDATORY)**: Because ContextUnity RAG Extension is an agnostic frontend gateway, it should not dictate or know about specific ontologies. Hardcoded fields (like `max_books`) violate platform boundaries. We are building a universal configuration bridge where the UI can dynamically draw limit sliders for any `knowledge_domain` defined in the Consumer project's `contextunity.project.yaml` manifest.

## 2. Boundaries & Invariants
- **API Boundary**: The `/agui` and `/settings` endpoints must rely strictly on standard Pydantic models with `extra="forbid"`.
- **UI Boundary**: Nuxt 3 components must iterate gracefully through arrays of settings, avoiding hard failures if a new unknown telemetry type is provided by the backend.
- **Security**: Configurations must be loaded and saved under strict ContextToken identity checks.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Dynamic Backend Models (`core/models.py`)** Update incoming and outgoing request models to swap explicit keys (`max_books`) with a list-based `content_configs` Pydantic model structure (e.g. `domain: str, max_results: int`).
- [ ] **Phase 2: Settings API Restoration (`api/routers/users.py`)** Ensure `GET /settings` falls back to the `knowledge_domains` registered in the bootstrapper's active manifest if the user has no persisted JSON settings yet.
- [ ] **Phase 3: Router Streaming Payload** Update the `/agui` proxy payload logic so that any `content_configs` provided by the UI are intelligently passed downstream into the ContextRouter `stream_agent`'s config namespace.
- [ ] **Phase 4: Nuxt 3 Types Refactor (`ui/schemas/api.ts`)** Standardize Zod validation and TypeScript interfaces to strictly expect an array of dynamic configuration objects rather than sparse records.
- [ ] **Phase 5: Vue Component Rewrite (`ui/components/`)** Refactor the Settings dialog to use `v-for` directives over the `content_configs` array, dynamically rendering sliders and limit inputs.

## 4. User Review Required
> [!IMPORTANT]
> This eliminates legacy client-specific business logic entirely. By ensuring ContextUnity RAG Extension relies 100% on dynamic mapping, projects can introduce new `knowledge_domains` (like `medical_records` or `audits`) exclusively via their `contextunity.project.yaml` manifest, and the UI will automatically adapt without code changes to the Gateway.
