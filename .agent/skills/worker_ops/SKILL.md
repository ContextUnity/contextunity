---
name: Worker Operations
description: Manage ContextWorker schedules and jobs.
---

# Worker Operations Skill

Use this skill to manage background jobs and orchestration.

## Common Tasks

### 1. List Active Schedules
Check `contextworker/scheduler.py` for registered cron jobs.

### 2. Run Gardener Daemon
```bash
python -m contextworker --agent gardener
```

### 3. Check Logs
Tail logs at `/var/log/contextworker/` (if configured) or stdout.
