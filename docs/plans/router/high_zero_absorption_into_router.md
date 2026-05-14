# Zero → Router Absorption (RouterShadower)

**Initiative**: `services/zero/` → `services/router/src/contextunity/router/cortex/privacy/`
**Priority**: High
**Status**: 🚧 In Progress

## 1. Context & Goal

**What**: Absorb `contextunity.zero` service into `contextunity.router` as the internal `cortex/privacy/` package. Zero ceases to exist as a standalone gRPC service.

**Rationale**: The RFC canonical model defines 5 services (Router, Brain, Worker, Shield, Forge). Zero is not one of them — its logic belongs to **RouterShadower** (PII masking, privacy proxy, persona injection). Currently Router already imports zero's code via lazy imports; zero's gRPC server adds unnecessary deployment complexity and network overhead for what is fundamentally an in-process privacy pipeline.

**Key decisions** (confirmed):
- **Full merge** — code moves into `router/cortex/privacy/`, not an extension library
- **PII always-on** by default for every LLM call. Disable only via explicit `privacy.pii: false` in router policy
- **BulkRunner** → platform tool scaffold (`privacy_bulk_scan`)
- **ZeroGraph** → dropped (redundant with `secure_node` wrapping)
- **PersonaEngine** → becomes LLM node property. Node-level > global policy. Default persona: "ContextUnity Harmless Agent"
- **Schema bump**: `v1alpha6` → `v1alpha7` (confirmed)
- **Tool rename**: `zero_*` → `privacy_*` (no aliases)
- **traverse/tagrai**: will get explicit `privacy.pii: false` (PII was disabled before, keep disabled)
- **Persona hierarchy**: `node.persona` overrides `router.policy.privacy.persona_template`
- **Zero plans**: moved to `docs/plans/router/` (done/ for completed, active for egress proxy)

## 2. Boundaries & Invariants

### Files affected
| Area | Files |
|------|-------|
| **Source (delete after)** | `services/zero/` (2961 LOC source, 1792 LOC tests) |
| **Target** | `services/router/src/contextunity/router/cortex/privacy/` (new package) |
| **Manifest models** | `packages/core/src/contextunity/core/manifest/models.py` (remove `ZeroSection`, `services.zero`) |
| **Manifest router** | `packages/core/src/contextunity/core/manifest/router.py` (add `PrivacyPolicy` to `RouterPolicy`) |
| **Manifest generators** | `packages/core/src/contextunity/core/manifest/generators.py` (remove `pii_masking` per-node, make global) |
| **Secure node** | `services/router/src/contextunity/router/cortex/secure_node.py` (PII always-on) |
| **Privacy tools** | `services/router/src/contextunity/router/modules/tools/privacy_tools.py` (remove gRPC dual-path) |
| **Platform tools** | `services/router/src/contextunity/router/cortex/compiler/platform_tools/zero.py` → `privacy.py` |
| **Builder** | `services/router/src/contextunity/router/cortex/builder.py` (remove ZeroGraph import) |
| **pyproject.toml** | Root + `services/router/pyproject.toml` (remove zero workspace/dep) |
| **CI** | `.github/workflows/ci.yml` (remove zero test job) |
| **Docs** | README, AGENTS.md, architecture.md, LLM context, website sidebar |
| **Project manifests** | `projects/nszu/`, `projects/traverse/`, `projects/tagrai/` |
| **Plans** | `docs/plans/zero/` deleted; files moved to `docs/plans/router/done/` and `docs/plans/router/` |

### Invariants (must NOT break)
- Existing PII masking behavior in `nszu` project (medical data protection)
- ContextToken SPOT principle — token carries tenant/permissions
- gRPC interceptor chain for Router
- Platform tool registry contract
- Manifest schema version bump to `v1alpha7` (breaking: removes `zero` section)
- All Router tests must pass after migration

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Create privacy package in Router
- [ ] Create `services/router/src/contextunity/router/cortex/privacy/__init__.py`
- [ ] Copy masking engine: `zero/masking/` → `privacy/masking/` (config, contracts, defaults, encryption, masker, scanner, store, tokens, unmasker, rules/)
- [ ] Copy `zero/anonymizer.py` → `privacy/anonymizer.py`
- [ ] Copy `zero/proxy.py` → `privacy/proxy.py`
- [ ] Copy `zero/schemas.py` → `privacy/schemas.py`
- [ ] Copy `zero/middleware.py` → `privacy/middleware.py`
- [ ] Copy `zero/qa.py` → `privacy/qa.py` (BulkRunner)
- [ ] Rewrite all internal imports from `contextunity.zero.*` → `contextunity.router.cortex.privacy.*`
- [ ] Copy `zero/persona.py` → `privacy/persona.py` (PersonaEngine, to be refactored in Phase 4)
- [ ] Verify: `uv run ruff check services/router/` passes with new modules

