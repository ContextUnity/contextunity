---
id: BKL-CORE-001
title: "Ghost — adaptive cross-platform/native project interface"
doc_type: backlog
status: planned
services:
  - core
  - router
  - forge
kind: idea
priority: low
problem: "Users interacting with a ContextUnity project via voice, text, or mobile/desktop touch need an adaptive native surface rendered from a closed component/action catalog rather than a fixed web dashboard menu."
trigger: "Promote after AG-UI + A2UI contracts are proven on web consumers and a concrete native/mobile client target is selected."
depends_on:
  - P-204
owners:
  - services/router/src/contextunity/router/modules/protocols/
---

# Ghost — adaptive cross-platform/native project interface

## Product thesis

Ghost is a product extension (not a sixth core service or compiler authority):

`voice / text / touch -> project-scoped Router turn -> answer + evidence refs + validated A2UI surface events -> native Ghost component renderer -> user-confirmed action intent -> typed owner API`

## Key architectural boundaries

- **Not a Python `GridViewSpec` client:** Ghost consumes a language-neutral server-driven UI protocol (versioned A2UI catalog JSON Schema + declarative JSONL surface lifecycle over an authenticated ContextUnity stream adapter).
- **Deterministic numbers only:** KPIs, charts, and tables come strictly from deterministic owner APIs/traces, never LLM-fabricated figures.
- **No authority expansion:** Ghost displays security/review evidence and dispatches confirmed action intents to owner APIs; it never owns Router guidance policy, Shield Effect Authorization, or Brain storage.
- **Mandatory pre-build discovery gate:** Before writing native code, rescan the Rust/native generative-UI ecosystem (A2UI Rust parser/renderer vs generated strict Serde/Protobuf tagged-union contract) and record an ADR with a working spike.
