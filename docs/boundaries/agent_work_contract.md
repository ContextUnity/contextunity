---
title: "Agent Work Contract"
doc_type: contract
---

# Agent Work Contract

This document defines the overarching work contract and behavioral expectations for autonomous and semi-autonomous AI agents operating within the ContextUnity ecosystem.

> [!IMPORTANT]
> Invariant: An agent does not write production state or change production
> infrastructure without the applicable human authorization or verified CI
> gate.

## 1. Core Principles

- **No Autonomous Production Writes:** Agents must never write to production systems or execute production state changes without explicit human approval or fully verified and sandboxed CI gates.
- **Manifest-First:** Agents follow the typed project-manifest contract owned by `contextunity.core.manifest`. Generated code does not supersede that contract.
- **Token as Single Point of Truth (SPOT):** All agent actions, memory access, and tool usage are strictly bounded by `ContextToken` scope rules.
- **Traceability:** Every action an agent takes must be observable, deterministic, and traceable. 

## 2. Capabilities

### Allowed Actions
Agents **may**:
* Inspect documentation, codebase, and state through bounded read-only tools.
* Propose architectural plans, test structures, and code patches.
* Generate and validate code in isolated, disposable local environments (or sandboxed containers).
* Run approved CLI, MCP, and test commands in local development spaces.

### Forbidden Actions
Agents **may not**:
* Access production credentials, keys, or secrets directly.
* Write directly to production databases.
* Bypass `ContextToken` scopes, RBAC, or Shield security policies.
* Execute generated code on host machines without an isolated sandbox or disposable worktree.
* Modify production API paths or infrastructure boundaries autonomously before the required testability gates exist.
