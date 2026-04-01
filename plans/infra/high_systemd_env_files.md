# Production Secret Deployment: Systemd Environment Files

> **Status**: PLANNED (Infrastructure Architecture)
> **Updated**: 2026-04-02
> **Scope**: Ansible Deployment, ContextUnity Services

---

## 1. The Problem with `.env` Files in Production

During local development, storing secrets in `projects/<name>/.env` or `services/<name>/.env` is a highly convenient standard. However, in production deployments on Linux (VPS/Server), keeping `.env` files physically alongside application source code introduces several critical vulnerabilities:
1. **Accidental Commits**: If a developer accesses the server and uses git, secrets might leak.
2. **Path Traversal / LFI**: If a web application (e.g., Django) has a Local File Inclusion vulnerability, attackers often try to read `../../.env`.
3. **Broad Read Permissions**: Application code directories often have relaxed read permissions (e.g., `0644`), meaning any non-root process/user on the container might be able to read the credentials.

## 2. The Native Linux Solution: Systemd Secrets

Instead of relying on application-level `.env` parsers, ContextUnity enforces a **Native Systemd Environment injection** model.

### 2.1 The Secure Storage Path
During deployment, the Ansible playbook creates a highly privileged, root-only directory:
`/etc/contextunity/services/`
The permissions on this directory are strictly `0700` (`chown root:root`). 
Inside, Ansible generates plain-text environment files for each service (e.g., `router.env`, `brain.env`).
These files have `0600` permissions (`chown root:root`). 

**Crucially, the application user (e.g., `www-data` or `contextunity`) CANNOT physically read these files.**

### 2.2 Systemd Injection
By leveraging systemd's natively supported `EnvironmentFile=` directive, we securely bridge the gap.
When systemd launches a service:
```ini
[Unit]
Description=ContextRouter Service

[Service]
User=contextunity
Group=contextunity
WorkingDirectory=/opt/contextunity/services/contextrouter
# Systemd reads this file as ROOT before dropping privileges!
EnvironmentFile=/etc/contextunity/services/router.env
ExecStart=/opt/contextunity/.venv/bin/python -m contextrouter.serve
```
1. systemd is a root process. It reads `/etc/contextunity/services/router.env`.
2. It parses the environmental variables into memory.
3. It spawns the Python process and drops privileges to the `contextunity` user.
4. The Python process inherits the environment variables securely in RAM (via `os.environ`), but it **physically lacks the filesystem permissions to read the source `.env` file**.

## 3. Alternative to mTLS
In highly segmented LXC/VPS environments where this pristine root-only security model is applied and physical network isolation (VPC) is guaranteed, operators may optionally omit heavy internal `grpc.secure_channel` mTLS encryption, mitigating performance overhead while maintaining strict credential hygiene.

## 4. Implementation Steps
- [ ] Refactor the Ansible `cu_service` role. Remove the task that templates `.env` into the `/opt/contextunity/services/` path.
- [ ] Create a specific Ansible task block to generate `/etc/contextunity/services/*.env` as strictly `root:root` `0600`.
- [ ] Update all `*.service.j2` templates to point `EnvironmentFile` to the new `/etc/contextunity/...` path.
