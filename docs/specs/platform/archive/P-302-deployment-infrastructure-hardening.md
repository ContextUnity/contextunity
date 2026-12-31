---
id: P-302
title: 'Deployment Infrastructure Hardening: Provisioned Secrets, Authenticated Data Stores, and Least-Privilege Containers'
doc_type: contract
status: completed
services:
- core
- router
- brain
- shield
- worker
- forge
release: '0.6'
owners:
- infrastructure/ansible/
- infrastructure/docker/
- docker-compose.yml
depends_on: []
invariants:
- 'INV-INFRA-NO-DEFAULT-SECRETS: Ansible and compose deployments refuse to render a service whose required secret (session secret, database password, master key) is unset; no template ships a working default password outside the local dev compose profile.'
- 'INV-INFRA-AUTHENTICATED-STORES: Redis, PostgreSQL, and Temporal endpoints reachable from another host require authentication and TLS, listen only on declared interfaces, and are firewalled to declared source ranges.'
- 'INV-INFRA-LEAST-PRIVILEGE: Service images run as a non-root user from pinned base and tool images; Ansible connects with host-key verification as a non-root user with privilege escalation per task; inventories with real hosts stay out of Git.'
closure:
  status: completed
  closed_at: 2026-12-03T20:44:38.227Z
  target_base: main
  target_base_commit: 860e87dac74e569a650f7007c998b9d85b819eb8
  task_receipts:
    authenticated-network-data-stores:
      run_id: P-302-20261203093352-1929577-1
      node_cursor: root:authenticated-network-data-stores.deliver
      gate_id: deliver
      worker_id: p302-codex-reviewer-t2-3
      claim_revision: 1
      contract_revision: 5
      candidate_tree: 209652480610a775b7794ba432595d85dcedff42
      committed_oid: 02d96fd8ae4c706f5720ee6e252ba8c9722777eb
      accepted_at: 2026-12-03T17:14:40.670Z
      rollup:
        verified_invariants:
          applicable:
          - INV-INFRA-AUTHENTICATED-STORES
          verified: []
    least-privilege-images-and-ansible-posture:
      run_id: P-302-20261203093352-1929577-1
      node_cursor: root:least-privilege-images-and-ansible-posture.deliver
      gate_id: deliver
      worker_id: p302-codex-reviewer-t3-2
      claim_revision: 3
      contract_revision: 5
      candidate_tree: 8de5538c2f25e0691ba306f42d1c5d1893ec058a
      committed_oid: 72731fc3a493a988665f8c296cc73b3b600c89e5
      accepted_at: 2026-12-03T16:43:04.490Z
      rollup:
        verified_invariants:
          applicable:
          - INV-INFRA-LEAST-PRIVILEGE
          verified: []
    provisioned-secrets-and-credentials:
      run_id: P-302-20261203093352-1929577-1
      node_cursor: root:provisioned-secrets-and-credentials.deliver
      gate_id: deliver
      worker_id: p302-codex-reviewer-t1-3
      claim_revision: 1
      contract_revision: 9
      candidate_tree: 4aaf5dea5be3b2e8e4aeeaa9eff30def871db6a9
      committed_oid: a6b53fb3e256621f218cdddaae9e4e0f4dc797a9
      accepted_at: 2026-12-03T16:13:01.497Z
      rollup:
        verified_invariants:
          applicable:
          - INV-INFRA-NO-DEFAULT-SECRETS
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-INFRA-NO-DEFAULT-SECRETS
      - INV-INFRA-AUTHENTICATED-STORES
      - INV-INFRA-LEAST-PRIVILEGE
      verified: []
    decisions:
    - 'P-302 blueprint decisions (re-verified live files after 0.6.1 C1/C3 hotfix 860e87da). D1 Waves: T1 provisioned-secrets-and-credentials runs alone; T2 authenticated-network-data-stores and T3 least-privilege-images-and-ansible-posture run concurrently after T1. D2 File-level ownership inside overlapping spec globs (same wave T2||T3): T2 owns docker-compose.yml, the new local-dev compose env profile infrastructure/docker/local-dev.env, inventory/group_vars/all/{vars.yml,secrets.yml.example}, roles/redis, roles/postgres, roles/cu_service/templates, roles/common/tasks (platform CA trust), every ''docker compose config'' test consumer (tests/test_infrastructure_operational_contracts.py, services/shield/tests/test_cli.py compose test, tests/integration/brain/test_migration_image_contract.py) and docs/architecture/local-prod-parity.md. T3 owns services/*/Dockerfile, infrastructure/docker/** EXCEPT local-dev.env, ansible.cfg, inventory/hosts.yml + hosts.yml.example + inventory ignore rules, playbooks other than register_tenant.yml (explicit play-level become), roles/cu_service/tasks/tls.yml (per-host client cert source), infrastructure/ansible/README.md, and a NEW test module tests/test_deployment_least_privilege_contracts.py; T3 must not touch inventory/group_vars/** or docker-compose.yml. T1 (sequential, earlier) may edit README forge section, secrets.yml.example, tests/test_infrastructure_operational_contracts.py and infrastructure/ansible/tests/test_security_deployment.py. D3 Secrets: required secrets have no Jinja default; undefined vault vars fail rendering (Ansible undefined-var error, StrictUndefined in tests) plus explicit non-empty asserts. FORGE_SESSION_SECRET goes into forge.env (0600, service-owned) per AC I1 because Forge reads it via get_env only (services/forge/src/contextunity/forge/config.py load_config) - no service code change. D4 I6: register_tenant runs contextshield as the Shield service user (become_user contextunity) with SHIELD_MASTER_KEY supplied from the configured vaulted shield_master_key (the same value cu_service encrypts into the systemd credstore), asserted non-empty before invocation; no root shell sourcing .env, no new plaintext key file. D5 Redis: requirepass from vault_redis_password, TLS-only listener with operator-provided PKI, clients receive rediss:// URL with password as shared systemd credential redis_url (core SHARED_ENV_MAPPINGS REDIS_URL -> read_credential), plain redis.url removed from yml templates; platform CA installed in host trust store because core async discovery uses ssl.create_default_context(). D6 Postgres: listen_addresses = loopback + declared interface (never ''*''), remote pg_hba hostssl scram-sha-256 only, legacy ''host'' line removed, ssl on. D7 Compose: data-store ports (postgres/redis/temporal) publish on loopback only regardless of BIND_HOST; all secrets use required interpolation in shared compose; dev values live only in the explicit local-dev env profile; Redis auth always on. D8 Proof: offline only - Jinja StrictUndefined renders, YAML structural parsing, ''docker compose config'' (no daemon/containers), local-connection ansible-playbook with stub executables (existing harness), static Dockerfile parsing, git ls-files. No docker build, no remote ansible, no vault decrypt. D9 Deferred: Temporal TLS/auth (INV-INFRA-AUTHENTICATED-STORES Temporal clause) needs temporal-server with YAML config instead of start-dev - not in any AC; posted to deferred.'
    - 'Coordinator decision on review finding #30 item 7 (Temporal): P-302 acceptance criteria I1-I6 do not cover Temporal auth/TLS; the C3 hotfix already binds Temporal to temporal_bind_ip with no open ufw rule. Temporal mTLS/auth (temporal-server with YAML config) is out of scope for this run and is escalated to the operator as a follow-up milestone in the coordinator final report. The blueprint must not claim INV-INFRA-AUTHENTICATED-STORES closed for Temporal; any security-model.md registration must state the Temporal clause is pending (owner: follow-up deployment milestone). All other findings in #30 must be resolved in the blueprint (gitignore exception for local-dev.env in scope, owners for pytest-network.sh / cu-docker.sh / test overlays, hosts.yml test ownership, pulumi inventory generator in scope, per-task become, Redis server-auth TLS with tls-auth-clients no + password + SAN).'
    - 'P-302 blueprint rev2 (addresses review #30, coordinator #34; supersedes #25 where they conflict). R1 local-dev profile stays infrastructure/docker/local-dev.env; T2 admits a narrow ''!infrastructure/docker/local-dev.env'' negation in root .gitignore. R2 T2 owns EVERY compose consumer and test-lane credential: docker-compose.yml, local-dev.env, compose.isolated-live-postgres.yml, compose.worker-live-runtime.yml, compose.project-manifest.yml, pytest-network.sh, run-real-llm-auto-extract-evidence.sh, scripts/cu-docker.sh, scripts/test_gate_live.py, tests/test_test_gate.py, tests/test_infrastructure_operational_contracts.py, services/shield/tests/test_cli.py, tests/integration/brain/test_migration_image_contract.py. Test overlays use required interpolation (no isolated_test/contextunity_dev defaults); live test harnesses generate a per-run random credential or load the local-dev profile explicitly. T3''s infrastructure/docker ownership narrows to Dockerfile.pytest, shield/entrypoint.sh, build-pytest-image.sh, shield-cli.sh. R3 T3 owns infrastructure/ansible/tests/test_security_deployment.py hosts.yml readers (redis firewall tests) and switches them to hosts.yml.example in wave 2; T1 touches only the register_tenant test in that file earlier (sequential); T2 never edits that file. R4 infrastructure/pulumi/modules/inventory.py joins T3 (non-root ansible_user). R5 Per-task become: T1 (wave 1, alone) adds explicit task-level become (task or enclosing block) to every task in roles/*/tasks and playbooks; T3 removes global become from ansible.cfg and play-level become from site/deploy/status/set_root_password and its posture test asserts no play/config-level escalation and explicit task-level become everywhere; T2''s new tasks must declare become explicitly. R6 Redis: server-auth TLS only (tls-auth-clients no), requirepass password from vault_redis_password, plaintext port disabled, server certificate SAN must equal the host in redis_url (same inventory variable), deploy-time cert-SAN assert; no service code changes. R7 Temporal: per coordinator #34 out of scope; blueprint does not claim INV-INFRA-AUTHENTICATED-STORES closed for Temporal; any security-model registration marks the Temporal clause pending (owner: follow-up deployment milestone).'
    - 'P-302 blueprint rev3 (addresses Codex review #51; supersedes D4 of #25 and complements #36). Q1/I6 file seam: live code verified - load_shield_config maps SHIELD_MASTER_KEY through load_service_config -> read_credential(''shield_master_key''), which reads $CREDENTIALS_DIRECTORY/shield_master_key first (packages/core/src/contextunity/core/config/env.py). register_tenant.yml therefore runs contextshield in a transient systemd unit as the Shield service user (contextunity) with LoadCredentialEncrypted=shield_master_key from the SAME encrypted credstore file the Shield unit loads ({{ cu_credential_store_dir }}/shield_master_key, root-owned 0600, written by cu_service provision_credentials). The decrypted key exists only in the unit-private credentials directory; no plaintext key file, no SHIELD_MASTER_KEY env, no root shell sourcing .env. Fail closed: a pre-invocation task asserts the encrypted credential file exists as a regular root-owned file, else the play fails; systemd also refuses to start on a missing credential. Credstore path comes from roles/cu_service/defaults (single SSOT, loaded by the playbook); the transient-unit executable is a defaulted variable mirroring the existing cu_systemd_creds_executable pattern, so the offline harness substitutes a stub that asserts the unit user and credential binding and supplies a temp CREDENTIALS_DIRECTORY. No service code change. Q2: T3 owns NEW infrastructure/ansible/inventory/.gitignore (ignores hosts.yml, keeps hosts.yml.example tracked) proven with git check-ignore + git ls-files. The deploy.sh tests in tests/test_infrastructure_operational_contracts.py that implicitly need inventory/hosts.yml are made hermetic by T1 (wave 1, sole owner then): they run a temp copy of infrastructure/scripts/deploy.sh inside a temp tree whose ansible/inventory/hosts.yml fixture is derived from hosts.yml.example; no production deploy.sh change. T2/T3 do not edit those deploy tests.'
    - test
    - 'Coordinator decision (cross-run dependency from F-002, which lands AFTER P-302; ignore the previous stray ''test'' post): F-002 adds FORGE_HTTP_TLS_MODE (off|native|proxy|local-dev-plaintext; default off) plus FORGE_HTTP_TLS_CERT_FILE/FORGE_HTTP_TLS_KEY_FILE (PEM, required for native); Forge then fails closed on a non-loopback bind without TLS (see .worktrees/F-002 services/forge/src/contextunity/forge/config.py resolve_http_posture; read-only, never edit that worktree). P-302 makes deployments compatible (vars are inert until F-002 lands): (a) T2 authenticated-network-data-stores owns: roles/cu_service/templates/forge.env.j2 adds FORGE_HTTP_TLS_MODE=native, FORGE_HTTP_TLS_CERT_FILE={{ svc_install_dir }}/certs/forge.crt, FORGE_HTTP_TLS_KEY_FILE={{ svc_install_dir }}/certs/forge.key (existing per-service certs from cu_service/tasks/tls.yml; verify the key is readable by the service user), keeping T1''s FORGE_SESSION_SECRET line; docker-compose.yml forge service sets FORGE_HTTP_TLS_MODE: local-dev-plaintext (exact line F-002 uses, directly after FORGE_HTTP_HOST, to minimise rebase conflict); static test asserting both. (b) T3 least-privilege-images-and-ansible-posture owns: services/forge/Dockerfile must not default to plaintext (no local-dev-plaintext in the image; mode is the deployer''s choice, documented in a comment); infrastructure/scripts/start_contextunity_services.sh (extend-scope) start_forge sets FORGE_HTTP_TLS_MODE default local-dev-plaintext only for this local developer starter, or binds loopback by default - check its callers first; infrastructure/ansible/README.md Forge paragraph (~line 143) documents FORGE_SESSION_SECRET from vault and FORGE_HTTP_TLS_MODE=native with per-service certs. T1 does not take this on.'
    - 'Coordinator decision on blocker #71 (handlers missing become once play-level become is removed): option (b). T3 least-privilege-images-and-ansible-posture alone owns infrastructure/ansible/roles/redis/handlers/main.yml and infrastructure/ansible/roles/postgres/handlers/main.yml for the one-line ''become: true'' per handler (extend-scope with this decision as reason). T2 authenticated-network-data-stores must NOT edit those two handler files; any new handler T2 needs goes in a new file or is reported to the coordinator. Landing note: T3 untracks inventory/hosts.yml, so the coordinator backs up the primary checkout''s hosts.yml before fast-forwarding main and restores it afterwards.'
    deferred_findings:
    - 'Deferred (owner: P-30x deployment band follow-up milestone): Temporal server TLS + client auth. INV-INFRA-AUTHENTICATED-STORES names Temporal, but no P-302 AC covers it; roles/temporal still runs ''temporal server start-dev'' (in-memory, no TLS) bound to the internal interface and ufw-scoped after the C3 hotfix. Closing it requires replacing start-dev with temporal-server + persistent PostgreSQL YAML config and worker client mTLS - a new subsystem, not a P-302 task.'
  metrics_summary:
    decisions_count: 7
    deferred_findings_count: 1
    failed_traces: 7
    passed_traces: 27
    task_receipts_count: 3
    tasks_cancelled: 0
    tasks_completed: 3
    tasks_total: 3
    total_claims: 40
    total_review_cycles: 6
    total_traces: 47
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
[local/prod parity](../../../architecture/local-prod-parity.md),
[security model](../../../architecture/security-model.md).

