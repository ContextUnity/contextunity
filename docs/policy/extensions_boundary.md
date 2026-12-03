---
title: "ContextUnity Extension Boundaries"
doc_type: guide
---

# ContextUnity Extension Boundaries

This document states the repository boundary between shared platform code and
domain extensions. Runtime behavior is defined by the current source and tests.

## Repository ownership

Shared Python packages live under `packages/`; service implementations live
under `services/`. Domain extensions live in sibling repositories
(`contextunity-ext-commerce`, `contextunity-ext-kb`) that depend on this
repository's packages through a sibling `../contextunity` checkout. Their
existence does not make their domain models part of the shared Core contract.

## Dependency boundary

> [!IMPORTANT]
> Invariant: Shared Core contracts stay domain-neutral. Extension behavior and
> dependencies stay owned by the extension that implements them.

Extensions may use shared package and service contracts. Shared contracts do
not acquire extension-specific product, catalog, geospatial, or desktop
semantics. Keep an extension optional at its owning integration boundary so a
missing extension does not silently change a shared service contract.

## Network and desktop capabilities

The current source defines no Core package or hook for P2P meshes or VPN
overlays. Desktop shell integration and audio capture are not Core capabilities
documented by this contract. Describe such capabilities as extension work only
when an owning implementation and its current contract exist.

## Deferred designs

Planning records can describe proposed extensions, but a proposal does not
establish a runtime package, service, configuration key, or public API. Verify
each such claim against the current source and active tests before documenting
it as implemented.
