---
title: "ADR-0008: Recovery is not Continuity"
doc_type: adr
---

# ADR-0008: Recovery is not Continuity

## Status
Accepted

## Context
When a service or agent session crashes and restarts, restoring its memory to look exactly as it did before the crash can hide the failure from observability systems. This creates a false sense of uninterrupted continuity, complicating debugging and audit trails.

## Decision
**Recovery ≠ Continuity**. A recovered session is not a continuous session, and the system must record the interruption explicitly.

## Alternatives considered
* Transparent recovery where the session resumes identically without any marker. (Rejected: hides faults and breaks the UDB fault/recovery causal chain defined by ADR-0014).

## Consequences
* Router records `RecoveryEvidence` for a comparable successful retry of a
  recorded Brain-read fault; the evidence remains linked to the UDB case.
* A general session-continuity ledger is not a current runtime contract.
  Recovery paths must not present an interruption as uninterrupted execution.

## Non-goals
* Preventing automatic recovery (recovery should still be automatic, but properly logged).