### Phase 2: Rewire Router consumers to local privacy
- [ ] **privacy_tools.py**: Remove gRPC dual-path (`_get_grpc_stub`, `_grpc_call`, `_use_rpc`). All calls become direct local imports from `cortex.privacy`
- [ ] **platform_tools/zero.py** → rename to `platform_tools/privacy.py`:
  - Rename `zero_anonymize` → `privacy_anonymize` (or keep as alias for compat)
  - Rename `zero_deanonymize` → `privacy_deanonymize`
  - Rename `zero_scan_pii` → `privacy_scan_pii`
  - Rename `zero_process_prompt` → `privacy_process_prompt`
  - Remove gRPC `_get_zero_client()` — use local `ProxyService`
  - Update `register_zero_tools()` → `register_privacy_tools()`
- [ ] **platform_tools/__init__.py**: Update import from `.zero` to `.privacy`
- [ ] **builder.py**: Remove `from contextunity.zero.graph import build_zero_graph` import
- [ ] **pii.py** (`cortex/utils/pii.py`): Update docstrings from "contextunity.zero" references
- [ ] **BulkRunner**: Register as platform tool `privacy_bulk_scan` scaffold in `platform_tools/privacy.py`
- [ ] Verify: All Router tests pass

### Phase 3: PII always-on + manifest schema
- [ ] **secure_node.py**:
  - Remove `_zero_on = bool((_services.get("zero") or {}).get("enabled"))` check
  - PII anonymize/deanonymize runs by default on every LLM node
  - Add new policy check: skip PII only if `router.policy.privacy.pii` is explicitly `false`
  - Remove `"zero:check_pii"`, `"zero:anonymize"` scope requirements — privacy is always available
  - Update provenance from conditional `zero:pii_applied` to always-present
- [ ] **Manifest models** (`models.py`):
  - Remove `ZeroSection` class
  - Remove `zero: ZeroSection | None` from `ContextUnityProject`
  - Remove `zero: ServiceEnablement | None` from `ServicesSection`
  - Bump `apiVersion` to `"contextunity/v1alpha7"`
- [ ] **Manifest router** (`router.py`):
  - Add `PrivacyPolicy` model to `RouterPolicy`:
    ```python
    class PrivacyPolicy(BaseModel):
        model_config = ConfigDict(extra="forbid")
        pii: bool = True  # Default: always on
        persona_template: str | None = None  # Default: ghost-in-the-shell
    ```
  - Add `privacy: PrivacyPolicy | None = None` to `RouterPolicy`
  - Remove `pii_masking: bool | None = None` from `RouterNode` (global, not per-node)
- [ ] **Manifest generators** (`generators.py`):
  - Remove per-node `pii_masking` aggregation logic
  - Privacy policy comes from `router.policy.privacy`
- [ ] **Project manifests**: Update `nszu`, `traverse`, `tagrai`:
  - Remove `zero: { enabled: true/false }` from `services:`
  - Remove `zero:` top-level section
  - Add `privacy:` to `router.policy:` where PII was explicitly enabled
  - Update `apiVersion` to `v1alpha7`
- [ ] Verify: Manifest validation tests pass with new schema

### Phase 4: PersonaEngine → LLM node property
- [ ] Add `persona` field to `RouterNode` model:
  ```python
  persona: str | None = None  # Template name or inline system prompt
  ```
- [ ] Create default template file `ghost-in-the-shell.yml` in `cortex/privacy/templates/`
- [ ] Integrate persona injection into LLM node executor:
  - If `node.persona` is set → inject persona system prompt from template or inline
  - If `router.policy.privacy.persona_template` is set → use as default for all nodes
  - Template resolution: check `cortex/privacy/templates/{name}.yml`
- [ ] Move persona logic from `privacy_tools.py` tool into node executor
- [ ] Update secure_node to apply persona before LLM call (after PII masking)
- [ ] Verify: Persona injection tests pass

