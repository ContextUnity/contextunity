---
title: "Rejected and Legacy Terms"
doc_type: guide
---

# Rejected and Legacy Terms

This document lists legacy terms that are no longer allowed in public documentation, new code, or PRs. Use the canonical targets instead.

Legacy names are allowed ONLY when documenting verified current implementation paths.

## Rejected identifiers and labels

| Legacy / Current Term | Canonical Target |
| -- | -- |
| ContextZero | Describe the current security or PII component by its source module and service owner. |
| ContextView | ContextForge dashboard |
| ContextWorkshop | ContextForge dashboard for surviving operator views |
| knowledge nodes | `cells` / BrainCell |
| taxonomy path | `scope_path` |
| agent experiences | `synapses` / BrainSynapse |
| knowledge edges | `cell_edges` |
| bare `admission` | Use the specific owner term below. |
| read admission / Brain read admission | Read Bulkhead |
| admission state for BrainEngram | `governance_state` / Engram Governance State |
| PlanAdmissionPreview | Use “preflight result” as prose unless an owning runtime type exists. |
| PlanAdmissionResult | Use “compiler result” as prose unless an owning runtime type exists; execution permission remains a separate owner-specific check. |
| generic ExecutionAuthorizationDecision | Name the existing owner-specific authorization check from source; do not invent a shared contract. |
| compiler admission | Compilation or validation result |
| security admission | Shield classification or the applicable owner-specific authorization check |
| model/catalog admission | Qualification, when an implemented owner defines it |
| peer/delegation admission | Eligibility, when an implemented owner defines it |
| profile admission | The current profile allowlist check |
| experience admission | Experience curation or memory promotion |

## Preferred owner vocabulary

For definitions of the canonical targets, see the [Canonical Vocabulary](./canonical_vocabulary.md).
