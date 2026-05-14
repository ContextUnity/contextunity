# 📝 Lessons Learned

Categorized learnings from development sessions. Review at the start of each session.

Categories: `[ARCH]` Architecture | `[SYNTAX]` Syntax | `[LOGIC]` Logic | `[PROCESS]` Process | `[SECURITY]` Security | `[PERF]` Performance

---

### [ARCH] Proto fields are append-only
- **Date**: 2026-01-28
- **Context**: Modifying proto fields broke downstream services
- **Root Cause**: Proto serialization depends on field numbers
- **Rule**: NEVER remove or renumber proto fields. Add new fields as `optional`
- **Affected**: `packages/core/protos/`

### [SYNTAX] gRPC generated imports need relative fix
- **Date**: 2026-01-29
- **Context**: Generated `_pb2_grpc.py` had absolute imports that failed in package context
- **Root Cause**: `grpc_tools.protoc` generates absolute imports by default
- **Rule**: Run `sed -i 's/^import \([a-z_]*\)_pb2 as/from . import \1_pb2 as/' src/contextunity.core/*_pb2_grpc.py` after `compile_protos.sh`
- **Affected**: `packages/core/src/contextunity.core/*_pb2_grpc.py`

### [LOGIC] Temporal Schedule ≠ Worker
- **Date**: 2026-01-28
- **Context**: Started worker, expected scheduled runs — nothing happened
- **Root Cause**: Worker only executes tasks; Schedule creates them on a cron
- **Rule**: Must create schedule separately after starting worker
- **Affected**: All Temporal-based projects

### [LOGIC] ContextUnit uses `payload`, not `metadata`
- **Date**: 2026-01-29
- **Context**: Passed data in `unit.metadata`, server couldn't find it
- **Root Cause**: `metadata` is for tracing/headers, `payload` is for business data
- **Rule**: Data always goes in `unit.payload`
- **Affected**: All gRPC calls

### [PROCESS] Always check existing tests before refactoring
- **Date**: 2026-02-14
- **Context**: Refactored module without checking — broke existing tests
- **Root Cause**: Didn't scan for test files before modifying code
- **Rule**: Run `grep` or `find` for test files referencing the module before touching it
- **Affected**: All refactoring tasks

### [ARCH] 400-Line Code Scale
- **Date**: 2026-01-30
- **Context**: Single 800-line file became unmaintainable
- **Root Cause**: No split discipline for growing files
- **Rule**: Any file > 400 lines MUST be split into a subpackage with focused modules
- **Affected**: All services

### [SECURITY] No os.getenv for managed settings
- **Date**: 2026-01-28
- **Context**: Scattered `os.getenv()` calls led to inconsistent defaults and missing validation
- **Root Cause**: No centralized config enforcement
- **Rule**: Use `SharedConfig` / `SharedSecurityConfig` from contextunity.core. Direct `os.getenv()` is forbidden for managed settings
- **Affected**: All services

### [SYNTAX] Tailwind browser CDN breaks Django {{ }} tags
- **Date**: 2026-02-14
- **Context**: Template variables like `{{ trace.timing_ms }}` rendered as literal text
- **Root Cause**: Tailwind CDN (`cdn.tailwindcss.com`) scans DOM and intercepts `{{ }}` in class attributes, corrupting nearby template tags
- **Rule**: (1) Never split `{{ }}` across lines (2) Never put `{{ }}` inside `class=` attributes (3) Never split `{% %}` across lines (4) Always space `==` in `{% if %}`
- **Affected**: `services/view/src/templates/dashboard/*.html`
- **Skill**: `.agent/skills/view_template_debug/SKILL.md`

### [SYNTAX] Django template tags MUST be single-line
- **Date**: 2026-02-17
- **Context**: Generated `{% if u.alarms_created %}onclick="..."{% endif %}` split across 3 lines — Django silently ignored it, `onclick` never appeared in rendered HTML
- **Root Cause**: Django's template tag regex does NOT use `re.DOTALL` — a `{% %}` tag split across lines is treated as literal text, not a tag
- **Rule**: NEVER split `{% %}` or `{{ }}` across lines. Every template tag must start and end on the SAME line. This applies to ALL Django projects, not just Tailwind ones.
- **Affected**: ALL Django templates (`*.html`)

