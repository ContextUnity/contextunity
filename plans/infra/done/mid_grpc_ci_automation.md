# gRPC Stubs CI Automation

> **Status**: PLANNED (Extracted from Core Backlog)
> **Updated**: 2026-04-02
> **Scope**: Infrastructure, Core

---

## 1. The Problem: "Forgotten Generated Code"

All `.proto` schema definitions live in `services/contextcore/protos/`. When a developer changes these schemas (for example, adding a new field to `BrainService`), they must run the `build_protos.py` script. This script converts the `.proto` files into Python code (`_pb2.py` and `_pb2_grpc.py`).

**The issue:** Standard human error. A developer changes a `.proto` file, commits the change, but *forgets* to run the build script. This creates a situation where the GitHub repository contains the new `.proto` file, but the old, outdated `_pb2.py` Python files. When deployed, the system crashes because the Python code doesn't match the new schema.

## 2. Infrastructure Automation (The "Diff Validator")

Instead of relying on a third-party cloud CI (like GitHub Actions), we enforce this validation directly in our native infrastructure: **Ansible** and **Git pre-commit hooks**.

### 2.1 Git Pre-Commit Hook (Local Defense)
Developers will have a `pre-commit` hook (or `mise` task) configured. 
Before any `git commit` is allowed, the hook automatically runs `uv run scripts/build_protos.py`. If this modifies any files, the commit is blocked, forcing the developer to include the freshly generated Python code in their commit.

### 2.2 Ansible Pre-Flight Check (Server Defense)
As a final fail-safe during deployment, the Ansible deployment playbook (`deploy.yml`) will execute a pre-flight task:
1. Ansible checks out the code on the server.
2. Ansible runs `uv run scripts/build_protos.py`.
3. Ansible checks `git status --porcelain`.
4. **The Verdict**: If the git status says "files have changed", it means uncompiled `.proto` code slipped through.
5. The Ansible playbook **fails immediately** (Status 1), completely blocking the deployment.

### 2.2 Benefits
- Guarantees 100% synchronization between `.proto` blueprints and Python SDK files.
- Prevents dirty CI commits.
- Enforces developer discipline natively.

## 3. Implementation Steps

- [ ] Write a `.pre-commit-config.yaml` block (or `mise` task) that runs `build_protos.py`.
- [ ] Inject the `git diff` fail-safe directly into the `deploy.yml` Ansible playbook as a pre-flight validation task.
- [ ] Update `AGENTS.md` so that AI agents know they cannot bypass this mechanism.
