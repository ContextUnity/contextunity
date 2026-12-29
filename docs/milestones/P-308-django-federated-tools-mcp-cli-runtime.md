---
id: P-308
title: "Unified Django Federated Tools MCP and CLI Runtime"
spec: milestones
doc_type: contract
status: planned
services:
  - django
release: "0.14"
owners:
  - packages/django/src/contextunity/django/tools/
  - packages/django/src/contextunity/django/management/
  - packages/django/src/contextunity/django/__init__.py
  - packages/django/tests/
  - packages/django/README.md
invariants:
  - "INV-SINGLE-OWNER"
acceptance_criteria:
  - "GIVEN any sequence of FederatedToolkit subclasses (or Django settings CONTEXTUNITY_TOOLKITS / CONTEXTUNITY_EXCLUDED_TOOLKITS) WHEN ToolRegistry discovers tools THEN every tool has a unique name, deterministic ToolSpec, and valid JSON Schema derived from either an attached Pydantic input model or typed Python parameters, while duplicate tool names fail closed with ValueError."
  - "GIVEN a registered sync or async FederatedToolkit tool WHEN ToolDispatcher invokes it with FederatedToolCallContext THEN the tool receives ctx and validated arguments and returns a typed JSON dict envelope without requiring FastMCP or any third-party MCP SDK."
  - "GIVEN a JSON-RPC 2.0 MCP client over stdio or Streamable HTTP WHEN it calls initialize, ping, tools/list, tools/call (or optional resources/prompts hooks) THEN McpJsonRpcServer responds with MCP 2025-03-26 compliant payloads including structuredContent and isError."
  - "GIVEN an HTTP/ASGI MCP endpoint protected by auth WHEN a request supplies neither a valid CU_PROJECT_SECRET Bearer/Token nor an active Django staff session (including when SECRET_KEY is supplied) THEN the request is rejected with HTTP 401."
  - "GIVEN manage.py cu_tools or a thin host wrapper built on run_django_tools_cli WHEN operators run list, schema, call (--json/--file, --format json|table), or mcp THEN it executes the exact same ToolRegistry and ToolDispatcher as the MCP server."
---

# P-308: Unified Django Federated Tools MCP and CLI Runtime

## Outcome and Purpose

Extract a single, zero-extra-dependency MCP + CLI runtime for `FederatedToolkit` into `contextunity-django` (`contextunity.django.tools`) based on the battle-tested JSON-RPC 2.0 pattern from `contextunity-ext-erp` and the Django auth boundary from `contextunity-ext-commerce`.

Once landed, `contextunity-ext-erp`, `contextunity-ext-commerce`, and host projects (`traverse-pim`, `pegasus`) will share one canonical runtime for `list`, `schema`, `call`, `stdio` MCP, and authenticated Streamable HTTP / ASGI MCP without duplicating servers or depending on FastMCP.

### Non-Goals

- Migrating `contextunity-ext-erp`, `contextunity-ext-commerce`, or `traverse-pim` repositories inside this milestone (tracked in follow-up adoption milestones once `P-308` lands).
- Adding external MCP framework dependencies (`fastmcp`, `mcp`, `starlette`, `uvicorn`) to `packages/django/pyproject.toml`.

---

## Tasks in this milestone

### task: tool-registry-and-dispatcher

```yaml
task_ref: tool-registry-and-dispatcher
target: "Implement ToolRegistry, ToolSpec, JSON Schema derivation (Pydantic input model + typed Python signatures), and sync/async ToolDispatcher over FederatedToolkit and FederatedToolCallContext in contextunity.django.tools"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - packages/django/src/contextunity/django/tools/__init__.py
  - packages/django/src/contextunity/django/tools/registry.py
  - packages/django/src/contextunity/django/tools/dispatcher.py
  - packages/django/tests/test_tools_registry_dispatcher.py
status: planned
invariants:
  - "INV-SINGLE-OWNER"
acceptance_criteria:
  - "GIVEN FederatedToolkit classes with both Pydantic-bound tools and plain typed Python tools WHEN ToolRegistry.list_specs() runs THEN each ToolSpec carries name, toolkit, summary, description, parameters, and a valid JSON Schema object."
  - "GIVEN two toolkits exporting the same tool name WHEN ToolRegistry initializes THEN it raises ValueError fail-closed."
  - "GIVEN CONTEXTUNITY_TOOLKITS and CONTEXTUNITY_EXCLUDED_TOOLKITS in Django settings WHEN ToolRegistry.from_django_settings() runs THEN excluded toolkits are skipped and invalid dotted paths fail closed."
  - "GIVEN sync and async @tool handlers WHEN ToolDispatcher.invoke_sync() or invoke_async() runs with FederatedToolCallContext THEN both execute cleanly and return dict[str, object] envelopes."
```

