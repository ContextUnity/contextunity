---
id: BKL-ROUTER-003
title: "Hypothesis-Driven Research Graph Template"
doc_type: backlog
status: planned
services:
  - router
  - worker
  - brain
kind: research
priority: low
problem: "Deep multi-source inquiries need structured hypothesis generation, falsification, contradiction tracking, and gap-driven follow-up beyond a single-pass prompt."
trigger: "After R-201 and W-201 (TestMan) exist to benchmark a hypothesis-driven graph against a simpler direct research baseline on a real versioned dataset."
depends_on:
  - R-201
  - W-201
---

# Hypothesis-Driven Research Graph Template

## Research Question

Does a reusable compiled Router graph (`subject resolution -> hypotheses & falsification criteria -> parallel tool evidence collection -> claim extraction & contradiction check -> gap-driven supplementary pass -> report + optional BrainEngram proposal`) measurably beat a direct research graph on accuracy, completeness, and uncertainty calibration at acceptable token cost?

## Promotion Guardrails

- No new service, manifest schema field, or Brain storage primitive.
- Inspired by arXiv:2605.10224, but adopts no paper-claimed gains without a head-to-head `WorkerTestMan` (`W-201`) benchmark on a versioned holdout dataset.
