---
id: BKL-EXT-006
title: "M2M Economy: Agent Hiring, Temporal Escrow, Shield Wallets, and Experience Tokenization"
doc_type: backlog
status: planned
services:
  - shield
  - worker
  - router
  - brain
kind: idea
priority: low
problem: "Autonomous cross-organization agent collaboration and paid ContextSeed / capability exchange require verifiable settlement, escrow guarantees, and Shield-governed wallet custody so neither hiring nor executing agents can cheat or expose raw credentials."
trigger: "After B-501 ContextSeed, BKL-EXT-002 ContextHub, BKL-ROUTER-002 A2A federation, and BKL-SHIELD-001 Ed25519 licensing are mature."
depends_on:
  - B-501
owners:
  - services/shield/src/contextunity/shield/secrets/
  - services/worker/src/contextunity/worker/
---

# M2M Economy: Agent Hiring, Temporal Escrow, Shield Wallets, and Experience Tokenization

## Summary

Capture the long-term Evolutionary Horizon track from the ContextUnity Manifesto for governed machine-to-machine economic exchange:

- **Shield-Governed Wallets**: Private keys and spending limits isolated inside `ShieldVault` with `S-101` `EffectAuthorization` and per-tenant budget caps; agents emit payment/hire intents and never touch wallet keys.
- **Temporal Escrow Workflows**: Durable `PATH T` escrow orchestration releasing settlement only after `WorkerTestMan` / verifier proofs and signed delivery receipts satisfy the agreed contract.
- **Experience & Seed Licensing**: Monetized or quota-metered exchange of signed `ContextSeed` packages and specialized A2A capabilities through `ContextHub` (`BKL-EXT-002`) under `BKL-SHIELD-001` cryptographic licensing.