### [PROCESS] Stateless LLM Agent Capabilities Limit
- **Date**: 2026-04-12
- **Context**: Claimed "I will remember to run the planning skill next time" after failing to apply the Bite-Sized TDD format to an architectural task.
- **Root Cause**: LLM agents are inherently stateless across conversational boundaries. Making promises about future execution logic ("I will check this next time") is an algorithmic hallucination unless the behavior is rigidly anchored in persistent memory streams.
- **Rule**: Never promise to "remember" organic context. If a localized skill (`.agent/skills/.../SKILL.md`) imposes strict execution rules, the only way to adhere to it is to explicitly add it to the Pre-flight/Discovery checklist of `.agent/todo.md` or dynamically query it during workflow initialization. Evidence before assertions.
- **Affected**: Agent Orchestration & Planning 

### [ARCH] Dead graphs in cortex/graphs — analytics, self_healing, tool_executor
- **Date**: 2026-04-14
- **Context**: `analytics/` and `self_healing/` imported `contextunity.analytics` and `contextunity.api` — packages that never existed. `tool_executor/` was superseded by `make_federated_node()`.
- **Root Cause**: Early prototypes committed and never cleaned up. `@register_graph` decorators made them look "active" even though they were broken.
- **Rule**: Before trusting `@register_graph`-decorated graphs, verify their imports actually resolve. Dead imports = dead graph. Renamed `custom/` → `compiler/` — the graph compiler is infrastructure, not a user-facing graph type.
- **Affected**: `services/router/src/contextunity/router/cortex/graphs/`

### [INFRA] Proto rebuild generates wrong imports
- **Date**: 2026-04-14
- **Context**: Running `grpc_tools.protoc` with `-I packages/core/protos --python_out=packages/core/src/contextunity/core` generates `import contextunit_pb2` (absolute) instead of the correct namespace path. The import is actually unused — newer protobuf embeds dependencies in serialized descriptors.
- **Root Cause**: `protoc` output path doesn't match Python namespace. The `_pb2.py` file gets an absolute import that can't resolve from the `contextunity.core` package.
- **Rule**: After proto rebuild, always: (1) remove the unused `import contextunit_pb2` line from `_pb2.py`, (2) fix `from contextunity.core import contextunit_pb2` in `_pb2_grpc.py` (grpc stubs DO use it), (3) verify with `uv run python -c "from contextunity.core import router_pb2_grpc"`.
- **Affected**: `packages/core/src/contextunity/core/router_pb2.py`, `router_pb2_grpc.py`

### [ARCH] Compile-first-then-swap for graph registration
- **Date**: 2026-04-14
- **Context**: Lazy graph compilation in `_register_graph()` allowed corrupt manifests to replace working graphs in the registry.
- **Root Cause**: Builder was called lazily (inside a lambda) — failures happened at execution time, not registration time. The registry already pointed to the broken builder.
- **Rule**: Always compile eagerly during registration. If compilation fails, re-raise without touching the registry. Only swap the compiled result into the registry on success.
- **Affected**: `services/router/src/contextunity/router/service/mixins/registration.py`

### [ARCH] Cross-cutting concerns belong in executors, not graph nodes
- **Date**: 2026-04-14
- **Context**: Attempted to inject a `_pii_scan` graph node between the last user node and `_memory_save`. User correctly identified this was wrong — Zero already wraps operations inline.
- **Root Cause**: Treating infrastructure concerns (PII scanning) as graph-level nodes adds latency and exposes internals to manifests.
- **Rule**: Cross-cutting concerns (PII scanning, rate limiting, audit logging) should be handled internally by the relevant executor (e.g., `brain_memory_write` calls Zero internally), not as separate visible graph nodes.
- **Affected**: `services/router/src/contextunity/router/cortex/graphs/compiler/memory_injection.py`

### [SEC] Override merge must whitelist allowed keys
- **Date**: 2026-04-15
- **Context**: Template override merge accepted arbitrary keys. Consumer could inject `name` to change node identity.
- **Root Cause**: No key validation on override dict — any dict key was merged into the node dict.
- **Rule**: Maintain `_SAFE_OVERRIDE_KEYS` frozenset. Only `model`, `prompt_ref`, `tool_binding`, `pii_masking`, `response_format`, `config` are mutable via overrides. `name` and `type` are identity/privilege fields — never override.
- **Affected**: `services/router/src/contextunity/router/cortex/graphs/compiler/template_loader.py`

