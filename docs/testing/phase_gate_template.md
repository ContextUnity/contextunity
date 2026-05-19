# Phase Gate Template

## Phase Summary
- **Phase:** [Number] - [Title]
- **Owner:** [Agent/Human]

## ACDD Readiness Checklist (Per Feature)
- [ ] **Golden Scenario:** Golden tests or explicit acceptance scenarios written.
- [ ] **Contract Documentation:** Human-readable goals, I/O, permissions, and invariants documented.
- [ ] **Interface:** Minimal usable surface defined (API, CLI, Config).
- [ ] **Agent Skill:** Skill created in `.agents/skills/` (Agents can use the feature).
- [ ] **Development:** Implementation matches the contract, golden tests pass.

## System Readiness Checklist
- [ ] Rollback rule tested and verified.
- [ ] Tenant Isolation proven (tests passing).
- [ ] Performance metrics within SLAs.
- [ ] Tracing and logs correctly emit to UniversalDebugBus.
- [ ] Idempotent behaviors / failure states proven.

## Approval
- **Status:** [Ready | Blocked]
- **Notes:** ...
