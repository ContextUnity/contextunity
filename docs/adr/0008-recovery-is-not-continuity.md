# ADR-0008: Recovery is not Continuity

## Status
Accepted

## Context
When a service or agent session crashes and restarts, restoring its memory to look exactly as it did before the crash can hide the failure from observability systems. This creates a false sense of uninterrupted continuity, complicating debugging and audit trails.

## Decision
**Recovery ≠ Continuity**. A recovered session is not a continuous session, and the system must record the interruption explicitly.

## Alternatives considered
* Transparent recovery where the session resumes identically without any marker. (Rejected: hides faults, breaks the causal chain in the Event Journal).

## Consequences
* The ContinuityLedger must mark recovered state honestly.
* Agents resuming work after a crash or eviction must be aware they are in a recovered state.
* The Event Journal will show an explicit recovery event rather than a seamless continuation.

## Non-goals
* Preventing automatic recovery (recovery should still be automatic, but properly logged).