### [SEC] Template dispatch uses yaml: prefix for explicit routing
- **Date**: 2026-04-15
- **Context**: Registration mixin had catch-all `ValueError` for unknown templates. Adding YAML template support needed explicit routing.
- **Root Cause**: Without explicit prefix, ambiguity between built-in template names and YAML file names.
- **Rule**: YAML templates use `yaml:<name>` prefix in manifest. Built-in templates are matched by exact name. Unknown templates → `ConfigurationError` (not `ValueError`). Always atomic compile-first-then-swap.
- **Affected**: `services/router/src/contextunity/router/service/mixins/registration.py`

### [ARCH] Domain nodes are platform tools, not generic LLM nodes
- **Date**: 2026-04-15
- **Context**: RAG nodes were mapped as `type: llm` in plans. Attempted Phase 5 migration with `make_llm_node()`.
- **Root Cause**: Node functions contain substantial business logic (taxonomy enrichment, JSON parsing, citation formatting, RagPipeline orchestration). Generic `make_llm_node()` does `messages → LLM → content string` — cannot replicate this.
- **Rule**: All domain node implementations (RAG, SQL, news, commerce) are `router_*` platform tools via `PlatformToolRegistry`. Node logic preserved in `.py` files. YAML templates compose tools into pipelines. Projects override config via manifest `overrides:` section.
- **Affected**: `services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/`, all `docs/plans/router/` plans

### [ARCH] Plan synchronization — phase numbers must match across plans
- **Date**: 2026-04-15
- **Context**: `high_graph_compiler.md` Phase 5 = "Internal Graph Migration" but `high_unified_graph_architecture.md` Phase 5 = "Extension Migration". Different meanings, same number.
- **Rule**: Master plan (`high_unified_graph_architecture.md`) defines canonical phase numbers. All subordinate plans reference these numbers. When adding sub-phases, use `5b` suffix, not a new number.
- **Affected**: All `docs/plans/router/` plans and extension plans

### [ARCH] Platform tools need output_mode for state mutation patterns
- **Date**: 2026-04-15
- **Context**: `make_platform_node()` wraps executor results in `{state_output_key: result}`. Router tools return **direct state field updates** (e.g., `{"messages": [...], "user_query": "..."}`) — wrapping would break LangGraph state merging.
- **Rule**: Platform nodes with `output_mode: "direct"` in config return executor result as-is. Default `"wrapped"` mode preserved for brain/shield/worker/zero. Always configure `output_mode: direct` in YAML templates for `router_*` tools.
- **Affected**: `node_executors/platform.py`, all YAML templates using `router_*` tools

### [ARCH] Self-hosted tool prefixes skip service dependency validation
- **Date**: 2026-04-15
- **Context**: `validation.py:_validate_service_dependency()` requires `services.{prefix}.enabled: true` for platform tools. Router and language tools **run inside the Router process** — no external service to enable.
- **Rule**: Add self-hosted prefixes to `_SELF_HOSTED_PREFIXES` frozenset. These skip service dependency validation. Currently: `router_`, `language_`.
- **Affected**: `compiler/validation.py`, any future platform tools that are self-hosted

### [ARCH] Never duplicate executor boilerplate across tool files
- **Date**: 2026-04-16
- **Context**: When making platform tools "self-contained", I duplicated config injection + error handling + PlatformServiceError wrapping into every tool file. That's not self-containment — it's copy-paste disguised as architecture.
- **Rule**: Shared infrastructure (error wrapping, config injection) must live ONCE in `_base.py`'s `make_platform_executor()`. Tool files contain only: business logic + frozen config class. Registration is declarative in `__init__.py`.
- **Anti-pattern**: "Each file has its own executor" → identical try/except blocks × 12 files.
- **Correct pattern**: Generic factory creates executors; non-standard tools provide a slim `platform_execute(state) → dict` adapter.

