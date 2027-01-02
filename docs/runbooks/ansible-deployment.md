---
title: "Ansible deployment runbook"
doc_type: guide
---

# Ansible deployment runbook

The current automation is under `infrastructure/ansible/`. Inventory hostnames,
addresses, vault values, and environment-specific topology are intentionally
not documented here; inspect the operator-owned inventory.

## Deployed services

The generic `cu_service` role deploys Brain, Router, Worker, Shield, and Forge
HTTP. View and Workshop are retired and are not systemd services.

| Service | Default port | Entrypoint |
|---|---:|---|
| Router | 50050 | `contextrouter serve` |
| Brain | 50051 | `contextbrain serve` |
| Worker | 50052 | `contextworker serve` |
| Shield | 50054 | `contextshield serve --port 50054` |
| Forge | 8300 | `contextunity-forge` |

Each application host receives an isolated tree below
`/opt/contextunity/<service>`, its virtual environment, configuration, and
systemd units. Secrets are loaded through Ansible Vault and encrypted systemd
credentials; do not put secret values in inventory vars committed to Git.

## Commands

From `infrastructure/ansible/`:

```bash
./deploy.sh site [hosts]
./deploy.sh deploy [hosts]
./deploy.sh sync [hosts]
./deploy.sh restart [hosts]
./deploy.sh status [hosts]
./deploy.sh logs <host> [service]
```

The helper passes `--ask-vault-pass`. Host arguments are inventory names or a
comma-separated subset. `site` provisions the full role set; `deploy` syncs and
restarts; `sync` does not restart.

Direct playbook equivalents are in `playbooks/site.yml`, `deploy.yml`, and
`status.yml`. Tenant registration and root-password operations have dedicated
playbooks; review their variables and use `--check` where supported before
production changes.

## Pre-deploy checks

- inventory and group variables target the intended environment;
- Vault decrypts and required credential variables are present;
- service ports/firewall and TLS settings match inventory;
- `POSTGRES_DSN`, Redis, Temporal, and inter-service endpoints are reachable
  from the relevant hosts;
- generated systemd environment contains no plaintext secret copied into logs;
- code/tests/migrations for the deployed revision are green.

## Shield key migration

Before you start a Shield version with purpose keys on a database that is
encrypted directly with `SHIELD_MASTER_KEY`, migrate the database once. A plain
`deploy` or `site` starts Shield before the migration. Read
[the effect on trace artifacts](../architecture/shield-service.md#migrate-a-database-encrypted-with-the-master-key)
before you begin.

1. If you changed `roles/cu_service/templates/shield.yml.j2`, remove the settings
   `shield_encryption_backend`, `shield_encryption_key`, `shield_secret_acl_path`,
   and `shield_audit_log_path` from it. The new version does not load a file that
   has an unknown setting. The deploy in step 4 replaces the rendered
   `shield.yml` on the host.
2. On the Shield host, stop the service: `systemctl stop contextunity-shield`.
3. Back up `/opt/contextunity/shield/data/shield.db`.
4. From `infrastructure/ansible/`, deploy the new version without starting it:

   ```bash
   ./deploy.sh deploy cu-shield -e cu_service_start_enabled=false \
     -e cu_service_restart_enabled=false -e cu_service_verify_enabled=false
   ```

5. On the Shield host, run the migration as the service user with the service
   credential:

   ```bash
   systemd-run --wait --pipe --collect --uid=contextunity --gid=contextunity \
     --working-directory=/opt/contextunity/shield \
     --property=LoadCredentialEncrypted=shield_master_key:/etc/credstore.encrypted/shield_master_key \
     -- /opt/contextunity/shield/.venv/bin/contextshield migrate-legacy-keys
   ```

6. Load the new unit file and start the service. Step 4 does not reload systemd:

   ```bash
   systemctl daemon-reload
   systemctl start contextunity-shield
   ```

## Shield key rotation

Rotate on the host first, while it still has the old configuration. Deploy the
new value afterwards. The rotation commands read the old value from the deployed
configuration, and a deploy with the new value starts Shield on data that it
cannot read.

To rotate one purpose key:

1. On the Shield host, stop the service and back up the database, as in steps 2
   and 3 of the [migration](#shield-key-migration).
2. Run the `systemd-run` command of migration step 5 with
   `rotate-purpose-key secret-store --to-version 2` in place of
   `migrate-legacy-keys`.
3. In `infrastructure/ansible/roles/cu_service/templates/shield.yml.j2`, add the
   new version as `shield_secret_store_key_version: 2` (for `session-material`,
   `shield_session_material_key_version`). Keep the line: the template has no key
   version by default, and each deploy replaces `shield.yml` on the host.
4. Deploy and start Shield: `./deploy.sh deploy cu-shield`.

To rotate the master key:

1. Stop the service and back up the database in the same way.
2. Run the same `systemd-run` command with `--pty` in place of `--pipe` and
   `rotate-master-key` in place of `migrate-legacy-keys`. Press Enter at the first
   prompt to use the deployed credential, and enter the new key at the second.
3. Set `shield_master_key` in the vaulted inventory secrets to the new key.
4. Deploy and start Shield: `./deploy.sh deploy cu-shield`.

Do not set `cu_rotate_shield_key`. Its task runs after the deploy has replaced the
credential, so the old key is not available and the rotation fails.

## Post-deploy checks

Run `./deploy.sh status`, inspect journal logs, and verify authenticated gRPC or
HTTP health through the real client boundary. A listening port alone does not
prove auth, tenant policy, migrations, or downstream connectivity.

The file `infrastructure/ansible/README.md` may contain historical topology
examples; role defaults, templates, playbooks, and current inventory are the
deployment authority.
