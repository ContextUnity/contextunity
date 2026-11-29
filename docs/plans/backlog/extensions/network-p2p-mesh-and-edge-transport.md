---
id: BKL-EXT-004
title: "Network Extension: P2P, WireGuard/Tailscale Mesh, mDNS, and Edge Relay Transport"
doc_type: backlog
status: planned
services:
  - core
  - router
  - shield
kind: idea
priority: low
problem: "Multi-site edge deployments and decentralized Seed/artifact distribution may eventually need WireGuard/Tailscale overlays, mDNS discovery, or P2P relay transports beyond standard gRPC/Redis."
trigger: "Post-1.0 when multi-site edge or P2P ContextHub distribution is required."
---

# Network Extension: P2P, WireGuard/Tailscale Mesh, mDNS, and Edge Relay Transport

## Idea Summary

Optional networking extension family layering WireGuard/Tailscale mesh, mDNS local discovery, and P2P/edge relay transport over core's abstract `ContextNet` hooks without coupling core platform milestones to overlay networking.