---

## Tasks in this milestone

### task: provisioned-secrets-and-credentials

```yaml
task_ref: provisioned-secrets-and-credentials
target: Provision FORGE_SESSION_SECRET and every database/Temporal password from vaulted inventory variables, fail rendering when unset, and run tenant registration with the Shield master key under a non-root service user
scope:
- infrastructure/ansible/roles/cu_service/templates/
- infrastructure/ansible/roles/postgres/
- infrastructure/ansible/roles/temporal/
- infrastructure/ansible/playbooks/register_tenant.yml
- infrastructure/ansible/inventory/hosts.yml.example
extended_scope:
- path: infrastructure/ansible/inventory/group_vars/all/secrets.yml.example
  reason: Blueprint rev3 scope_extensions for provisioned-secrets-and-credentials (task-level become sweep, vault var declarations, hermetic deploy.sh tests, register_tenant harness)
- path: infrastructure/ansible/README.md
  reason: Blueprint rev3 scope_extensions for provisioned-secrets-and-credentials (task-level become sweep, vault var declarations, hermetic deploy.sh tests, register_tenant harness)
- path: tests/test_infrastructure_operational_contracts.py
  reason: Blueprint rev3 scope_extensions for provisioned-secrets-and-credentials (task-level become sweep, vault var declarations, hermetic deploy.sh tests, register_tenant harness)
- path: infrastructure/ansible/tests/test_security_deployment.py
  reason: Blueprint rev3 scope_extensions for provisioned-secrets-and-credentials (task-level become sweep, vault var declarations, hermetic deploy.sh tests, register_tenant harness)
- path: infrastructure/ansible/roles/*/tasks/**
  reason: Blueprint rev3 scope_extensions for provisioned-secrets-and-credentials (task-level become sweep, vault var declarations, hermetic deploy.sh tests, register_tenant harness)
- path: infrastructure/ansible/playbooks/**
  reason: Blueprint rev3 scope_extensions for provisioned-secrets-and-credentials (task-level become sweep, vault var declarations, hermetic deploy.sh tests, register_tenant harness)
- path: infrastructure/ansible/roles/cu_service/defaults/main.yml
  reason: 'Decision #54: transient-unit executable is a defaulted variable mirroring cu_systemd_creds_executable in the cu_service defaults SSOT that register_tenant.yml loads'
- path: infrastructure/ansible/tests/test_service_operational_contracts.py
  reason: Task-level become sweep makes cu_service role tasks escalate explicitly; the local-connection role harness must disable escalation via ansible_become (connection var) to stay hermetic
tags:
- default
invariants:
- INV-INFRA-NO-DEFAULT-SECRETS
acceptance_criteria:
- 'I1 (roles/cu_service/templates/forge.env.j2: no FORGE_SESSION_SECRET anywhere): GIVEN an Ansible Forge deployment WHEN rendered THEN forge.env carries FORGE_SESSION_SECRET from a vaulted variable, and rendering fails when the variable is unset.'
- 'I3 (ansible postgres/temporal default(''..._dev_password'')): GIVEN postgres and temporal roles WHEN the password variable is unset THEN the play fails instead of using a default password.'
- 'I6 (playbooks/register_tenant.yml runs contextshield as root without master key; PLAUSIBLE, re-verify): GIVEN tenant registration WHEN the playbook runs THEN contextshield executes as the Shield service user with the configured master key file, or the play fails.'
contract_revision: 1
status: completed
receipt:
  run_id: P-302-20261203093352-1929577-1
  node_cursor: root:provisioned-secrets-and-credentials.deliver
  gate_id: deliver
  worker_id: p302-codex-reviewer-t1-3
  claim_revision: 1
  contract_revision: 9
  candidate_tree: 4aaf5dea5be3b2e8e4aeeaa9eff30def871db6a9
  committed_oid: a6b53fb3e256621f218cdddaae9e4e0f4dc797a9
  accepted_at: 2026-12-03T16:13:01.497Z
  rollup:
    verified_invariants:
      applicable:
      - INV-INFRA-NO-DEFAULT-SECRETS
      verified: []
```