### [LOGIC] Test mocks must mirror production data structures exactly
- **Date**: 2026-04-16
- **Context**: `test_execute_node.py` stored `GraphEntry` objects in `_project_graphs`, but production stores `dict[str, str]` (graph_key → resolved name). Tests passed while production would crash with `AttributeError` on `.router_callbacks`.
- **Rule**: Test fixtures must replicate the exact data types stored by production code. If registration stores strings, tests must store strings. Separate data concerns (`_project_router_callbacks`) must be tested independently.
- **Anti-pattern**: Storing rich objects in test mocks when production stores primitives — masks runtime crashes.
- **Affected**: `test_execute_node.py`, `node.py`, `registration.py`

### [ARCH] Validated Pydantic fields must be persisted if consumed downstream
- **Date**: 2026-04-16
- **Context**: `GraphEntry.router_callbacks` was validated during `RegisterManifest` but never stored. `ExecuteNode` tried to access it at runtime → crash. The field existed in the schema but vanished after registration.
- **Rule**: If a Pydantic model field is consumed by any downstream RPC (not just the validating one), it MUST be persisted in a lookup structure during registration. Use separate `_project_*` dicts for orthogonal concerns rather than overloading existing ones.
- **Affected**: `registration.py` → `_project_router_callbacks`, `node.py` → `_extract_graph_key()`

### [PROCESS] Doc drift after code refactoring
- **Date**: 2026-04-17
- **Context**: After platform_tools modularization (22 files) and commerce dir deletion, 6 doc files still referenced `router.py`, `router_sql.py`, `services.py`, `cortex/graphs/commerce/`, `cu/router/`, and old manifest formats.
- **Rule**: After any major refactoring, run `grep -rn` for old paths/filenames across `docs/website/`, `README.md`, and `AGENTS.md` before declaring done. Never trust existing docs — verify against `find`/`ls` first.
- **Affected**: All `AGENTS.md`, `README.md`, and Astro site pages

### [SECURITY] grpc.aio context.abort() does NOT stop execution
- **Date**: 2026-04-18
- **Context**: Calling `context.abort()` in a gRPC service method didn't prevent the next lines from executing.
- **Root Cause**: In `grpc.aio`, `context.abort()` signals abortion but does not halt Python control flow in the current frame unless explicitly handled or awaited. Execution falls through.
- **Rule**: ALWAYS add a `return` statement immediately after calling `context.abort(...)`.
- **Affected**: gRPC service methods
- **Skill**: `.agent/skills/code_quality/SKILL.md`

### [ARCH] Pydantic Hardening Mandate (extra="forbid")
- **Date**: 2026-04-18
- **Context**: Newly created configuration models (`ToolConfig`, `ToolDefinition`) lacked `extra="forbid"`, which was flagged during later review.
- **Root Cause**: Forgot to apply project-wide Pydantic standards outlined in `code_quality` skill.
- **Rule**: All Pydantic models MUST include `model_config = ConfigDict(extra="forbid")` unless explicitly handling arbitrary dynamic attributes.
- **Affected**: Pydantic BaseModel definitions
- **Skill**: `.agent/skills/code_quality/SKILL.md`

### [SECURITY] Top-level Imports and Semantic Exceptions
- **Date**: 2026-04-18
- **Context**: Security validator in `secrets.py` used `__import__("re")` inline and raised generic `ContextUnityError` for a path traversal attack.
- **Root Cause**: Bypassing module-level imports hides dependencies from static analysis. Raising generic exceptions defeats semantic protocol mapping.
- **Rule**: 1. Always use top-level `import re` and precompile regexes. 2. Always use a semantically accurate exception subclass (e.g., `SecurityError`).
- **Affected**: All security validation logic
- **Skill**: `.agent/skills/code_quality/SKILL.md`

### [PROCESS] MemPalace sync + memos on every structural file change
- **Date**: 2026-04-19
- **Context**: User requested sync run automatically and memos updated; stale drawers referenced deleted `tests/integration/*` and `commerce.py` runner.
- **Root Cause**: Palace indexes `source_file`; ghosts persist until `mempalace_sync.py` deletes missing paths; new layout was not filed into drawers.
- **Rule**: End of any turn that adds/moves/deletes under `docs/`, `tests/`, `packages/`, `services/`, `extensions/`: (1) run `python3 .agent/skills/mempalace_files_changed/scripts/mempalace_sync.py` (2) `mempalace_add_drawer` for new high-signal READMEs (3) append this file or `mempalace_diary_write`. See `AGENTS.md` MEMPALACE HYGIENE and `.agent/todo.md` pre-flight.
- **Affected**: All agents; canonical paths: `tests/contracts/`, `tests/integration_inproc/`, `tests/LIVE_INFRA.md`, legacy `tests/integration/README.md` only.

