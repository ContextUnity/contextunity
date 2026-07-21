# ContextUnity Extension Boundaries

This document defines the strict architectural and operational boundaries between the **ContextUnity Core** and its **Extensions**. 

The primary goal of this boundary mapping is to ensure that domain-specific product features do not block, couple with, or destabilize the fundamental platform bootstrapping, specifically Phase 1 (Core Storage & RLS) and Phase 2 (ContextRouter).

## 1. Core vs. Extension Philosophy

- **Core** is generic. It provides identity, storage (`ContextBrain`), execution (`ContextWorker`), security (`ContextShield`), and reasoning orchestration (`ContextRouter`). It does not know what a "Product", "Map", "News Article", or "Desktop Interface" is.
- **Extensions** are domain-specific. They implement vertical logic on top of the Core. An extension may fail, require heavy dependencies, or undergo rapid prototyping without affecting the stability of the Core.

## 2. Boundary Definitions

### 2.1 Spatial Extension
- **Domain**: Maps, geospatial intelligence, 3D/VR indexing, voice-to-location parsing, and spatial UI products.
- **Core Boundary**: The core platform only provides the `scope_path` (using PostgreSQL `ltree`) to define hierarchical memory scopes, and `CellEdges` for typed semantic relationships. The core **does not** handle coordinates, geofencing, or 3D rendering.
- **Dependency Rule**: Spatial extensions consume `ContextBrain` for storage but must not inject spatial constraints into the base `BrainCell` schema.

### 2.2 Network Extension
- **Domain**: P2P communication, DNS/mDNS resolution, WireGuard/Tailscale VPN overlays, and edge node synchronization.
- **Core Boundary**: The core maintains local, in-process service registries, abstract `ContextNet` hooks, and typed network faults for failure classification.
- **Dependency Rule**: Core startup must not block waiting for a P2P mesh network to form. Network capabilities are strictly additive.

### 2.3 Desktop & Voice Extension
- **Domain**: Wayland protocols, desktop shell integration, system tray agents, native audio capturing, and live dialogue engines.
- **Core Boundary**: The core exposes standard CLI, MCP (Model Context Protocol), structured tool contracts, and `PassByRef` media references for large payloads.
- **Dependency Rule**: Core services must run identically as background daemons without requiring a graphical display or audio hardware.

### 2.4 Domain Extensions (Commerce, News, RAG)
- **Domain**: Product Information Management (PIM), project-specific content
  aggregation, and specialized RAG implementations.
- **Core Boundary**: The core provides the general LangGraph state machine execution environment (`ContextRouter`).
- **Dependency Rule**: Custom graphs, prompts, and scrapers belong to the extensions. Core regression tests must pass without these extension graphs being present.

## 3. Deferred Extension Plans

To protect the focus of Core Phase 1 and 2, several extensive design plans have been intentionally deferred. They are explicitly mapped as Extension logic and will be re-integrated in future phases based on product roadmaps:

- `H-extension-spatial-voice-ai-livekit-telephony-and-session-envelope.md`
- `H-extension-spatial-google-voice-engine-personal-rag-assistant-postgres-kg.md`
- `M-extension-spatial-plan-spatial-indexing-and-3d-mapping.md`
- `M-extension-news-news-engine.md`
- `M-extension-commerce-demand-intelligence-ai-analytics-engine.md`
- `H-extension-rag-implementation-plan-ag-ui-object-level-authorization-bypass-vuln-0003.md`

These plans remain in `planner/plans/backlog/deferred/` until the Core platform provides the necessary stability (TestMan, WorkerSandman, RLS) to support them.
