# Project Migration Overlay (In Progress)

> **Status**: 🟡 In Progress
> **Scope**: Tenant A, Tenant B Migration to Manifest-First Architecture

This document tracks the open migration work required to transition the remaining ContextUnity projects (`tenant_a` and `tenant_b`) to the canonical Manifest-First architecture described in `unified_project_manifest`.

## 1. Tenant A Migration (Commerce Overlay)

Tenant A is a complex project acting as a `commerce-overlay` on top of ContextCommerce.

### Current State (As-Is)
- **Integration Style**: Project-overlay over Commerce.
- **Path Coupling**: Heavily relies on `PROJECT_DIR`, `HARVESTER_CONFIG_DIR`, and `CONTEXTCOMMERCE_SYNC_PRODUCTS_PATH`.
- **Background Jobs**: Currently uses **Huey** task runner. Does NOT use Worker/Temporal via ContextUnity.
- **Tenant ID**: Was historically falling back to hardcoded "tenant_a" in Router graphs and apps. (Fixed partially in code, but needs manifest enforcement).

### Target State
- Project manifest + **generated commerce overlay**.
- Liquidation of `PROJECT_DIR` coupling. All commerce connectors become manifest-addressable.
- Explicit split between federated project-side execution and Worker-backed background flows.
- Formalization of `matcher`, `gardener`, and `wiki` model policies directly in `contextunity.project.yaml`.
- Migration of background jobs from Huey to ContextWorker (Temporal via gRPC).

### Gaps to Close
1. **Remove Path Hacks**: Refactor Tenant A to operate without requiring ContextCommerce to load `sys.path` dynamically.
2. **Worker Migration**: Replace Huey tasks with ContextWorker Durable Orchestrator workflows.
3. **Commerce BiDi Tools**: Expose Tenant A-specific Matcher/Gardener/Harvester tools explicitly via the Router's `RegisterTools` payload.

---

## 2. Tenant B Migration (Deep-Embedded Router)

Tenant B is the oldest ContextUnity project and heavily entrenches the legacy "embedded" integration pattern.

### Current State (As-Is)
- **Integration Style**: Deep-embedded-router.
- **Router Coupling**: Tenant B contains 25+ files with direct `from contextrouter` imports (e.g., `model_registry`, `UserCtx`, `AguiMapper`, `trace_context`).
- **Worker Usage**: None (Disabled).

### Target State
- Complete rewrite from embedded-router bootstrap to the canonical remote service contract.
- Clear host/service contract instead of leaking Router internal classes into project code.
- Manifest-driven binding for assets/RAG/model/runtime settings.

### Gaps to Close
1. **Decouple Router Internals**: Refactor Tenant B's `main.py` and `services/chat/*` to stop importing internal ContextRouter modules. All interactions must go through the gRPC or BiDi interfaces.
2. **Remove AGUI Manual Mapping**: Move the `AguiMapper` and formatting logic either to a canonical Router capability or to pure project-level data transforms without Router dependency.
3. **Manifest Bootstrap**: Implement `bootstrap_standalone()` or equivalent to register Tenant B dynamically without a custom boot path.
