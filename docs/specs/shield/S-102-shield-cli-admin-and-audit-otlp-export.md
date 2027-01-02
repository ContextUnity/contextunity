---
id: S-102
title: Shield CLI Platform-Admin Authority and Direct SecurityAudit OTLP Logs Export
doc_type: contract
status: planned
services:
- shield
- cli
release: '0.11'
depends_on:
- S-201
- S-002
- P-102
guidance:
  hitl: pro
owners:
- services/shield/src/contextunity/shield/cli.py
- services/shield/src/contextunity/shield/admin.py
- services/shield/src/contextunity/shield/audit_otlp.py
- packages/cli/src/contextunity/cli/commands/shield.py
- services/shield/tests/test_shield_admin_cli.py
- packages/cli/tests/test_shield_cli.py
- services/shield/src/contextunity/shield/audit.py
- services/shield/src/contextunity/shield/config.py
- services/shield/tests/test_audit_otlp_exporter.py
invariants:
- 'INV-SHIELD-ADMIN-AUDITED: Every Shield platform-admin CLI mutation requires the S-002 platform-admin principal (INV-SHIELD-PLATFORM-ADMIN-PRINCIPAL) and records an atomic SecurityAuditRecord.'
- 'INV-SHIELD-OTLP-EXPORT-BOUNDARY: Direct OTLP Logs audit export drains exclusively from the committed SecurityAuditRecord outbox, exports metadata-only records, and never blocks or rolls back Shield decisions on collector failure.'
---

# Shield CLI Platform-Admin Authority and Direct SecurityAudit OTLP Logs Export

## Outcome and Purpose

Deliver the operator-facing Shield surface in `0.11` (`P6-X` operational controls, excluding AOT compilation which stays in backlog):

1. **Shield CLI over platform-admin authority**: typed `contextunity shield` operator/admin commands for project/key/policy inspection, rotation, revocation, and audited evidence queries (reusing `S-201` typed query APIs). The platform-admin principal itself is defined by [S-002](S-002-signer-cross-tenant-policy-and-recovery.md) in `0.7`; this milestone only adds the operator CLI over it, using the credential handling of [P-102](../platform/archive/P-102-cli-operator-credential-hardening.md).
2. **Direct SecurityAudit OTLP Logs export**: non-blocking outbox worker exporting committed `SecurityAuditRecord` entries directly to configured OTLP Logs endpoints with retry/dead-letter telemetry and zero secret leakage. The exporter lives in a new `audit_otlp.py`; the old unused `telemetry.py` is deleted by [S-003](archive/S-003-shield-service-hardening.md).

Sibling boundary: the ContextUnity ACDD repository exports its own OTLP data
for ACDD runs; that exporter is ACDD-owned and shares nothing with this one.

---

## Tasks in this milestone

### task: shield-cli-platform-admin-surface

```yaml
task_ref: shield-cli-platform-admin-surface
target: "Deliver audited contextunity shield CLI and platform-admin operations over typed Shield RPC/SDK contracts"
contract_revision: 2
depends_on:
  - S-201
  - S-002:cross-tenant-policy-and-platform-admin-principal
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/commands/shield.py
  - services/shield/src/contextunity/shield/cli.py
  - services/shield/src/contextunity/shield/admin.py
  - services/shield/tests/test_shield_admin_cli.py
  - packages/cli/tests/test_shield_cli.py
status: planned
invariants:
  - "INV-SHIELD-ADMIN-AUDITED"
acceptance_criteria:
  - "GIVEN an operator with verified Shield admin authority WHEN running contextunity shield status/audit/rotate/revoke commands THEN operations execute through typed Shield RPCs and emit SecurityAuditRecord entries without printing raw secrets."
  - "GIVEN a non-admin or wrong-project token WHEN invoking admin commands THEN Shield rejects fail-closed with PERMISSION_DENIED."
subtasks:
  - subtask_ref: shield-cli-commands
    title: "Wire contextunity shield CLI subcommands through Core SDK Shield client"
  - subtask_ref: shield-admin-cli-tests
    title: "Add unit and CLI contract tests covering admin allow, unauthorized denial, and secret-safe output"
```

### task: security-audit-otlp-logs-exporter

```yaml
task_ref: security-audit-otlp-logs-exporter
target: "Implement non-blocking SecurityAuditRecord outbox exporter delivering metadata-only audit events to OTLP Logs"
contract_revision: 1
depends_on:
  - S-201
tags: [default]
scope:
  - services/shield/src/contextunity/shield/audit.py
  - services/shield/src/contextunity/shield/audit_otlp.py
  - services/shield/src/contextunity/shield/config.py
  - services/shield/tests/test_audit_otlp_exporter.py
status: planned
invariants:
  - "INV-SHIELD-OTLP-EXPORT-BOUNDARY"
acceptance_criteria:
  - "GIVEN OTLP audit export enabled WHEN SecurityAuditRecord entries commit to the outbox THEN the exporter delivers bounded OTLP LogRecords and advances outbox checkpoints idempotently."
  - "GIVEN an unreachable OTLP collector or export disabled WHEN Shield processes security decisions THEN primary decisions succeed unaffected and failed batches retry cleanly without dropping committed audit records."
subtasks:
  - subtask_ref: otlp-audit-outbox-exporter
    title: "Implement OTLP Logs outbox drainer with bounded batching, checkpointing, and metadata-only projection"
  - subtask_ref: otlp-audit-exporter-tests
    title: "Add tests for gate-off, successful OTLP delivery, collector outage isolation, and idempotent retry"
```
