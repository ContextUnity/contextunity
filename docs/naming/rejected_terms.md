# Rejected and Legacy Terms

This document lists legacy terms that are no longer allowed in public documentation, new code, or PRs. Use the canonical targets instead.

Legacy names are allowed ONLY when documenting verified current implementation paths.

| Legacy / Current Term | Canonical Target |
| -- | -- |
| ContextZero | RouterShadower |
| ContextView | ContextForge dashboard |
| ContextWorkshop | ContextForge dashboard for surviving operator views |
| `knowledge_nodes` | `cells` / BrainCell |
| `taxonomy_path` | `scope_path` |
| `agent_experiences` | `synapses` / BrainSynapse |
| `knowledge_edges` | `cell_edges` |
| bare `admission` | Use the specific owner term below. |
| `read_admission` / Brain read admission | Read Bulkhead |
| `admission_state` for BrainEngram | `governance_state` / Engram Governance State |
| `PlanAdmissionPreview` | `TaskDAGPreflightReport` |
| `PlanAdmissionResult` | `TaskDAGCompilationResult`; execution permission remains a separate owner-specific authorization contract |
| generic `ExecutionAuthorizationDecision` | Use the concrete owner contract, such as Shield `EffectAuthorizationDecision` |
| compiler admission | Compilation or validation result |
| security admission | Shield classification or the applicable owner-specific authorization decision |
| model/catalog admission | Model Catalog Qualification |
| peer/delegation admission | Delegation Eligibility |
| profile admission | Profile Allowlist / Profile Eligibility |
| experience admission | Experience Curation / Memory Promotion |

> Note: For detailed definitions of the canonical targets, see the [Canonical Vocabulary](./canonical_vocabulary.md).
