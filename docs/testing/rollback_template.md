---
title: "Rollback Template"
doc_type: contract
---

# Rollback Template

## Trigger Condition
[Define what event or failure rate triggers the rollback]

## Execution Steps
1. [Stop or disable the affected production caller through its supported gate.]
2. [Use the owning service's supported state recovery and deployment procedure.]
3. [Restore the affected service version and verify its dependency configuration.]

## Verification
- [ ] Verify health through the service's actual authenticated protocol.
- [ ] Verify tenant-scoped state through the owning service's read contract.