### Phase 5: Migrate tests
- [ ] Copy `services/zero/tests/masking/` → `services/router/tests/unit/privacy/masking/`
- [ ] Copy relevant tests from `services/zero/tests/` → `services/router/tests/unit/privacy/`:
  - `test_anonymizer.py`
  - `test_middleware.py`
  - `test_persona.py`
  - `test_config.py` (merge relevant parts into router config tests)
  - `test_proxy.py`
  - `test_qa.py`
  - `test_encryption.py`
- [ ] Drop: `test_graph.py` (ZeroGraph dropped), `test_service.py` (gRPC servicer dropped), `test_interceptors.py` (gRPC interceptors dropped), `test_config.py` (ZeroConfig merged)
- [ ] Update test imports from `contextunity.zero.*` → `contextunity.router.cortex.privacy.*`
- [ ] Run full Router test suite: `uv run --package contextunity-router pytest`
- [ ] Run mutation tests: `mise run mutate` (router changes)

### Phase 5.5: Migrate zero:* permission scopes
- [ ] Rename `Permissions.ZERO_ANONYMIZE` → `Permissions.PRIVACY_ANONYMIZE` = `"privacy:anonymize"`
- [ ] Add `PRIVACY_DEANONYMIZE = "privacy:deanonymize"`
- [ ] Add `PRIVACY_CHECK_PII = "privacy:check_pii"`
- [ ] Update `DEFAULT_PERMISSIONS` and `NAMESPACE_PROFILES`
- [ ] Update `secure_node.py` scope requirements from `zero:*` → `privacy:*`
- [ ] Absorb `high_security_mitigation.md` items:
  - M3.1 (eager session destruction) → verify in `privacy/proxy.py` `finally: destroy_session()`
  - M3.2 (hardened TTL) → add `PRIVACY_SESSION_MAX_TTL=60` to RouterConfig
  - M3.3 (container hardening) → N/A, no separate container
  - M3.4 (metrics) → add `privacy_sessions_active` metric to Router

### Phase 6: Delete services/zero and update ecosystem
- [ ] Remove `services/zero/` directory entirely
- [ ] Remove `contextunity-zero` from root `pyproject.toml` workspace members
- [ ] Remove `contextunity-zero` from root `pyproject.toml` dev-dependencies
- [ ] Remove `contextunity-zero` dependency from `services/router/pyproject.toml`
- [ ] Update `.github/workflows/ci.yml` — remove zero test job
- [ ] Update `README.md` — remove zero from architecture tree
- [ ] Update `.agents/AGENTS.md` — remove zero service description
- [ ] Update `docs/architecture.md` — remove zero row, add privacy note to Router
- [ ] Update LLM context files (`01_docs.md`, `03_rules_skills_agents.md`, `04_plans_active.md`)
- [ ] Update `contextunity-spatial-internals` skill (references zero)
- [ ] Update `services/workshop/src/contextunity/workshop/mcp/tools/devtools.py` — remove `contextunity.spatial` (already done), remove `contextunity.zero`
- [x] Archive zero plans: moved to `docs/plans/router/done/` (completed plans) and `docs/plans/router/` (egress proxy)
- [x] Delete `docs/plans/zero/` directory
- [ ] Update website sidebar: `docs/website/astro.config.mjs`
- [ ] Update `.agents/lessons.md` — add entry about zero absorption
- [ ] Update `high_zero_trust_egress_proxy.md` — rewrite for Router-internal architecture (no gRPC to zero)
- [ ] Run `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py`
- [ ] MemPalace: file new drawer with absorption summary
- [ ] MemPalace diary entry

### Phase 7: Verification
- [ ] `uv run ruff check .` — clean
- [ ] `uv run --package contextunity-router pytest` — all pass
- [ ] `uv run --package contextunity-core pytest` — all pass (manifest changes)
- [ ] `mise run mutate` — 100% kill rate on changed code
- [ ] `grep -rn 'contextunity.zero' .` — zero references remaining (except done/ plans)
- [ ] CI pipeline — green

## 4. User Review — APPROVED

All decisions confirmed:
- ✅ Schema bump `v1alpha6` → `v1alpha7`
- ✅ Tool rename `zero_*` → `privacy_*` (no aliases)
- ✅ traverse/tagrai get explicit `privacy.pii: false`
- ✅ Default persona: "ContextUnity Harmless Agent"
- ✅ Persona hierarchy: node > global
