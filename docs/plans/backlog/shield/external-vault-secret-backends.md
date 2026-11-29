---
id: BKL-SHIELD-002
title: "External secret vault backends (HashiCorp Vault and AWS Secrets Manager)"
doc_type: backlog
status: planned
services:
  - shield
kind: deferred
priority: medium
problem: "Enterprise deployments using external KMS/Vault infrastructure need pluggable SecretBackend adapters for HashiCorp Vault and AWS Secrets Manager alongside built-in env, SQLite, and PostgreSQL stores."
trigger: "Promote when an enterprise deployment requires external Vault/Secrets Manager integration; straightforward to verify against local Docker Vault / LocalStack stacks."
depends_on:
  - S-001
owners:
  - services/shield/src/contextunity/shield/secrets/
---

# External secret vault backends (HashiCorp Vault and AWS Secrets Manager)

## Scope

- Implement `VaultSecretStore` (HashiCorp Vault KV v2 + AppRole/Kubernetes auth) and optional `AwsSecretsManagerStore` conforming to `SecretBackend`.
- Preserve `S-001` project/path/tenant isolation, versioning, rotation, and `SecurityAuditRecord` contracts identically to `PgSecretStore`.
- Verify end-to-end against local container stacks (`vault` dev server / `localstack`) before production admission.