### [PROCESS] RAG/commerce/spatial out of root workspace + CI gate
- **Date**: 2026-04-19
- **Context**: Root `pyproject.toml` workspace no longer lists `extensions/rag`, `extensions/commerce`, or `extensions/spatial`; CI build jobs and pre-push pytest exclude their test trees; those packages use `contextunity-core = { path = "../../packages/core" }` in their own `pyproject.toml`.
- **Rule**: Run RAG/commerce/spatial tests from their package directory (`uv sync` + `uv run pytest`) when working on them; default monorepo gate uses `--ignore=extensions/rag/tests` (and commerce/spatial).
- **Affected**: `pyproject.toml`, `.github/workflows/ci.yml`, `scripts/hooks/pre-push`, `extensions/rag/pyproject.toml`, `extensions/commerce/pyproject.toml`, `extensions/spatial/pyproject.toml`
### [PROCESS] Local graph tool contract migration must be end-to-end
- **Date**: 2026-04-20
- **Context**: Migrating to namespaced `tool_binding` (`federated:` / `platform:`), removing graph-level `federated_tools`, and renaming template mode to `local`.
- **Rule**: Treat manifest/schema/runtime as one contract: update Core models + SDK bundle + Router payloads/registration/persistence + compiler executors + node executor tests in a single pass, then run both Core and Router targeted test suites.
- **Affected**: `packages/core/src/contextunity/core/manifest/*`, `packages/core/src/contextunity/core/sdk/bootstrap/api.py`, `services/router/src/contextunity/router/service/*`, `services/router/src/contextunity/router/cortex/compiler/*`
- [PROCESS] 2026-04-26: The PIM harvester price config (field_map.prices) often lacks explicit `"currency"` keys per column and relies on `label` or `original_name` (e.g. "RRP EUR", "Sale UAH"). Fallback detection from the label must be applied both in the UI (`dealers_list_view`, `dealer_edit_view`) and in the generic transformer pipeline (`get_price_currency_map` in `prices.py`) to prevent incorrect `UAH` fallbacks.

- [PROCESS] 2026-04-27: Added Router tool-binding/auth cleanup plan at docs/plans/router/high_tool_binding_auth_contract_cleanup.md. Contract decisions: node types are llm/agent/tool only; tool_binding namespace routes platform/federated; enterprise Router auth uses Shield Ed25519 only; RegisterManifest requires tools:register:<project_id>.
- [PROCESS] 2026-04-28: Implemented Router tool-binding/auth cleanup. Future Router graph work must keep `type` limited to `llm|agent|tool`; bare `tool_binding` means platform shorthand, only `federated:*` registers project-side BiDi tools, and `RegisterManifest`/stream auth must remain project-scoped (`tools:register:<project_id>`, `stream:executor:<project_id>`). Router auth uses `authorization: Bearer <ContextToken>`. Router → Brain trace payload `user_id` must match the forwarded verified token user_id; use `platform` only for non-user-bound service/sandbox tokens. Prompt versions must be carried directly on BrainAutoTracer assistant spans, not inferred from provenance. Ran MemPalace sync after code/docs/test changes.

[PROCESS] 2026-05-03: Harvester Normalization Schema Strictness:  top-level  is now correctly propagated into  by . Custom transformers must use  to ensure  Enum keys are serialized to strings before normalization, or FX conversions will silently fail.

[PROCESS] 2026-05-03: Harvester Normalization Schema Strictness: `HarvesterProduct` top-level `price_currencies` is now correctly propagated into `mapped['params']['price_currencies']` by `normalizer.py`. Custom transformers must use `model_dump(mode="json")` to ensure `PriceType` Enum keys are serialized to strings before normalization, or FX conversions will silently fail.

[PROCESS] 2026-05-07: Added Brain local SQLite/`sqlite-vec` parity/export plan at `docs/plans/brain/high_sqlite_vec_backend_parity_export.md`. Future Brain local backend work must prefer contract-level parity plus portable archive v1 over a Postgres SQL clone; split `sqlite_vec_store.py` before expanding because it is already over the 400-line rule.

