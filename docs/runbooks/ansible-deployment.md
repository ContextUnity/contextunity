# Ansible deployment runbook

The current automation is under `infrastructure/ansible/`. Inventory hostnames,
addresses, vault values, and environment-specific topology are intentionally
not documented here; inspect the operator-owned inventory.

## Deployed services

The generic `cu_service` role deploys Brain, Router, Worker, Shield, Forge HTTP,
and the Forge durable jobs worker. Forge MCP is local development tooling and
is not an Ansible-managed service. View and Workshop are retired and are not
systemd services.

| Service | Default port | Entrypoint |
|---|---:|---|
| Router | 50050 | `contextrouter serve` |
| Brain | 50051 | `contextbrain serve` |
| Worker | 50052 | `contextworker serve` |
| Shield | 50054 | `contextshield serve --port 50054` |
| Forge | 8300 | `contextunity-forge` |
| Forge jobs | — | `contextunity-forge jobs worker` |

Port `8301`, `contextunity-forge-mcp.service`, local checkout mounts, and Forge
Code Map caches are deliberately absent from production deployment. See
[Forge MCP: local runtime and operation](forge-provisioning.md).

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

## Post-deploy checks

Run `./deploy.sh status`, inspect journal logs, and verify authenticated gRPC or
HTTP health through the real client boundary. A listening port alone does not
prove auth, tenant policy, migrations, or downstream connectivity.

The file `infrastructure/ansible/README.md` may contain historical topology
examples; role defaults, templates, playbooks, and current inventory are the
deployment authority.
