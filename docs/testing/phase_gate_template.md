---
title: "Phase Gate Template"
doc_type: contract
---

# Phase Gate Template

## Phase Summary
- **Phase:** [Number] - [Title]
- **Owner:** [Agent/Human]

## Architecture Readiness Checklist (Per Feature)
- [ ] **Golden Scenario:** Golden tests or explicit acceptance scenarios written.
- [ ] **Contract Documentation:** Human-readable goals, I/O, permissions, and invariants documented.
- [ ] **Interface:** Minimal usable surface defined (API, CLI, Config).
- [ ] **Agent usability:** CLI/MCP/skill exists when an agent must operate the feature, or `N/A` is justified for an internal storage/contract seam.
- [ ] **Development:** Implementation matches the contract, golden tests pass.

## System Readiness Checklist
- [ ] Rollback rule tested and verified.
- [ ] Tenant Isolation proven (tests passing).
- [ ] Performance metrics within SLAs.
- [ ] A bounded graph/run persists its Brain Execution Trace; an applicable negative path reaches idempotent UDB occurrence ingestion or the bounded metadata-only DLQ-0 fallback. OTel exporter failure, when configured, is isolated from both product records.
- [ ] Idempotent behaviors / failure states proven.

## Approval
- **Status:** [Ready | Blocked]
- **Notes:** ...
