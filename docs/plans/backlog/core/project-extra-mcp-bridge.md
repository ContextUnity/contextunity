---
id: BKL-CORE-004
title: "Project-local external MCP bridge (extra.mcp -> federated:* tools)"
doc_type: backlog
status: planned
services:
  - core
  - router
kind: idea
priority: medium
problem: "Host projects need a safe, manifest-first way to attach external MCP servers and expose an explicitly allowlisted subset of their tools to Router graphs without Router connecting directly to arbitrary external MCP endpoints."
trigger: "Promote when a host project or extension needs to expose external MCP server tools inside ContextRouter graphs."
depends_on:
  - P-101
owners:
  - packages/core/src/contextunity/core/manifest/
  - packages/core/src/contextunity/core/sdk/
---

# Project-local external MCP bridge (`extra.mcp` -> `federated:*` tools)

## Distilled idea

- Add a closed, strictly typed `extra.mcp` section in `contextunity.project.yaml` (`extra="forbid"`, discriminated union; never an open plugin dictionary).
- Run a project-local Core/SDK MCP client bridge inside the project perimeter that connects outward to declared external MCP servers and exports ONLY an explicitly allowlisted subset of tools as `federated:*` over the existing BiDi executor stream.
- Router never connects directly to arbitrary external MCP servers; project identity, tenant scope, schemas, and secrets remain fail-closed at the project boundary.
