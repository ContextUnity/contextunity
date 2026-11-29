---
id: BKL-BRAIN-005
title: "Halfvec, Delta Encoding, Custom Codecs, and AOEP-Lite Fault Research"
doc_type: backlog
status: planned
services:
  - brain
  - router
  - core
kind: research
priority: low
problem: "Speculative storage/codec optimizations (half-precision vectors, delta-encoded snapshots, generated custom codecs) and formal always-on persistent-state fault benchmarks (AOEP-Lite, arXiv:2606.30306) lack measured production bottlenecks today."
trigger: "Re-evaluate halfvec/delta only when vector RAM or artifact storage benchmarks show a verified bottleneck; run AOEP-Lite perturbation tests over B-201/B-301 once WorkerTestMan (W-201) lands."
depends_on:
  - B-201
  - B-301
  - W-201
---

# Halfvec, Delta Encoding, Custom Codecs, and AOEP-Lite Fault Research

## Consolidated Research Tracks

1. **Storage & codec optimizations (`CU-304`/`CU-318` superseded)**: half-precision vector storage (`halfvec`), delta encoding for versioned artifacts, and sandboxed custom codecs remain deferred until real benchmarks prove full-precision vectors and JSON/TOON are insufficient.
2. **AOEP-Lite persistent-state fault evaluation & hash-chained compliance audit**: use the 6-axis persistent-state perturbation cases (authority, scope, mutability, provenance, recoverability, actionability) as adversarial `WorkerTestMan` checks over `B-201` governance/`ProblemThread` and `B-301` anti-resurrection; evaluate standalone cryptographic hash-chained continuity receipts only if regulated external compliance ever requires them beyond `B-201` `ProblemThread` + Shield-signed `_audit` (`S-201`).
