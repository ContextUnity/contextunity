---
id: BKL-ROUTER-004
title: "Small Local Models Qualification and Learned Routing Research"
doc_type: backlog
status: planned
services:
  - router
  - worker
kind: idea
priority: low
problem: "Bounded low-risk Router tasks (intent detection, retrieval hints, fact/relation extraction, ACP preprocessing) still rely on larger hosted models, while future local architectures (1B-class models, latent-recurrent runtimes) or learned routing hints lack measured TestMan baselines."
trigger: "After W-201 (WorkerTestMan) provides reproducible cross-hardware quality, schema-fidelity, abstention, latency, and VRAM benchmarks."
depends_on:
  - W-201
---

# Small Local Models Qualification and Learned Routing Research

## Consolidated Scope

Consolidates earlier standalone evaluations (`MiniCPM5-1B`, latent-recurrent looped transformers like MELT, and learned routing coordinator research) into one evaluation track:

1. **Bounded local small-model tier**: qualify 1B–3B class local runtimes (Ollama/vLLM/SGLang, including future latent-recurrent architectures when publicly released) strictly as *proposers* behind fixed graphs, closed schemas, Shield validation, and larger-model fallback on rejection/abstention. Targets: `detect_intent`, auto-extract, and ACP preprocessing.
2. **Quantitative resource profiles (deferred)**: extend `ModelCatalogEntry` with measured VRAM / KV-bytes / TTFT / throughput fields only if a real `RouterConductor` caller needs hardware-aware selection.
3. **Learned routing coordinator (deferred)**: `RouterConductor` / `CheapestViable` + `BrainSynapse` Q-values remain the deterministic authority. Only investigate shadow `RouteHintCandidate` models if `WorkerTestMan` baselines prove material misroutes or unnecessary frontier escalations that deterministic policy cannot fix.
