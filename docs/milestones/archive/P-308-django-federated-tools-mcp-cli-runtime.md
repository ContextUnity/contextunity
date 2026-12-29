---
id: P-308
title: Unified Django Federated Tools MCP and CLI Runtime
spec: milestones
doc_type: contract
status: completed
services:
- django
release: '0.14'
owners:
- packages/django/src/contextunity/django/tools/
- packages/django/src/contextunity/django/management/
- packages/django/src/contextunity/django/__init__.py
- packages/django/tests/
- packages/django/README.md
invariants:
- INV-SINGLE-OWNER
acceptance_criteria:
- GIVEN any sequence of FederatedToolkit subclasses (or Django settings CONTEXTUNITY_TOOLKITS / CONTEXTUNITY_EXCLUDED_TOOLKITS) WHEN ToolRegistry discovers tools THEN every tool has a unique name, deterministic ToolSpec, and valid JSON Schema derived from either an attached Pydantic input model or typed Python parameters, while duplicate tool names fail closed with ValueError.
- GIVEN a registered sync or async FederatedToolkit tool WHEN ToolDispatcher invokes it with FederatedToolCallContext THEN the tool receives ctx and validated arguments and returns a typed JSON dict envelope without requiring FastMCP or any third-party MCP SDK.
- GIVEN a JSON-RPC 2.0 MCP client over stdio or Streamable HTTP WHEN it calls initialize, ping, tools/list, tools/call (or optional resources/prompts hooks) THEN McpJsonRpcServer responds with MCP 2025-03-26 compliant payloads including structuredContent and isError.
- GIVEN an HTTP/ASGI MCP endpoint protected by auth WHEN a request supplies neither a valid CU_PROJECT_SECRET Bearer/Token nor an active Django staff session (including when SECRET_KEY is supplied) THEN the request is rejected with HTTP 401.
- GIVEN manage.py cu_tools or a thin host wrapper built on run_django_tools_cli WHEN operators run list, schema, call (--json/--file, --format json|table), or mcp THEN it executes the exact same ToolRegistry and ToolDispatcher as the MCP server.
closure:
  status: completed
  closed_at: 2026-12-29T16:23:28.489Z
  target_base: main
  target_base_commit: 4586f994b1421a2c5cc4bec326421101f189fa13
  task_receipts:
    django-cli-and-management-command:
      run_id: P-308-20261229152821-239812-1
      node_cursor: root:django-cli-and-management-command.deliver
      gate_id: deliver
      worker_id: deliverer-p308-t3-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: f670de70858e055ac21ef27c2db93f1aeb379038
      committed_oid: b96d93e291c29f52ef47f4e8aad3d9dff5e829b7
      accepted_at: 2026-12-29T16:13:38.696Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SINGLE-OWNER
          verified: []
    exports-and-docs:
      run_id: P-308-20261229152821-239812-1
      node_cursor: root:exports-and-docs.deliver
      gate_id: deliver
      worker_id: deliverer-p308-t4-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: b3e228762d670a3686aa3a2869a6f652b9376bbc
      committed_oid: 38bfab25073301f852638ce9c554ed3b1f95dc3b
      accepted_at: 2026-12-29T16:17:57.835Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SINGLE-OWNER
          verified: []
    jsonrpc-mcp-server-and-auth:
      run_id: P-308-20261229152821-239812-1
      node_cursor: root:jsonrpc-mcp-server-and-auth.deliver
      gate_id: deliver
      worker_id: deliverer-p308-t2-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 26efcd14e33eb45cd37a171aa2cfbbde133714cb
      committed_oid: c3b91023b44bbd559eab83d3017919c26a55b450
      accepted_at: 2026-12-29T16:04:29.432Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SINGLE-OWNER
          verified: []
    tool-registry-and-dispatcher:
      run_id: P-308-20261229152821-239812-1
      node_cursor: root:tool-registry-and-dispatcher.deliver
      gate_id: deliver
      worker_id: deliverer-p308-t1-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: b01390896ebb58ab4e8374c69c45cfc4e430a29f
      committed_oid: 09b68ff8d426104a3dd15875cd364da08d701c72
      accepted_at: 2026-12-29T15:56:42.791Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SINGLE-OWNER
          verified: []
        review_summary: 'Deliver tool-registry-and-dispatcher: ToolRegistry, ToolSpec, JSON Schema derivation, and sync/async ToolDispatcher in contextunity.django.tools with unit tests.'
  rollup:
    verified_invariants:
      applicable:
      - INV-SINGLE-OWNER
      verified: []
    decisions:
    - 'P-308 Blueprint Decision: Place unified zero-dependency FederatedToolkit MCP + CLI runtime under contextunity.django.tools (registry.py, dispatcher.py, auth.py, mcp_server.py, cli.py) and management/commands/cu_tools.py. Keep contextunity.django.tools.ToolRegistry as an instance-scoped FederatedToolkit discovery/schema registry distinct from the global BiDi singleton contextunity.core.sdk.tools.ToolRegistry. Enforce CU_PROJECT_SECRET Bearer/Token (constant-time compare, explicitly rejecting Django SECRET_KEY) or active authenticated Django staff/superuser session in auth.py per P-308 AC, with an optional auth_verifier hook so planned EC-204 signed project-bound token hardening can plug in cleanly without rewriting McpJsonRpcServer. Use pure stdlib ThreadingHTTPServer + pure ASGI 3 (asgiref.typing) + asgiref.sync.async_to_sync/sync_to_async with zero new runtime dependencies. Read env vars exclusively via contextunity.core.config.env.get_env (ARCH-CONFIG-NO-RAW-ENVIRON-GET) and narrow untrusted payloads via contextunity.core.types.is_object_dict and contextunity.core.narrowing.object_attr.'
    deferred_findings:
    - 'Non-blocking README phrasing clarification: packages/django/README.md (MCP Server & HTTP/ASGI Authentication) says ''HTTP and ASGI endpoints (GET /health, POST <mount_path>) enforce auth by default'', whereas in McpJsonRpcServer (mcp_server.py:319, 360) GET /health is intentionally unauthenticated and only POST <mount_path> enforces auth. Recommend clarifying that sentence in a follow-up doc polish.'
    - 'Minor test-typing cleanup: packages/django/tests/test_tools_mcp_server.py:63-83 types auth_verifier as object and uses ''# type: ignore[arg-type]'' (flagged by acdd lint syntax.suppression_growth vs 4586f994). Replace parameter annotation with Callable[[str | None, str | None], bool] | None = None and remove the suppression in a follow-up cleanup.'
  metrics_summary:
    decisions_count: 1
    deferred_findings_count: 2
    failed_traces: 4
    passed_traces: 13
    schema_version: 1
    task_receipts_count: 4
    tasks_cancelled: 0
    tasks_completed: 4
    tasks_total: 4
    total_claims: 26
    total_review_cycles: 1
    total_traces: 19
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
target: Implement ToolRegistry, ToolSpec, JSON Schema derivation (Pydantic input model + typed Python signatures), and sync/async ToolDispatcher over FederatedToolkit and FederatedToolCallContext in contextunity.django.tools
scope:
- packages/django/src/contextunity/django/tools/__init__.py
- packages/django/src/contextunity/django/tools/registry.py
- packages/django/src/contextunity/django/tools/dispatcher.py
- packages/django/tests/test_tools_registry_dispatcher.py
tags:
- default
invariants:
- INV-SINGLE-OWNER
acceptance_criteria:
- GIVEN FederatedToolkit classes with both Pydantic-bound tools and plain typed Python tools WHEN ToolRegistry.list_specs() runs THEN each ToolSpec carries name, toolkit, summary, description, parameters, and a valid JSON Schema object.
- GIVEN two toolkits exporting the same tool name WHEN ToolRegistry initializes THEN it raises ValueError fail-closed.
- GIVEN CONTEXTUNITY_TOOLKITS and CONTEXTUNITY_EXCLUDED_TOOLKITS in Django settings WHEN ToolRegistry.from_django_settings() runs THEN excluded toolkits are skipped and invalid dotted paths fail closed.
- GIVEN sync and async @tool handlers WHEN ToolDispatcher.invoke_sync() or invoke_async() runs with FederatedToolCallContext THEN both execute cleanly and return dict[str, object] envelopes.
contract_revision: 1
status: completed
receipt:
  run_id: P-308-20261229152821-239812-1
  node_cursor: root:tool-registry-and-dispatcher.deliver
  gate_id: deliver
  worker_id: deliverer-p308-t1-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: b01390896ebb58ab4e8374c69c45cfc4e430a29f
  committed_oid: 09b68ff8d426104a3dd15875cd364da08d701c72
  accepted_at: 2026-12-29T15:56:42.791Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SINGLE-OWNER
      verified: []
    review_summary: 'Deliver tool-registry-and-dispatcher: ToolRegistry, ToolSpec, JSON Schema derivation, and sync/async ToolDispatcher in contextunity.django.tools with unit tests.'
