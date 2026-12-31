---
id: BKL-BRAIN-004
title: "Multi-Space Embeddings for Tenant, Project, and Graph Isolation"
doc_type: backlog
status: planned
services:
  - brain
  - core
kind: idea
priority: medium
problem: "Current BrainCell storage binds one vector column/dimension globally; mixing different embedding models (even at identical dimensionality) corrupts nearest-neighbor similarity and complicates zero-downtime model upgrades."
trigger: "When tenants or projects require distinct embedding models/providers or safe side-by-side re-embedding migrations."
depends_on:
  - B-001
---

# Multi-Space Embeddings for Tenant, Project, and Graph Isolation

## Idea Summary

Introduce explicit versioned embedding spaces keyed by `(provider, model, version, dimension)` so nearest-neighbor queries never mix incompatible vector spaces, tenants can bind own provider credentials/budgets, and re-embedding migrations run safely side-by-side before atomic cutover.
