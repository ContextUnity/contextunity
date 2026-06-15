# Ansible Deployment Runbook

This document describes the structure and standards for creating and modifying Ansible deployment scripts for any ContextUnity project (CONTEXTMED, future projects on `cu-projects`, or main CU services).

## Architecture — cu-projects Host

The `cu-projects` VM (192.168.77.130) hosts **multiple projects**. Each project gets:
- Its own system user, app directory (`/opt/<name>`), venv, and systemd service
- Its own Nginx site config (`sites-available/<name>.conf`)
- Its own database on an **external** PostgreSQL host (NOT local)

Shared infrastructure (Nginx, UFW, fail2ban, SSH hardening) is configured **once** per host.

```
cu-projects (192.168.77.130)
├── /opt/contextmed/       ← CONTEXTMED project
├── /opt/<next-project>/   ← future projects
├── Nginx (shared)
├── UFW (shared)
└── fail2ban (shared)

External services:
  → PostgreSQL on 192.168.77.161
  → ContextRouter on 192.168.77.124:50050
  → ContextBrain on 192.168.77.123:50051
  → ContextShield on 192.168.77.122:50054
```

## Reference Implementation

The CONTEXTMED deployment lives at `cu-projects/contextmed/ansible/`. Use it as a template.

## Deployment Rules

### 1. secrets.yml MUST be loaded via vars_files
Ansible does NOT auto-load extra YAML files from the inventory directory.
`ansible.cfg` points to `inventory/hosts.yml` — only that file is loaded as inventory.

```yaml
# ✅ CORRECT — in EVERY playbook that uses secrets
- name: My Playbook
  hosts: all
  become: true
  vars_files:
    - ../inventory/secrets.yml    # relative to playbook location

# ❌ WRONG — secrets.yml is never loaded, all vars are undefined
- name: My Playbook
  hosts: all
  become: true
  tasks: ...
```

### 2. PostgreSQL is NEVER local on cu-projects
Projects use external PG. Do NOT add a postgres role to the playbook.
- No `postgresql.service` dependency in systemd units
- DATABASE_URL points to `{{ postgres_host }}:{{ postgres_port }}`
- PG host/port defined in `hosts.yml`, password in `secrets.yml`

### 3. Nginx config is split into shared + per-project
Because the host runs multiple projects:
- `conf.d/security.conf` — rate-limit zones, server_tokens off (shared, once)
- `sites-available/00-default.conf` — default_server, reject unknown hosts (shared)
- `sites-available/<app_name>.conf` — per-project site config

Do NOT put `limit_req_zone` or `default_server` inside per-project configs.

### 4. contextcore must be synced separately
Projects depend on contextcore. The `install.yml` task must:
1. rsync contextcore to `/opt/cu/core/`
2. Patch `pyproject.toml` to replace workspace path with `/opt/contextcore`
3. Remove `[tool.uv.sources]` section
4. Install both contextcore and the project

### 5. .env file security
- Template mode MUST be `0600` (owner-only read)
- AUTH_MODE default MUST be `google`, never `none`
- DEBUG MUST be `False` in the template

### 6. 3-Tier Configuration Architecture
ContextUnity core services and projects enforce a strict 3-tier configuration hierarchy:
1. **Tier 1 (systemd-creds)**: Absolute secrets (e.g., `SHIELD_MASTER_KEY`, `CU_PROJECT_SECRET`). Deployed as encrypted credentials via `LoadCredentialEncrypted=` in systemd units. Never put these in `.env` in production.
2. **Tier 2 (YAML/TOML Config)**: Non-secret configurations (gRPC ports, hostnames, log levels). Deployed to the service working directory (`/opt/contextunity/<service>/<service>.yml`) or `/opt/<project>/config.yml`.
3. **Tier 3 (.env)**: Strictly a fallback for local development. Production deployments must NOT rely on `.env` files for non-secret configuration.

`grpc_tls_enabled` goes in `hosts.yml` (config, not secret), and controls:
- Whether TLS cert files are deployed
- Whether TLS env vars appear in `.env`
- mTLS requires CA, server cert/key, and client cert/key paths when
  `GRPC_TLS_REQUIRE_CLIENT_AUTH=true` (the ContextUnity default)

## Ansible File Layout

