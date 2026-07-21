# Phase 1 Storage Reset Handoff

> Historical Phase 0 → Phase 1 handoff. Current schema and behavior must be
> verified against Brain migrations/stores and the planner.

Status: Phase 0 handoff complete
Owner issue: CU-241
Target phase: Phase 1 / CP-1a

## Purpose

Phase 1 starts from a recorded breaking storage reset. This document hands the
storage naming decision to Phase 1 without implementing the migration in Phase 0.

The policy is fixed: durable Brain memory is still pre-production, so Phase 1
proves a breaking rename/drop reset instead of carrying long-lived compatibility
views or dual public names.

## Canonical Map

| Legacy identifier | Canonical Phase 1 target | Phase 1 handling |
| --- | --- | --- |
| `blackboard_records` | `blackboard` | Rename/drop before new Blackboard work lands. |
| `knowledge_nodes` | `cells` | Rename/drop before BrainCell public work lands. |
| `taxonomy_path` | `scope_path` | Rename column after `knowledge_nodes -> cells`. |
| `agent_experiences` | `synapses` | Rename/drop; public BrainSynapse RPCs remain Phase 2. |
| `knowledge_edges` | `cell_edges` | Rename/drop; CellEdges retrieval remains later phase work. |
| `agent_traces` | `event_journal` | Historical physical rename/drop target. The v0 columns land in the same preflight, but ADR-0014 classifies this table as a legacy Execution Trace storage bridge; no generic Event Journal product/API follows from the name. |

Future terms `engrams` and `engram_view` are reserved canonical names. Phase 1
must not implement full BrainEngram behavior unless explicitly scoped by a later
phase gate.

## Migration Assumptions

- Phase 1 owns the actual Alembic/DDL migration.
- The reset is allowed to be breaking before CP-1 acceptance.
- Fresh local and service-backed databases must expose canonical names after the preflight.
- Existing legacy names may appear only in migration, audit, or bridge documents.
- New SDK methods, Router platform tools, manifests, public docs, examples, and tests must use canonical names after the preflight.

## Compatibility Policy

Long-lived compatibility views are rejected for public contracts.

Short-lived local recovery aliases are allowed only when all of these are true:

- They are quarantined in migration/recovery code.
- They are not referenced by public SDK, Router tool, manifest, or docs examples.
- They have a removal point before CP-1 acceptance.
- They are covered by a code scan proving no new public dependency exists.

## Rollback Boundary

Before CP-1 acceptance, rollback may restore from a preflight backup and return
to legacy physical names.

After CP-1 acceptance, legacy names are not supported rollback targets. Failures
must be fixed forward against canonical storage.

## Phase 1 Proof Required

Phase 1 must prove:

- canonical schema names are live;
- handlers, SDK, Router tools, tests, and docs use canonical names;
- RLS/tenant policies exist for selected Brain memory and event surfaces;
- legacy names are absent from public surfaces except explicit migration notes;
- rollback instructions are recorded before data is promoted.

## Source Links

- `contextunity/docs/architecture/legacy_to_canonical_bridge.md`
- `planner/roadmap/phase-01/phase-01.md` section `1.0 - Prove canonical Brain storage policy`
