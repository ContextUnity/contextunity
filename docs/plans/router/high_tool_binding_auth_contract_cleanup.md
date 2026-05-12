# Router Tool Binding + Auth Contract Cleanup
**Initiative**: `packages/core/`, `services/router/`, `services/shield/`, `services/view/`
**Priority**: High
**Status**: ✅ Implemented

## 1. Context & Goal

Clean up the v1alpha6 Router graph/tool/auth contract after the current refactor drifted from the agreed design.

**Rationale & Impact**:
- Prevent graph execution failures caused by treating platform tools as a fourth node type.
- Make the manifest contract simpler: only `llm`, `agent`, and `tool` nodes; tool routing is determined by `tool_binding`.
- Enforce clear OpenSource vs Enterprise auth paths:
  - OpenSource: HMAC token directly to Router.
  - Enterprise: project uses HMAC bootstrap only with Shield; Shield issues Ed25519 ContextTokens; Router verifies only Ed25519 tokens via Shield public key.
- Restore explicit `tools:register:<project_id>` authorization for manifest registration.
- Make ToolExecutorStream authentication unambiguous: signed token + rotating stream nonce.
- Ensure admin gRPC auth failures propagate as real gRPC statuses instead of OK payloads.

## 2. Boundaries & Invariants

- No `git commit`, `git push`, `git restore`, or destructive checkout.
- No `.proto` changes planned.
- No backward compatibility for `type: platform` in canonical schemas/templates.
- Node types are exactly: `llm`, `agent`, `tool`.
- `tool_binding` normalization:
  - `federated:<name>` → project-owned BiDi tool.
  - `platform:<name>` → platform registry tool.
  - `<name>` bare shorthand → `platform:<name>`.
- Federated tools are collected only from explicit `federated:*` bindings.
- Enterprise Router calls use a Shield-signed token carrying all required claims.
- OpenSource Router calls use HMAC token signed with shared project secret.
- RegisterManifest requires `tools:register:<project_id>`.
- ToolExecutorStream requires valid signed token plus current stream nonce.

## 3. Execution Steps (Embedded ToDo)

- [x] **Phase 1: Normalize manifest/tool schema**
  - Remove `platform` from Core `RouterNodeType` and Router template `NodeType`.
  - Add/adjust `parse_tool_ref()` so bare bindings normalize to `platform`.
  - Validate `tool_binding` shape so only bare platform shorthand, `platform:*`, or explicit `federated:*` are accepted.
  - Migrate Router YAML templates/tests/docs from `type: platform` to `type: tool`.

- [x] **Phase 2: Route tool nodes by binding namespace**
  - Refactor compiler/node factory so `node.type == "tool"` dispatches by normalized `tool_binding` namespace.
  - `platform:*` or bare → `make_platform_node()`.
  - `federated:*` → `make_federated_node()`.
  - Keep `llm` and `agent` behavior unchanged.

- [x] **Phase 3: Fix platform tool security execution**
  - Platform-bound tool nodes must attenuate to PlatformToolRegistry `required_scopes`, not `tool:<name>`.
  - Inject the active/attenuated token into `state["__token__"]` before platform executor dispatch.
  - Update `PlatformToolRegistry.check_scopes()` to use effective permission checks (`token.has_permission`) so inheritance/wildcards work.

- [x] **Phase 4: Fix local graph config shape**
  - Stop wrapping local graph config as `{ "config": graph_config.config }`.
  - Pass the canonical config dict directly.
  - Update config resolution if needed to keep graph-wide defaults working without backward-compat dual shapes.

- [x] **Phase 5: Restore RegisterManifest authorization**
  - SDK bootstrap registration tokens include `tools:register:<project_id>`.
  - Router RegisterManifest calls `authorize(..., registration_project_id=project_id, tenant_id=tenant_id)`.
  - Add tests rejecting empty-permission registration tokens.

- [x] **Phase 6: Enterprise/OpenSource auth split**
  - In Enterprise mode, Router receives only Shield-issued session tokens.
  - Ensure `SessionTokenBackend` does not silently ignore a provided user/request token; it must use a Shield-issued token or fail closed until Shield claim-exchange support is implemented.
  - Ensure Shield `IssueSessionToken` supports issuing tokens with required claims/permissions from project policy.

- [x] **Phase 7: ToolExecutorStream auth + nonce rotation**
  - Require verified auth context in `ToolExecutorStream`.
  - Verify token project/tenant matches ready payload project.
  - Require `stream:executor` or `stream:executor:<project_id>` permission.
  - Keep stream nonce encrypted in Redis and rotate on RegisterManifest/re-register; add TTL if feasible with current registry helper.

- [x] **Phase 8: View admin gRPC auth handling**
  - Replace broad local error payload handling with centralized `grpc_error_handler` or re-raise `SecurityError` before business error handling.

- [x] **Phase 9: Verification**
  - Run targeted Core/Router/Shield/View tests.
  - Add regression tests for:
    - schema rejects `type: platform`;
    - bare `tool_binding` normalizes to platform;
    - `federated:*` is the only federated registration source;
    - platform-bound tool node executes with platform scopes;
    - RegisterManifest requires `tools:register:<project_id>`;
    - Enterprise uses Shield-issued session tokens.

- [x] **Phase 10: Documentation + hygiene**
  - Update Router docs/README/AGENTS references to the three-node contract.
  - Run MemPalace sync for changed docs/code paths.

## 4. Verification Notes

Implemented after user approval. Targeted verification reached `485 passed` for Core/Router/Shield suites. A View dashboard route test was not runnable in this shell because `DJANGO_SETTINGS_MODULE` was not configured before fixture setup; the admin gRPC service code was linted and wired through centralized `grpc_error_handler`.
