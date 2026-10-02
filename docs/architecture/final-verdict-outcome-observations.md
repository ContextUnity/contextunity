---
title: "FinalVerdict and OutcomeObservation"
doc_type: architecture
---

# FinalVerdict and OutcomeObservation

## Terminal verdict

ContextRouter may add a closed `FinalVerdict` to canonical terminal Execution
Trace v1 when
`verdict.final_enabled` is enabled. The flag defaults off; C0 rejects enabling
it without `verdict.mid_exec_enabled`, and the path requires the secured
RouterCensor policy and independent verifier progress evidence. Missing
success evidence closes as `human_review_required`; gate-off retains Trace v1–v5
behavior.

`FinalVerdict` records terminal status/reason, verifier and policy refs, bounded
accounting totals, final fault class, and attribution candidates. It contains no
Q-value or mutation instruction.

## Outcome observation submission

Delayed facts use Brain's `ReportOutcomeObservation` ContextUnit RPC or:

```bash
contextunity memory outcomes report \
  --trace-id <uuid> --graph-run-id <uuid> --verdict-digest <sha256> \
  --kind verified_success --review-id <immutable-review-id> \
  --idempotency-key <stable-delivery-key>
```

The initial source authority is `operator_review/v1`; the RPC requires
`admin:write` (or `admin:all`). General `memory:write` cannot submit outcomes.
The caller cannot provide a Synapse id, Q value, policy version, or formula.
Brain resolves the immutable Trace/FinalVerdict under the verified token tenant,
stores the observation, and applies eligible canonical Synapse updates in the
same SQLite/Postgres transaction. Applied effects use the normalized,
tenant-scoped `outcome_synapse_effects` ledger. Composite database constraints bind every effect to an Observation,
Trace and Synapse in the same tenant. `neutral` is always `no_change`; timestamps canonicalize to UTC before
idempotency hashing. Identical replay returns `duplicate`;
conflicting replay, cross-tenant refs, missing/mismatched verdicts, disabled
gates, and non-agent failures fail closed or produce `no_change`.

## Configuration and replay behavior

Configuration:

```yaml
# Router C0
verdict:
  mid_exec_enabled: false
  final_enabled: false

# Brain C0
synapses:
  enabled: false
  outcome_resolver_enabled: false
  outcome_policy_version: contextunity.outcome-resolution/v1
```

Environment equivalents are `CU_ROUTER_VERDICT_FINAL_ENABLED`,
`CU_BRAIN_OUTCOME_RESOLVER_ENABLED`, and `CU_BRAIN_OUTCOME_POLICY_VERSION`.
Outcome observations are immutable portable records; importing them never
replays their already-recorded learning effect.