### task: authenticated-network-data-stores

```yaml
task_ref: authenticated-network-data-stores
target: Require Redis authentication and TLS, restrict PostgreSQL listen addresses with hostssl pg_hba rules, and apply the same posture to compose services that bind beyond loopback
scope:
- infrastructure/ansible/roles/redis/
- infrastructure/ansible/roles/postgres/
- infrastructure/ansible/roles/cu_service/templates/
- docker-compose.yml
extended_scope:
- path: infrastructure/ansible/inventory/group_vars/all/vars.yml
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/ansible/inventory/group_vars/all/secrets.yml.example
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/docker/local-dev.env
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: .gitignore
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/docker/compose.isolated-live-postgres.yml
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/docker/compose.worker-live-runtime.yml
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/docker/compose.project-manifest.yml
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/docker/pytest-network.sh
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/docker/run-real-llm-auto-extract-evidence.sh
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: scripts/cu-docker.sh
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: scripts/test_gate_live.py
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: tests/test_test_gate.py
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: tests/test_infrastructure_operational_contracts.py
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: services/shield/tests/test_cli.py
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: tests/integration/brain/test_migration_image_contract.py
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: infrastructure/ansible/roles/common/tasks/main.yml
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: docs/architecture/local-prod-parity.md
  reason: 'Blueprint rev2 decision #36 R1/R2 + pre_task_slice canonical_owners: T2 owns vars.yml/secrets.yml.example, local-dev.env profile, single .gitignore negation, every compose consumer and test-lane credential harness; #25 D2 assigns T2 roles/common/tasks platform CA trust and docs/architecture/local-prod-parity.md'
- path: scripts/test_gate.py
  reason: 'isolated_postgres wrapper carries the working default password ''isolated_test'' forwarded to test_gate_live.postgres_context; decision #36 R2 requires harnesses to generate a per-run credential, so the wrapper default must change with its delegate'
- path: packages/core/src/contextunity/core/config/factory.py
  reason: 'code.seam: production consumer of the rendered redis_url credential (read_credential/SHARED_ENV_MAPPINGS); seam target only, no edits'
- path: packages/core/src/contextunity/core/config/env.py
  reason: 'code.seam: production consumer of the rendered redis_url credential (read_credential/SHARED_ENV_MAPPINGS); seam target only, no edits'
- path: infrastructure/docker/local-dev-env.sh
  reason: 'Review #86: single shared harness loader for local-dev.env that enforces the URL-safe password alphabet before compose embeds passwords in redis:// and postgresql:// URLs (sourced by pytest-network.sh and cu-docker.sh, both T2-owned)'
depends_on:
- provisioned-secrets-and-credentials
tags:
- default
invariants:
- INV-INFRA-AUTHENTICATED-STORES
acceptance_criteria:
- 'I2 (Redis without password/TLS in compose and Ansible): GIVEN a deployed Redis WHEN a client connects without credentials or TLS from another host THEN the connection is refused; services connect with rediss:// and a password from inventory.'
- 'I3 (postgres listen ''*'', pg_hba without hostssl): GIVEN the postgres role WHEN rendered THEN listen_addresses names declared interfaces only and remote pg_hba entries are hostssl with scram-sha-256.'
contract_revision: 1
status: completed
receipt:
  run_id: P-302-20261203093352-1929577-1
  node_cursor: root:authenticated-network-data-stores.deliver
  gate_id: deliver
  worker_id: p302-codex-reviewer-t2-3
  claim_revision: 1
  contract_revision: 5
  candidate_tree: 209652480610a775b7794ba432595d85dcedff42
  committed_oid: 02d96fd8ae4c706f5720ee6e252ba8c9722777eb
  accepted_at: 2026-12-03T17:14:40.670Z
  rollup:
    verified_invariants:
      applicable:
      - INV-INFRA-AUTHENTICATED-STORES
      verified: []
```

