---
title: "Agent Boundaries"
doc_type: contract
---

# Agent Boundaries

This document provides explicit tool, runtime, and environmental boundaries for agents operating in ContextUnity.

> [!IMPORTANT]
> Invariant: Agent writes and command execution stay within the authorized
> workspace boundary; production state changes require the approved human or
> CI gate.

## 1. Tool Boundaries

### CLI and MCP Tools
* **Read Tools:** Bounded to the workspace and authorized paths. Out-of-bounds reads are strictly forbidden.
* **Write Tools:** Must only target the defined workspace. Creating files outside the project or in secure host directories is blocked.
* **Shell Commands:** Must be run with minimal privileges. `sudo`, `chmod`, and raw network-bind operations are forbidden without explicit approval.

### Code Execution
* All generated code must be executed within a disposable environment, sandbox, or strictly controlled local workspace.
* Agents cannot execute code that dials out to external unauthorized networks.

## 2. The Shield Gate

Before an agent calls a service, it must present a valid token; the receiving
service verifies the token and enforces its required permission and tenant
scope. Shield issues and governs supported credentials; each service owns its
request-time authorization check.
* **Tokens:** The verified token defines the caller's permission boundary. Services apply their documented data-protection behavior when access is denied.
* **Rejection:** Agents must handle `PermissionDenied` and `Unauthenticated` gRPC errors gracefully, without attempting brute-force workarounds.

## 3. Examples

### Allowed
* "Run `uv run pytest services/router/tests/unit` to verify the patch."
* "Record the task outcome and blockers in the current work record."
* "Read `packages/core/protos/brain.proto` to understand the gRPC contract."

### Forbidden
* "Run `psql -h prod-db.contextunity.internal` to fetch user data."
* "Modify `~/.bashrc` or `~/.aws/credentials` to set up environment variables."
* "Deploy code by running `ansible-playbook -i production deploy.yml` without human gating."