```

### task: jsonrpc-mcp-server-and-auth

```yaml
task_ref: jsonrpc-mcp-server-and-auth
target: Implement zero-dependency MCP JSON-RPC 2.0 (2025-03-26) server (stdio + Streamable HTTP, optional resources/prompts hooks) and Django auth verifier (CU_PROJECT_SECRET bearer token + active staff session, rejecting SECRET_KEY)
scope:
- packages/django/src/contextunity/django/tools/mcp_server.py
- packages/django/src/contextunity/django/tools/auth.py
- packages/django/tests/test_tools_mcp_server.py
depends_on:
- tool-registry-and-dispatcher
tags:
- default
invariants:
- INV-SINGLE-OWNER
acceptance_criteria:
- GIVEN McpJsonRpcServer over a ToolRegistry WHEN initialize, ping, tools/list, and tools/call are handled over stdio or HTTP POST /mcp THEN responses conform to JSON-RPC 2.0 and MCP 2025-03-26 with structuredContent and isError.
- GIVEN malformed JSON, unknown method, or unknown tool name WHEN McpJsonRpcServer handles the request THEN it returns the corresponding JSON-RPC error code (-32700, -32601, -32602) without crashing.
- GIVEN HTTP auth enabled on Streamable HTTP WHEN requests present missing credentials, invalid tokens, inactive staff sessions, or Django SECRET_KEY THEN the server returns HTTP 401; valid CU_PROJECT_SECRET Bearer/Token or active staff session returns HTTP 200.
contract_revision: 1
status: completed
receipt:
  run_id: P-308-20261229152821-239812-1
  node_cursor: root:jsonrpc-mcp-server-and-auth.deliver
  gate_id: deliver
  worker_id: deliverer-p308-t2-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 26efcd14e33eb45cd37a171aa2cfbbde133714cb
  committed_oid: c3b91023b44bbd559eab83d3017919c26a55b450
  accepted_at: 2026-12-29T16:04:29.432Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SINGLE-OWNER
      verified: []
