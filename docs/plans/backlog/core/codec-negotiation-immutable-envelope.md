---
id: BKL-CORE-008
title: "Immutable Envelope, Mutable Payload, and Wire CodecNegotiation"
doc_type: backlog
status: planned
services:
  - core
  - router
  - shield
kind: idea
priority: medium
problem: "At high inter-agent message frequencies (>1000 msg/s) or for dense payloads (spatial states, tensor partials, high-volume swarm streams), JSON/Struct serialization in ContextUnit becomes a CPU and wire bottleneck, while Router, Shield, and observability still require an unmodifiable, inspectable envelope."
trigger: "After R-501 TOON ContextProjection and BKL-EXT-004 P2P Mesh or BKL-EXT-001 Spatial reach high-frequency inter-agent workloads."
depends_on:
  - R-501
owners:
  - packages/core/protos/contextunit.proto
  - packages/core/src/contextunity/core/toon/
---

# Immutable Envelope, Mutable Payload, and Wire `CodecNegotiation`

## Summary

Introduce wire-level payload codec negotiation on `ContextUnit` following the **Immutable Envelope, Mutable Payload** principle:

- **Immutable Envelope**: `id`, `origin`, `target`, `timestamp`, `signature`, `trace_id`, `causality`, `headers`, and `codec` remain byte-transparent so Router, Shield, and audit pipelines never deserialize opaque payloads to route, verify, or trace.
- **Mutable Payload**: Negotiable codecs (`json` default, `toon`, `tensor-f16`, and governed sandboxed WASM codecs) declared via the `codec` envelope field.
- **Fail-Safe Negotiation**: Receivers that do not support a declared codec return a typed `CodecRejection`, causing senders to fall back deterministically to `json`.
- **Governed Executable Codecs**: Any future WASM codec must pass `S-202` Constitution + `HarmlessInvariant`, carry a content SHA-256 fingerprint, and execute without host filesystem or network access.