[LOGIC] 2026-05-07: Brain blackboard handler contract uses `write_blackboard`/`read_blackboard` with UUID records (`scope_path`, `content`, `metadata`, `ttl_seconds`, `created_by`), not legacy SQLite `blackboard_write`/`blackboard_read` key-value helpers. Any local Brain backend must match `services/brain/src/contextunity/brain/service/handlers/blackboard.py` and Postgres `store/blackboard.py` method names/signatures.
- [PROCESS] 2026-05-08: Replaced Redis manifest discovery in TUI with Router 'IntrospectRegistrations' gRPC RPC (HMAC fallback for local mode).

- [PROCESS] 2026-05-08: CLI local reload cleanup + doc drift sync
  - Added `GRPC_SERVICE_SPECS` + `VIEW_PORT` SSOT in `LocalSupervisor` and used it from `tui.py`.
  - Prevented reload-mode stdout reader task accumulation by keying reader tasks per service.
  - TUI now reads `contextunity.yml` via `get_cli_config()` (not `cli.yml`).
  - `docs/plans/_platform/mid_local_execution_mode.md` corrected to match current implementation (removed `inject_cli_env()` claims).
  - Deleted unused `services/shield/.../service/local.py` factory.

- [PROCESS] 2026-05-08: TUI/Watcher hardening follow-up
  - Split TUI project card rendering into `tui_projects.py` to keep `tui.py` under 400 lines.
  - Watcher path matching now uses path-relative checks (no substring matching) and dead helpers were removed.
  - RedisProvider URL mode now uses explicit constructor path (no `__new__` bypass).

- [PROCESS] 2026-05-08: CLI config UX + external service wiring hardening
  - `contextunity config init` now asks per-file overwrite confirmation (`Y/n`) and supports non-interactive `--yes`.
  - `contextunity.yml` external sections (`shield`, `zero`) drive runtime env injection for local services via `CU_SHIELD_GRPC_URL` / `CU_ZERO_GRPC_URL`.
  - CLI/TUI status now probes external endpoint reachability and masks credentials by default; `config show --show-secrets` enables explicit full-value debug output.

- [PROCESS] 2026-05-08: ProjectStore unification phase 1
  - Project registry/key-material APIs now proxy through `ProjectStore` ABC with `InMemoryProjectStore`, `RedisProjectStore`, and explicit `set_project_store`/`reset_project_store` test hooks.
  - Do not remove the interceptor HMAC env fallback without RED tests covering no-record fallback, partial registered records, and stored `project_secret` verification.

### [ARCH] Config isolation: contextunity.yml is CLI-only
- **Date**: 2026-05-08
- **Context**: `~/.contextunity/contextunity.yml` with `redis.enabled: false` poisoned brain service startup — Brain couldn't join service mesh.
- **Root Cause**: Core's `_read_service_file` searched `~/.contextunity/` and loaded `contextunity.yml` for ALL callers including standalone services. The platform config leaked CLI defaults into services.
- **Rule**: `contextunity.yml` is **CLI-only**. Core's config loader has zero knowledge of it — it's just another `service_name="contextunity"` for the CLI. Services and CLI use the same `_read_service_file` factory, differing only in `fallback_dirs`. Services default to `[CWD]`, CLI passes `[CWD/.contextunity, ~/.contextunity]`. `CU_CONFIG_DIR` overrides both.
- **Precedence**: `ENV > .env (CWD) > service.yml > contextunity.yml > defaults`. More specific always wins.
- **Affected**: `packages/core/src/contextunity/core/config/loader.py`, `packages/core/src/contextunity/core/config/factory.py`, `packages/cli/src/contextunity/cli/config.py`

- [PROCESS] 2026-05-10: Router manifest hardened to v1alpha6 nested schema. Tool-specific config keys must live under `tool_config:` in node `config:` blocks — `platform.py` reads strictly from `node_config.get("tool_config", {})`, no flat fallback. `config_resolver.py` deep-merges `tool_config` across layers via `_merge_layer()`. All 5 YAML templates + 7 project manifests migrated. Edges use `from_node`/`to_node`. Plan moved to `docs/plans/router/done/high_nested_node_configs.md`.

