---
id: BKL-WORKER-001
title: "Agent browser primitive via Obscura (Rust headless V8/CDP engine)"
doc_type: backlog
status: planned
services:
  - worker
  - shield
  - core
kind: idea
priority: low
problem: "Heavy Chromium/Playwright containers consume excessive RAM/startup latency for agent web navigation and extraction tasks; a lightweight Rust headless browser (Obscura) could offer a faster sandboxed browser primitive."
trigger: "Promote after WorkerSandman (W-102) and Shield Effect Authorization (S-101) stabilize and an agent workflow requires high-density headless browsing."
depends_on:
  - W-102
  - S-101
owners:
  - services/worker/
---

# Agent browser primitive via Obscura (Rust headless V8/CDP engine)

## Distilled idea

- Evaluate and wrap **Obscura** (lightweight Rust headless V8/CDP engine) as an optional sandboxed browser capability inside `WorkerSandman` (`W-102`).
- All outbound network fetches remain gated by Shield `EffectAuthorizationDecision` (`S-101`) with strict URL/domain allowlists, payload/DOM size ceilings, and zero ambient host credentials.
