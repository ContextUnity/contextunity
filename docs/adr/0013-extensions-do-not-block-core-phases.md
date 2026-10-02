---
title: "ADR-0013: Extensions do not block core phases"
doc_type: adr
---

# ADR-0013: Extensions do not block core phases

## Status
Accepted

## Context
ContextUnity has an ambitious scope, including spatial intelligence, P2P networking, and voice interfaces. Tying the delivery of the core orchestration, memory, and security platforms to these specialized domains will paralyze the roadmap.

## Decision
**Extensions do not block core phases**. Specialized domains move to Extensions, and the core platform only maintains the abstract hooks required for them to integrate.

## Alternatives considered
* Building spatial, voice, and networking capabilities directly into the core phases. (Rejected: delays critical core stability, introduces unnecessary dependencies for projects that do not need them).

## Consequences
* P2P/networking, desktop/Wayland, voice, geospatial/spatial products, and optional service-mesh transports move to Extensions.
* Core phases keep only the contracts/hooks needed for extensions to plug in.
* Extension development can proceed in parallel but cannot dictate the critical path of Phases 1-10.
* The Phase 10 Ecosystem Registry may index signed extension manifests and compatibility reports, but CP-10 cannot require any particular optional extension to ship.

## Non-goals
* Deprioritizing extensions (they are important products, but architecturally decoupled).