### task: jsonrpc-mcp-server-and-auth

```yaml
task_ref: jsonrpc-mcp-server-and-auth
target: "Implement zero-dependency MCP JSON-RPC 2.0 (2025-03-26) server (stdio + Streamable HTTP, optional resources/prompts hooks) and Django auth verifier (CU_PROJECT_SECRET bearer token + active staff session, rejecting SECRET_KEY)"
contract_revision: 1
depends_on:
  - tool-registry-and-dispatcher
tags: [default]
scope:
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - packages/django/src/contextunity/django/tools/auth.py
  - packages/django/tests/test_tools_mcp_server.py
status: planned
invariants:
  - "INV-SINGLE-OWNER"
acceptance_criteria:
  - "GIVEN McpJsonRpcServer over a ToolRegistry WHEN initialize, ping, tools/list, and tools/call are handled over stdio or HTTP POST /mcp THEN responses conform to JSON-RPC 2.0 and MCP 2025-03-26 with structuredContent and isError."
  - "GIVEN malformed JSON, unknown method, or unknown tool name WHEN McpJsonRpcServer handles the request THEN it returns the corresponding JSON-RPC error code (-32700, -32601, -32602) without crashing."
  - "GIVEN HTTP auth enabled on Streamable HTTP WHEN requests present missing credentials, invalid tokens, inactive staff sessions, or Django SECRET_KEY THEN the server returns HTTP 401; valid CU_PROJECT_SECRET Bearer/Token or active staff session returns HTTP 200."
```

### task: django-cli-and-management-command

```yaml
task_ref: django-cli-and-management-command
target: "Implement universal Django management command (cu_tools: list, schema, call, mcp) with json/table formatting and reusable standalone CLI wrapper factory (run_django_tools_cli)"
contract_revision: 1
depends_on:
  - tool-registry-and-dispatcher
  - jsonrpc-mcp-server-and-auth
tags: [default]
scope:
  - packages/django/src/contextunity/django/tools/cli.py
  - packages/django/src/contextunity/django/management/__init__.py
  - packages/django/src/contextunity/django/management/commands/__init__.py
  - packages/django/src/contextunity/django/management/commands/cu_tools.py
  - packages/django/tests/test_tools_cli.py
status: planned
invariants:
  - "INV-SINGLE-OWNER"
acceptance_criteria:
  - "GIVEN manage.py cu_tools list|schema|call|mcp WHEN invoked with --json, --file, --format json|table, --tenant, and --user THEN it discovers and invokes tools via ToolRegistry/ToolDispatcher with deterministic exit codes (0 on ok, non-zero on error)."
  - "GIVEN a host CLI built with run_django_tools_cli(prog='erp-cli', extra_subcommands=...) WHEN invoked with standard tool subcommands or host-specific subcommands THEN it bootstraps Django fail-closed (requiring DJANGO_SETTINGS_MODULE) and dispatches cleanly."
```

### task: exports-and-docs

```yaml
task_ref: exports-and-docs
target: "Export public contextunity.django.tools API from contextunity.django and document host/extension integration patterns in packages/django/README.md"
contract_revision: 1
depends_on:
  - django-cli-and-management-command
tags: [default, docs]
scope:
  - packages/django/src/contextunity/django/__init__.py
  - packages/django/README.md
status: planned
invariants:
  - "INV-SINGLE-OWNER"
acceptance_criteria:
  - "GIVEN packages/django WHEN ruff check, basedpyright --warnings, and pytest run THEN all checks pass with zero warnings and README.md documents settings, MCP stdio/HTTP auth, and CLI wrapper wiring for ERP, Commerce, and host projects."
```