```
ansible/
├── ansible.cfg                     # inventory = inventory/hosts.yml
├── deploy.sh                       # CLI helper script
├── inventory/
│   ├── hosts.yml                   # Non-secret config (IPs, ports, names)
│   └── secrets.yml                 # Vault-encrypted secrets
│   └── secrets.yml.example         # Template for secrets
├── playbooks/
│   ├── site.yml                    # Full stack (base + uv + app + nginx)
│   └── deploy.yml                  # Fast deploy (sync + install + django + restart)
└── roles/
    ├── base/                       # OS packages, user, UFW, fail2ban, SSH hardening
    │   ├── tasks/main.yml
    │   └── handlers/main.yml       # restart fail2ban, restart sshd
    ├── uv/                         # uv package manager install
    │   └── tasks/main.yml
    ├── app/                        # Application deploy
    │   ├── tasks/
    │   │   ├── main.yml            # orchestrator
    │   │   ├── sync.yml            # rsync code
    │   │   ├── install.yml         # contextcore + venv + pip install
    │   │   ├── django.yml          # migrate + collectstatic
    │   │   └── tls.yml             # gRPC mTLS certificates
    │   ├── templates/
    │   │   ├── env.j2              # .env file
    │   │   └── <name>.service.j2   # systemd unit
    │   ├── handlers/main.yml       # restart <service>
    │   └── files/certs/            # TLS certificate files
    └── nginx/
        ├── tasks/main.yml
        ├── handlers/main.yml       # reload nginx
        └── templates/
            ├── shared_security.conf.j2   # rate limits (shared)
            ├── default_server.conf.j2    # catch-all (shared)
            └── <name>.conf.j2            # per-project site
```

## Variable Split: hosts.yml vs secrets.yml

### hosts.yml (non-secret, committed to git)
```yaml
app_name, app_user, app_dir, app_domain
postgres_host, postgres_port, postgres_db, postgres_user
contextrouter_host/port, contextbrain_host/port, contextshield_host/port
grpc_tls_enabled
auth_mode
gunicorn_workers, gunicorn_port, gunicorn_timeout
```

### secrets.yml (encrypted, NOT in git)
```yaml
postgres_password
django_secret_key
openai_api_key
admin_emails
allowed_login_emails
google_client_id
google_client_secret
```

## Nginx Hardening Checklist

- [ ] `server_tokens off` (in shared conf)
- [ ] `default_server` returns 444 for unknown hosts
- [ ] Rate limiting: login (5r/s), chat/AI (2r/s), general (30r/s)
- [ ] Security headers: CSP, HSTS, X-Content-Type-Options, Permissions-Policy
- [ ] Block `.git`, `.env`, `.php`, `wp-admin` paths
- [ ] Block dangerous file types in `/media/` (`.py`, `.sh`, `.sql`, `.env`)
- [ ] Block dotfiles in `/static/`
- [ ] `client_max_body_size` set appropriately
- [ ] Long timeouts only on AI/chat endpoints, not globally

## Base Role Hardening Checklist

- [ ] UFW: allow SSH (22), HTTP (80), HTTPS (443), deny all rest
- [ ] fail2ban: nginx-http-auth + nginx-limit-req jails
- [ ] SSH: `PasswordAuthentication no`, `PermitRootLogin prohibit-password`

## Adding a New Project to cu-projects

1. Copy `contextmed/ansible/` structure as a template
2. Update `hosts.yml`: new `app_name`, `app_user`, `app_dir`, `app_domain`
3. Create new `secrets.yml` with project-specific secrets
4. Create new systemd service template (`<name>.service.j2`)
5. Create new Nginx site template (`<name>.conf.j2`)
6. DO NOT create new `shared_security.conf.j2` or `default_server.conf.j2`
7. Ensure the new project DB exists on the external PG host (192.168.77.161)
8. Run `site.yml` for full setup, then `deploy.yml` for updates

## Common Pitfalls Log

| Mistake | Impact | Fix |
|---------|--------|-----|
| `vars_files` not added to playbook | All secrets undefined, deploy fails or generates empty .env | Always add `vars_files: ../inventory/secrets.yml` |
| PostgreSQL role on cu-projects | Installs local PG, wastes resources, wrong DB URL | PG is external on 161, no postgres role |
| `default_server` in per-project nginx | Second project overwrites it, conflicts | Separate `00-default.conf` file |
| `limit_req_zone` in per-project nginx | Duplicate zone error when second project added | Shared `conf.d/security.conf` |
| `AUTH_MODE` defaults to `none` | Stage open without authentication | Default to `google` |
| contextcore path wrong in rsync | Deploy fails, deps can't install | Verify path from `role_path` to contextunity monorepo |
| `.env` file mode 0644 | Other users can read secrets | Mode must be `0600` |
