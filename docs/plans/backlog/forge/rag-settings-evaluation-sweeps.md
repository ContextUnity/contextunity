---
id: BKL-FORGE-001
title: "RAG Settings Evaluation Framework (Config Sweeps and Calibrated LLM Judging)"
doc_type: backlog
status: planned
services:
  - forge
  - worker
  - router
  - rag
kind: research
priority: medium
problem: "Selecting RAG retrieval caps, rerank modes, and model/temperature parameters is currently manual and anecdotal; repeatable parameter sweeps with calibrated judging are needed on top of WorkerTestMan."
trigger: "After W-201 (WorkerTestMan), F-201 (Evaluation Workspace), and B-202 (human-calibrated LLM-judge oracle governance) are active."
depends_on:
  - W-201
  - F-201
  - B-202
---

# RAG Settings Evaluation Framework (Config Sweeps and Calibrated LLM Judging)

## Research Scope

- Re-target the legacy `services/cu/router/...` concept onto modern `WorkerTestMan` (`W-201`), `F-201` Evaluation Workspace, and `B-202` calibrated LLM-judge governance:
  - Generate bounded parameter-sweep matrices over RAG retrieval caps, reranking modes, and generation settings.
  - Evaluate against sanitized/synthetic golden corpora with isolated judge prompts (no production secrets, PII-redacted aggregate reports).
  - Rank configurations by quality, citation fidelity, latency, and token cost.
