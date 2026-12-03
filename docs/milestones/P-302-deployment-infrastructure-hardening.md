---
id: P-302
title: "Deployment Infrastructure Hardening: Provisioned Secrets, Authenticated Data Stores, and Least-Privilege Containers"
doc_type: contract
status: planned
services:
  - core
  - router
  - brain
  - shield
  - worker
  - forge
release: "0.6"
owners:
  - infrastructure/ansible/
  - infrastructure/docker/
  - docker-compose.yml
depends_on: []
invariants:
  - "INV-INFRA-NO-DEFAULT-SECRETS: Ansible and compose deployments refuse to render a service whose required secret (session secret, database password, master key) is unset; no template ships a working default password outside the local dev compose profile."
  - "INV-INFRA-AUTHENTICATED-STORES: Redis, PostgreSQL, and Temporal endpoints reachable from another host require authentication and TLS, listen only on declared interfaces, and are firewalled to declared source ranges."
  - "INV-INFRA-LEAST-PRIVILEGE: Service images run as a non-root user from pinned base and tool images; Ansible connects with host-key verification as a non-root user with privilege escalation per task; inventories with real hosts stay out of Git."
---

# Deployment Infrastructure Hardening

## Outcome and Purpose

Close the infrastructure findings from the 2026-12-03 audit (`I1`–`I6`) in
`0.6` so the first production-like deployments of `0.7` services start from
authenticated stores and provisioned secrets.

The 2026-12-03 hotfixes for audit `C1` (no `shield_secret_backend` in
`roles/cu_service/templates/shield.yml.j2` and compose) and `C3` (Temporal
`start-dev --ip 0.0.0.0` and open `ufw` rules in `roles/temporal` and
`roles/common/tasks/main.yml`) edit some of the same files. Re-verify those
files before the first claim; this milestone does not re-admit those fixes.

This milestone sits in the `P-30x` band: platform verification, deployment
infrastructure, and release gates. Authority:
[local/prod parity](../architecture/local-prod-parity.md),
[security model](../architecture/security-model.md).

---

## Tasks in this milestone

### task: provisioned-secrets-and-credentials

```yaml
task_ref: provisioned-secrets-and-credentials
target: "Provision FORGE_SESSION_SECRET and every database/Temporal password from vaulted inventory variables, fail rendering when unset, and run tenant registration with the Shield master key under a non-root service user"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - infrastructure/ansible/roles/cu_service/templates/
  - infrastructure/ansible/roles/postgres/
  - infrastructure/ansible/roles/temporal/
  - infrastructure/ansible/playbooks/register_tenant.yml
  - infrastructure/ansible/inventory/hosts.yml.example
status: planned
invariants:
  - "INV-INFRA-NO-DEFAULT-SECRETS"
acceptance_criteria:
  - "I1 (roles/cu_service/templates/forge.env.j2: no FORGE_SESSION_SECRET anywhere): GIVEN an Ansible Forge deployment WHEN rendered THEN forge.env carries FORGE_SESSION_SECRET from a vaulted variable, and rendering fails when the variable is unset."
  - "I3 (ansible postgres/temporal default('..._dev_password')): GIVEN postgres and temporal roles WHEN the password variable is unset THEN the play fails instead of using a default password."
  - "I6 (playbooks/register_tenant.yml runs contextshield as root without master key; PLAUSIBLE, re-verify): GIVEN tenant registration WHEN the playbook runs THEN contextshield executes as the Shield service user with the configured master key file, or the play fails."
```

### task: authenticated-network-data-stores

```yaml
task_ref: authenticated-network-data-stores
target: "Require Redis authentication and TLS, restrict PostgreSQL listen addresses with hostssl pg_hba rules, and apply the same posture to compose services that bind beyond loopback"
contract_revision: 1
depends_on:
  - provisioned-secrets-and-credentials
tags: [default]
scope:
  - infrastructure/ansible/roles/redis/
  - infrastructure/ansible/roles/postgres/
  - infrastructure/ansible/roles/cu_service/templates/
  - docker-compose.yml
status: planned
invariants:
  - "INV-INFRA-AUTHENTICATED-STORES"
acceptance_criteria:
  - "I2 (Redis without password/TLS in compose and Ansible): GIVEN a deployed Redis WHEN a client connects without credentials or TLS from another host THEN the connection is refused; services connect with rediss:// and a password from inventory."
  - "I3 (postgres listen '*', pg_hba without hostssl): GIVEN the postgres role WHEN rendered THEN listen_addresses names declared interfaces only and remote pg_hba entries are hostssl with scram-sha-256."
```

### task: least-privilege-images-and-ansible-posture

```yaml
task_ref: least-privilege-images-and-ansible-posture
target: "Run service images as a non-root user from pinned images, keep dev-only defaults out of shared compose profiles, and enable Ansible host-key checking with a non-root connection user and per-host client certificates"
contract_revision: 1
depends_on:
  - provisioned-secrets-and-credentials
tags: [default]
scope:
  - services/brain/Dockerfile
  - services/forge/Dockerfile
  - services/router/Dockerfile
  - services/shield/Dockerfile
  - services/worker/Dockerfile
  - infrastructure/docker/
  - infrastructure/ansible/ansible.cfg
  - infrastructure/ansible/inventory/
status: planned
invariants:
  - "INV-INFRA-LEAST-PRIVILEGE"
acceptance_criteria:
  - "I4 (Dockerfiles without USER, uv:latest, unpinned base; compose dev defaults incl. FORGE_SESSION_SECRET): GIVEN every service image WHEN built THEN it pins base and uv images by version or digest and runs as a non-root USER; dev-only default secrets live only in an explicit local dev compose profile."
  - "I5 (ansible.cfg host_key_checking=False, ansible_user root, inventory in Git, single shared client cert): GIVEN the Ansible configuration WHEN a play connects THEN host keys are verified, the connection user is non-root with become per task, only hosts.yml.example is tracked, and each host receives its own client certificate."
```
