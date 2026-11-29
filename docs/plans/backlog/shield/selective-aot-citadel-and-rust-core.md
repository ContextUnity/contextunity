---
id: BKL-SHIELD-005
title: "Shield selective AOT compilation (Citadel) and potential Rust core rewrite"
doc_type: backlog
status: planned
services:
  - shield
kind: deferred
priority: low
problem: "Closed-source Shield modules and high-throughput normalization/crypto/scanning hot paths may eventually require native binary protection (Nuitka AOT per ADR-0012) or a full Rust/PyO3 core rewrite once the Python 1.0 contracts stabilize."
trigger: "Revisit after Shield 1.0 Python contracts stabilize and profiling or commercial packaging justifies either Nuitka AOT or a Rust rewrite."
depends_on:
  - S-201
owners:
  - services/shield/
---

# Shield selective AOT compilation (Citadel) and potential Rust core rewrite

## Consolidated direction

- **Option A — Selective Nuitka AOT (Citadel boundary, `ADR-0012`)**: compile closed-source Shield security/policy modules into native `.so` artifacts in release builds while keeping Python contracts identical.
- **Option B — Full or hot-path Rust rewrite (`PyO3` or native Rust gRPC service)**: rewrite Shield's hot path (text normalization, PII/firewall scanning, crypto/signing) or the entire Shield service in Rust after 1.0 API stabilization for both native performance and binary distribution without Python AOT tooling friction.
- Pairs with [commercial-ed25519-licensing](commercial-ed25519-licensing.md) when commercial packaging begins.