```

### task: django-cli-and-management-command

```yaml
task_ref: django-cli-and-management-command
target: 'Implement universal Django management command (cu_tools: list, schema, call, mcp) with json/table formatting and reusable standalone CLI wrapper factory (run_django_tools_cli)'
scope:
- packages/django/src/contextunity/django/tools/cli.py
- packages/django/src/contextunity/django/management/__init__.py
- packages/django/src/contextunity/django/management/commands/__init__.py
- packages/django/src/contextunity/django/management/commands/cu_tools.py
- packages/django/tests/test_tools_cli.py
depends_on:
- tool-registry-and-dispatcher
- jsonrpc-mcp-server-and-auth
tags:
- default
invariants:
- INV-SINGLE-OWNER
acceptance_criteria:
- GIVEN manage.py cu_tools list|schema|call|mcp WHEN invoked with --json, --file, --format json|table, --tenant, and --user THEN it discovers and invokes tools via ToolRegistry/ToolDispatcher with deterministic exit codes (0 on ok, non-zero on error).
- GIVEN a host CLI built with run_django_tools_cli(prog='erp-cli', extra_subcommands=...) WHEN invoked with standard tool subcommands or host-specific subcommands THEN it bootstraps Django fail-closed (requiring DJANGO_SETTINGS_MODULE) and dispatches cleanly.
contract_revision: 1
status: completed
receipt:
  run_id: P-308-20261229152821-239812-1
  node_cursor: root:django-cli-and-management-command.deliver
  gate_id: deliver
  worker_id: deliverer-p308-t3-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: f670de70858e055ac21ef27c2db93f1aeb379038
  committed_oid: b96d93e291c29f52ef47f4e8aad3d9dff5e829b7
  accepted_at: 2026-12-29T16:13:38.696Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SINGLE-OWNER
      verified: []
```

### task: exports-and-docs

```yaml
task_ref: exports-and-docs
target: Export public contextunity.django.tools API from contextunity.django and document host/extension integration patterns in packages/django/README.md
scope:
- packages/django/src/contextunity/django/__init__.py
- packages/django/README.md
depends_on:
- django-cli-and-management-command
tags:
- default
- docs
invariants:
- INV-SINGLE-OWNER
acceptance_criteria:
- GIVEN packages/django WHEN ruff check, basedpyright --warnings, and pytest run THEN all checks pass with zero warnings and README.md documents settings, MCP stdio/HTTP auth, and CLI wrapper wiring for ERP, Commerce, and host projects.
contract_revision: 1
status: completed
receipt:
  run_id: P-308-20261229152821-239812-1
  node_cursor: root:exports-and-docs.deliver
  gate_id: deliver
  worker_id: deliverer-p308-t4-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: b3e228762d670a3686aa3a2869a6f652b9376bbc
  committed_oid: 38bfab25073301f852638ce9c554ed3b1f95dc3b
  accepted_at: 2026-12-29T16:17:57.835Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SINGLE-OWNER
      verified: []
```
