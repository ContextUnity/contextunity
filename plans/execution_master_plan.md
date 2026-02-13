# contextunity execution master plan

updated: 2026-02-13
status: in progress

## goal

Move ContextUnity to a secure, consistent, and executable Agent-Native baseline with synchronized code/docs/plans.

## priorities

1. security boundaries first (`ContextToken` + `ContextUnit` on real paths)
2. executable cross-service paths (router -> worker -> brain)
3. one canonical source of status
4. no major expansion before stabilization

## phases

### p0: critical security and execution path

- enforce token checks at router dispatcher boundary
- enforce token checks in brain knowledge/memory handlers
- make worker sub-agent workflow executable
- remove runtime blockers in spawn path

### p1: token propagation hardening

- propagate `access_token` through dispatcher tool/runtime paths
- enforce missing/invalid token behavior in secure mode
- verify end-to-end token lineage router -> worker -> brain

### p2: configuration and architecture consistency

- unify endpoint naming (`CONTEXT_*_URL`) and defaults
- remove contradictory secure-mode behavior
- normalize tenant handling across services

### d0: documentation reconciliation

- root docs (`docs/*.md`) consolidation and stale-path cleanup
- docs sites status and content synchronization
- plans status consistency
- service docs and service `AGENTS.md` alignment
- skills/workflow guidance alignment (`.agents/`)

### d1: governance

- add recurring docs-sync workflow
- add minimal stale-doc checks

## tracking

- [ ] p0 router token enforcement complete
- [ ] p0 brain token enforcement complete
- [ ] p0 sub-agent execution path complete
- [ ] p1 end-to-end token propagation complete
- [ ] p2 config/tenant normalization complete
- [ ] d0 documentation reconciliation complete
- [ ] d1 governance checks complete

## references

- documentation alignment checklist: `docs/documentation_alignment.md`
- documentation matrix: `plans/documentation_alignment_matrix.md`