- [PROCESS] 2026-05-14: **Mutation testing: mutmut → pytest-gremlins.** mutmut v3 fundamentally incompatible with PEP 420 namespace packages — it copies source to `mutants/` but editable installs (`.pth` files) always resolve original source. 0% kill rate across all services. `pytest-gremlins` uses mutation switching (instruments code in-place, toggles via env var), works natively with namespace packages. Config: `pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 --gremlin-batch --gremlin-executor=fork`. Results: Shield 100% (586 mutants, 2min cold / 8s cached), Worker 99% (138 mutants, 46s). Added as pre-push hook via `scripts/gremlins-changed.sh` — only tests changed services. irradiate (Rust) also failed due to trampoline mechanism incompatibility with namespace packages.

- [PROCESS] 2026-05-14: Router PII + View trace alignment
  - `secure_node` provenance uses `privacy:pii_applied`; `_build_security_flags` and View `detail.py` now treat `privacy:pii_*` like `pii:*` for `pii_masking_enabled`.
  - `PiiSession.reveal_dict` walks dict/list/`BaseMessage` without JSON round-trip (preserves LangChain message types after deanonymize).
  - `PiiSession.hide_messages` masks OpenAI-style `{"role":"user","content":...}` dicts.
  - Ephemeral PII key TTL comes from `RouterConfig.privacy.pii_encryption_ttl_seconds` (default 60s, env `CU_ROUTER_PII_ENCRYPTION_TTL_SEC`).
  - Graph Journey masking chip uses `trace.pii_masking_enabled`, not `trace.shield_enabled`.

- [ARCH] 2026-05-14: Router cortex `NodeConfig` is a single Pydantic model (`compiler/node_config.py`, `extra="forbid"`). LLM vendor keys live in `provider_config`; tool keys in `tool_config`. `CompilerNodeSpec["config"]` / manifest wire shape is `dict[str, object]` from `NodeConfig.as_manifest_dict()` (empty nested bags omitted). **Two layers, different rules:** per-node `node_spec["config"]` is validated strictly via `NodeConfig` — unknown keys are author errors. Graph-wide manifest `config` is intentionally a free-form blob (graph-only keys: `{node}_prompt`, `visualizer_*`, tool-binding maps, …); only the subset that matches `NodeConfig` fields is merged as node defaults, the rest is consumed by executors directly from `ProjectManifest`. No `node_defaults` wrapper, no error on mixed keys. Removed `validated_node_config.py` / `ResolvedNodeConfig` / `finalize_node_config`.

- [SECURITY] 2026-05-14: Privacy module moved into Router under the ``privacy:*`` permission namespace (``privacy:anonymize``/``deanonymize``/``check_pii``/``audit``). The old ``zero`` service namespace is removed from active manifest/service/permission paths. `secure_node` requests `privacy:*`; `mint_client_token` must mint `Permissions.PRIVACY_ALL`; Shield project auto-provision / project-policy derivation must grant `privacy:*` with router permissions. Otherwise Shield can issue a session token that later fails Router attenuation with "requested permissions exceed parent scope".

- [PROCESS] 2026-05-14: `cli/validate.py` must surface missing service URLs as a **warning**, not a fatal. Manifest validation is offline (schema/secrets/artifacts) and runs on hosts that aren't expected to know runtime gRPC endpoints. Bug was: `validate_service_urls` raised `ConfigurationError`, but caller only caught `ValueError`, so the "WARNING" branch never ran.

- [PROCESS] 2026-05-14: Added router plan `docs/plans/router/high_router_graph_native_telemetry.md` (graph-native telemetry + `_token_usage` contract) as the observability slice alongside `docs/plans/router/high_drop_langchain.md`.

- [PROCESS] 2026-05-14: **Don't reach for "stricter" Pydantic when the layer is intentionally a free-form blob.** Trying to validate the router graph-wide `config` (which YAML authors fill with prompts/visualizer payloads alongside node defaults) as `NodeConfig(extra="forbid")` broke working manifests at `RegisterManifest`. Pulling those keys into a new `node_defaults` wrapper invented a fake nesting and surface area. Correct shape: keep the blob shape; only merge fields that match `NodeConfig` from it; everything else is the graph's business. Lesson: choose the boundary that already matches manifests, not the one that pleases the type checker.
