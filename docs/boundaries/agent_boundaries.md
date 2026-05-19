# Agent Boundaries

This document provides explicit tool, runtime, and environmental boundaries for agents operating in ContextUnity.

## 1. Tool Boundaries

### CLI and MCP Tools
* **Read Tools:** Bounded to the workspace and authorized paths. Out-of-bounds reads are strictly forbidden.
* **Write Tools:** Must only target the defined workspace. Creating files outside the project or in secure host directories is blocked.
* **Shell Commands:** Must be run with minimal privileges. `sudo`, `chmod`, and raw network-bind operations are forbidden without explicit approval.

### Code Execution
* All generated code must be executed within a disposable environment, sandbox, or strictly controlled local workspace.
* Agents cannot execute code that dials out to external unauthorized networks.

## 2. The Shield Gate

Before interacting with other ContextUnity services (e.g., ContextBrain or Worker), agents must authenticate via ContextShield.
* **Tokens:** The agent's `ContextToken` defines its permission boundary. If a token denies access to PII, the agent will receive masked data.
* **Rejection:** Agents must handle `PermissionDenied` and `Unauthenticated` gRPC errors gracefully, without attempting brute-force workarounds.

## 3. Integration with ContextForge Lab Mode
When operating via ContextForge Lab Mode, agents are subject to:
* Ephemeral filesystem overlays (changes do not persist to host until merged).
* Mocked database instances.
* Synthetic or anonymized data sets (no raw production ingestion).

## 4. Examples

### Allowed
* "Run `uv run pytest services/router/tests/unit` to verify the patch."
* "Create a new plan document in `planner/plans/active/` for a new feature."
* "Read `packages/core/protos/brain.proto` to understand the gRPC contract."

### Forbidden
* "Run `psql -h prod-db.contextunity.internal` to fetch user data."
* "Modify `~/.bashrc` or `~/.aws/credentials` to set up environment variables."
* "Deploy code by running `ansible-playbook -i production deploy.yml` without human gating."
