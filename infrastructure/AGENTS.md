# Infrastructure — Agent Instructions

- Run Ansible commands through `infrastructure/scripts/deploy.sh` or from
  `infrastructure/ansible/` as the selected runbook specifies.
- Apply the Brain PostgreSQL schema as described in
  [deployment.md](deployment.md#brain-schema); do not run application code on
  `cu-data`. A normal deploy or restart never migrates data.
- Keep DSNs out of commands, logs, and documentation.
- The canonical document clean-start is a different one-shot procedure. It
  rejects legacy documentation Cells and source inventory before canonical
  schema initialization; it does not create, verify, retain, restore, or
  require a backup, and it never adopts, migrates, copies, or preserves legacy
  documentation data.

## Ansible playbook tests

These are **deploy-only**. They are not in root `testpaths`, pre-push, or
quality-gate. Do not run them during ordinary platform work.

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest infrastructure/ansible/tests -q --tb=line
```

Run this suite only when changing Ansible cutover, credentials, or retired
unit playbooks under `infrastructure/ansible/`.