### task: least-privilege-images-and-ansible-posture

```yaml
task_ref: least-privilege-images-and-ansible-posture
target: Run service images as a non-root user from pinned images, keep dev-only defaults out of shared compose profiles, and enable Ansible host-key checking with a non-root connection user and per-host client certificates
scope:
- services/brain/Dockerfile
- services/forge/Dockerfile
- services/router/Dockerfile
- services/shield/Dockerfile
- services/worker/Dockerfile
- infrastructure/docker/
- infrastructure/ansible/ansible.cfg
- infrastructure/ansible/inventory/
extended_scope:
- path: infrastructure/ansible/playbooks/site.yml
  reason: 'Blueprint #36 R5: T3 removes play-level become from site/deploy/status/set_root_password'
- path: infrastructure/ansible/playbooks/deploy.yml
  reason: 'Blueprint #36 R5: T3 removes play-level become from site/deploy/status/set_root_password'
- path: infrastructure/ansible/playbooks/status.yml
  reason: 'Blueprint #36 R5: T3 removes play-level become from site/deploy/status/set_root_password'
- path: infrastructure/ansible/playbooks/set_root_password.yml
  reason: 'Blueprint #36 R5: T3 removes play-level become from site/deploy/status/set_root_password'
- path: infrastructure/ansible/roles/cu_service/tasks/tls.yml
  reason: 'Blueprint #25 D2: per-host client cert in tls.yml; handlers need explicit become once play/config-level become is removed (blackboard blocker)'
- path: infrastructure/ansible/roles/cu_service/handlers/main.yml
  reason: 'Blueprint #25 D2: per-host client cert in tls.yml; handlers need explicit become once play/config-level become is removed (blackboard blocker)'
- path: infrastructure/ansible/roles/temporal/handlers/main.yml
  reason: 'Blueprint #25 D2: per-host client cert in tls.yml; handlers need explicit become once play/config-level become is removed (blackboard blocker)'
- path: infrastructure/pulumi/modules/inventory.py
  reason: 'Blueprint #36 R3/R4, #25 D2 README, #69 Forge posture (start_forge loopback, README Forge paragraph), new posture test module'
- path: infrastructure/ansible/README.md
  reason: 'Blueprint #36 R3/R4, #25 D2 README, #69 Forge posture (start_forge loopback, README Forge paragraph), new posture test module'
- path: infrastructure/ansible/tests/test_security_deployment.py
  reason: 'Blueprint #36 R3/R4, #25 D2 README, #69 Forge posture (start_forge loopback, README Forge paragraph), new posture test module'
- path: tests/test_deployment_least_privilege_contracts.py
  reason: 'Blueprint #36 R3/R4, #25 D2 README, #69 Forge posture (start_forge loopback, README Forge paragraph), new posture test module'
- path: infrastructure/scripts/start_contextunity_services.sh
  reason: 'Blueprint #36 R3/R4, #25 D2 README, #69 Forge posture (start_forge loopback, README Forge paragraph), new posture test module'
- path: infrastructure/ansible/roles/redis/handlers/main.yml
  reason: 'Coordinator decision on blocker #71 (option b): T3 solely owns the one-line become: true per handler in redis/postgres handlers'
- path: infrastructure/ansible/roles/postgres/handlers/main.yml
  reason: 'Coordinator decision on blocker #71 (option b): T3 solely owns the one-line become: true per handler in redis/postgres handlers'
depends_on:
- provisioned-secrets-and-credentials
tags:
- default
invariants:
- INV-INFRA-LEAST-PRIVILEGE
acceptance_criteria:
- 'I4 (Dockerfiles without USER, uv:latest, unpinned base; compose dev defaults incl. FORGE_SESSION_SECRET): GIVEN every service image WHEN built THEN it pins base and uv images by version or digest and runs as a non-root USER; dev-only default secrets live only in an explicit local dev compose profile.'
- 'I5 (ansible.cfg host_key_checking=False, ansible_user root, inventory in Git, single shared client cert): GIVEN the Ansible configuration WHEN a play connects THEN host keys are verified, the connection user is non-root with become per task, only hosts.yml.example is tracked, and each host receives its own client certificate.'
contract_revision: 1
status: completed
receipt:
  run_id: P-302-20261203093352-1929577-1
  node_cursor: root:least-privilege-images-and-ansible-posture.deliver
  gate_id: deliver
  worker_id: p302-codex-reviewer-t3-2
  claim_revision: 3
  contract_revision: 5
  candidate_tree: 8de5538c2f25e0691ba306f42d1c5d1893ec058a
  committed_oid: 72731fc3a493a988665f8c296cc73b3b600c89e5
  accepted_at: 2026-12-03T16:43:04.490Z
  rollup:
    verified_invariants:
      applicable:
      - INV-INFRA-LEAST-PRIVILEGE
      verified: []
```
