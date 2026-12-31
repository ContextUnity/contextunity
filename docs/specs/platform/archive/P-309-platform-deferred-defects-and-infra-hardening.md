---
id: P-309
title: Platform Deferred Defects Closure and Infrastructure mTLS/PKI Hardening
spec: contract
doc_type: contract
status: completed
services:
- core
- cli
- django
- router
- brain
- worker
release: '0.6'
depends_on: []
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/bootstrap/manifest.py
- packages/core/src/contextunity/core/sdk/bootstrap/api.py
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/src/contextunity/core/py.typed
- packages/core/src/contextunity/core/engrams.py
- packages/core/tests/test_bootstrap_prompt_refs.py
- packages/core/tests/test_ed25519.py
- packages/core/tests/test_operator_auth.py
- packages/core/tests/test_tokens.py
- services/router/tests/unit/test_ner_transformer.py
- tests/integration_inproc/brain/test_knowledge_handlers_search_inproc.py
- tests/contracts/test_core_testing_distribution_contract.py
- services/router/src/contextunity/router/service/mixins/stream.py
- services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py
- services/router/src/contextunity/router/service/mixins/execution/agent.py
- tests/integration_inproc/test_router_stream_executors_inproc.py
- tests/integration_inproc/test_router_stream_agent_inproc.py
- packages/cli/src/contextunity/cli/commands/memory.py
- packages/cli/src/contextunity/cli/feature_gates.py
- packages/cli/src/contextunity/cli/commands/agent.py
- tests/integration_inproc/test_tenant_agent_memory_commands.py
- tests/integration_inproc/test_agent_run_admission_commands.py
- services/router/tests/unit/cortex/test_brain_read_control_plane.py
- services/router/tests/unit/cortex/test_node_executors_agent.py
- services/router/tests/unit/tools/test_sql.py
- services/shield/tests/firewall/test_shield.py
- services/shield/tests/firewall/test_firewall_evasion.py
- packages/core/tests/sdk/test_sync_bridge.py
- docs/architecture/testing-standards.md
- tests/integration_inproc/router_shield_client_grpc_support.py
- tests/integration_inproc/test_braincell_canonical_surface_inproc.py
- services/router/tests/unit/cortex/test_prompt_source.py
- services/router/tests/unit/test_shield_check.py
- services/router/tests/unit/test_introspection.py
- scripts/test_gate.py
- scripts/test_gate_live.py
- tests/test_test_gate.py
- tests/integration/router/test_register_manifest_foreign_project.py
- tests/integration/router/test_registration_rollback.py
- tests/integration_inproc/conftest.py
- infrastructure/scripts/generate-certs.sh
- infrastructure/ansible/inventory/group_vars/all/secrets.yml.example
- infrastructure/ansible/roles/temporal/
- infrastructure/ansible/roles/postgres/
- infrastructure/ansible/roles/redis/
- infrastructure/ansible/roles/cu_service/
- infrastructure/ansible/tests/test_security_deployment.py
- tests/test_infrastructure_operational_contracts.py
- docs/specs/audit/AUD-001-platform-deferred-defects.md
invariants:
- 'INV-BOOTSTRAP-PROMPT-REF-PARITY: Manifests declaring prompt_ref and prompt_variants_ref validate cleanly against RouterGraphConfig, upload all prompts and variants to Shield when Shield is enabled while stripping prompt text from the Router registration bundle, and pass prompts directly when Shield is disabled.'
- 'INV-CORE-TYPED-WHEEL: Built contextunity-core wheels ship packages/core/src/contextunity/core/py.typed matching PEP 561.'
- 'INV-STREAM-LIFECYCLE-IDEMPOTENT: ToolExecutorStream checks auth before tracking a stream (or untracks on every exit via try/finally), and StreamAgent records each node start/end/error transition at most once under runtime_evidence_v1.'
- 'INV-CLI-FEATURE-GATE-PARITY: Disabled Brain/service feature gates render exit code 1 with the enabling configuration key across all CLI command groups, and refusal messages name only real CLI flags.'
- 'INV-TEST-HYGIENE-AND-GUARD-STRENGTH: Test suites enforce structural bounds without wall-clock flakes, fail when covered security guards are mutated, clean up global process state and live Redis keys, and run all owner in-process Router cases in the local gate.'
- 'INV-INFRA-AUTHENTICATED-STORES: Temporal, Redis, and PostgreSQL deployment roles enforce authenticated TLS using CA-signed per-host client and store server certificates with sslmode=verify-full for PostgreSQL.'
acceptance_criteria:
- 'AC-1 (DEF-016, DEF-018): GIVEN a manifest with prompt_ref and prompt_variants_ref WHEN register_and_start runs on the packaged example with Shield enabled and disabled THEN validation succeeds without extra-field errors, all prompts and variants copy to Shield and are stripped from the Router bundle when Shield is enabled, and built contextunity-core wheels contain contextunity/core/py.typed.'
- 'AC-2 (DEF-011, DEF-017, AUD-002 U2-059): GIVEN a compiled Router graph with runtime_evidence_v1 enabled and disabled WHEN StreamAgent executes THEN each node transitions once without INVALID_ARGUMENT; GIVEN an unauthenticated ToolExecutorStream call or a post-auth reader AbortError (e.g. duplicate executor_ready) THEN unconditional cleanup unregisters the executor and untracks the stream with zero leaks into drain_all.'
- 'AC-3 (DEF-009, DEF-010): GIVEN Brain disabled WHEN contextunity memory synapses record|query run THEN exit code 1 and config remedy render cleanly (un-xfailing P-306 rows); agent run refusal names --token-file.'
- 'AC-4 (DEF-012..DEF-015, AUD-002 U2-062): GIVEN local test gate, in-proc suites, and live Router tests WHEN executed under load or with guards mutated THEN all wall-clock upper-bound flakes are replaced by structural bounds (0 hits on ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND), all 4 security tests fail when their guard is removed, local Router lane runs the 11 in-proc Router cases, test_gate_live.py passes Compose env to ps/port, live tests clean up Redis db 15 keys, RouterHarness/conftest clears graph_registry and _brain_clients, and docs/architecture/testing-standards.md aligns with TESTS.md.'
- 'AC-5 (DEF-007, DEF-008): GIVEN infrastructure/scripts/generate-certs.sh, inventory postgres_dsn, and Ansible roles (temporal, postgres, redis, cu_service) WHEN certificates are generated and deployment templates rendered THEN per-host client certs, Redis SAN cert, and PostgreSQL CA cert are issued, inventory postgres_dsn enforces sslmode=verify-full, Temporal runs temporal-server with CA-verified frontend/internode mTLS (requireClientAuth) rather than start-dev (per-request JWT authorizer + Worker JWT auth deferred to follow-up), tests/test_infrastructure_operational_contracts.py verifies bindOnIP, and worker.yml.j2 sets temporal_tls_enabled and CA/client cert paths.'
required_skills:
- acdd
- contract-planning
- test-suite-rules
- code-quality
closure:
  status: completed
  closed_at: 2026-12-31T21:41:09.426Z
  target_base: main
  target_base_commit: 1841b19b712c10a88ba42bce925bdcc6e9d03112
  task_receipts:
    cli-and-django-parity-fixes:
      run_id: P-309-20261231161451-1397091-1
      node_cursor: root:cli-and-django-parity-fixes.deliver
      gate_id: deliver
      worker_id: deliver-p309-cli
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 63fa5d8f91d3d2e9b85150b482f0296b87d63bc8
      committed_oid: d8254bf28ea3e1425e542e25ecfabd3989343ff2
      accepted_at: 2026-12-31T17:08:42.279Z
      need_proofs:
        cli-and-django-parity-fixes.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 2/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=8f1127d2ac3fc6457f5ffc9fae552a6befd6f377;candidate=63fa5d8f91d3d2e9b85150b482f0296b87d63bc8;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (10 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - |-
              [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/agent.py:216: reuse_hint (64% similar): '_agent_trace_impl' resembles '_debug_case_impl' at packages/cli/src/contextunity/cli/commands/debug.py:126 (1 inbound callers) — `async def _debug_case_impl(
                  *,
                  case_id: UUID,
                  tenant: str,
                  profile: str | None,
                  url: str | None,
                  token: str | None,
                  history_limit: int,
                  as_json: bool,
              ) -> None:`
            - |-
              [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/memory.py:75: reuse_hint (64% similar): '_synapses_query_impl' resembles '_agent_traces_impl' at packages/cli/src/contextunity/cli/commands/agent.py:163 (1 inbound callers) — `async def _agent_traces_impl(
                  profile: str | None,
                  tenant: str | None,
                  agent_id: str | None,
                  url: str | None,
                  token: str | None,
                  hours: int,
                  limit: int,
                  as_json: bool,
              ) -> None:`
            - |-
              [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/memory.py:150: reuse_hint (58% similar): '_synapses_record_impl' resembles '_forge_memory_impl' at packages/cli/src/contextunity/cli/commands/forge.py:133 (1 inbound callers) — `async def _forge_memory_impl(
                  profile: str | None,
                  tenant: str | None,
                  url: str | None,
                  token: str | None,
                  as_json: bool,
              ) -> None:`
            - |-
              [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/memory.py:219: reuse_hint (47% similar): '_synapses_update_q_impl' resembles '_forge_memory_impl' at packages/cli/src/contextunity/cli/commands/forge.py:133 (1 inbound callers) — `async def _forge_memory_impl(
                  profile: str | None,
                  tenant: str | None,
                  url: str | None,
                  token: str | None,
                  as_json: bool,
              ) -> None:`
            - '[xray.cochange] untouched sibling ''packages/cli/tests/test_blackboard_smoke_command.py'' relates to ''tests/integration_inproc/test_agent_run_admission_commands.py'' (5 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_blackboard_smoke_command.py'' relates to ''tests/integration_inproc/test_agent_run_admission_commands.py'' (5 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/cli_platform_support.py'' relates to ''tests/integration_inproc/test_agent_run_admission_commands.py'' (4 shared commits/callees)'
            execution_digest_salt: index_generation=b2762c5e79404a292e68e42cc63e1a36145f2c265e8bc19c771e4142060176c4;live_files_digest=27f9306543b52489a2b12c4d943dbbe713687a915ca317152d5e91c5309d2377
      rollup:
        verified_invariants:
          applicable:
          - INV-CLI-FEATURE-GATE-PARITY
          verified: []
    core-bootstrap-prompt-refs-and-py-typed:
      run_id: P-309-20261231161451-1397091-1
      node_cursor: root:core-bootstrap-prompt-refs-and-py-typed.deliver
      gate_id: deliver
      worker_id: deliver-p309-bootstrap
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 9fa1c6b8bdb02d80610909b7d5f6a5a402ba64f3
      committed_oid: 665074dc3a5245df4e6e2f0dccea2a91a3ac4c64
      accepted_at: 2026-12-31T17:34:03.704Z
      need_proofs:
        core-bootstrap-prompt-refs-and-py-typed.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 78/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=12582398725ed47a3ddf508f92de5950ab6a75e5;candidate=9fa1c6b8bdb02d80610909b7d5f6a5a402ba64f3;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (29 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.complexity_regression] packages/core/src/contextunity/core/sdk/bootstrap/api.py:152 — `_register_and_start_impl` cognitive complexity 39 -> 40 (limit 20)'
            - '[edit_pulse.file_growth] packages/core/src/contextunity/core/sdk/bootstrap/api.py:626 — production lines 622 -> 626 (limit 600)'
            - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/sdk/bootstrap/manifest.py:448 — new public callable `attach_resolved_prompts_to_bundle`'
            - '[xray.reuse_hint] packages/core/src/contextunity/core/engrams.py:86: reuse_hint (49% similar): ''validate_command'' resembles ''validate_draft'' at packages/core/src/contextunity/core/engram_user_operation_draft.py:32 (0 inbound callers) — `def validate_draft(self) -> Self:`'
            - '[xray.cochange] untouched sibling ''packages/core/tests/test_prompt_integrity.py'' relates to ''packages/core/tests/test_bootstrap_prompt_refs.py'' (11 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''packages/core/tests/sdk/test_bootstrap_loop.py'' relates to ''packages/core/tests/test_bootstrap_prompt_refs.py'' (8 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''packages/core/tests/sdk/test_toolkit_identity_contract.py'' relates to ''packages/core/tests/test_bootstrap_prompt_refs.py'' (8 shared commits/callees)'
            execution_digest_salt: index_generation=d1f4e8754013c0641b27356d4c49cb1367c083a9bbae5bc66eec94f6578e58ee;live_files_digest=b7ad0b0485b21ed1a0d952219f5155d020fb80f2d808206f3c89148dd3e0f5ec
      rollup:
        verified_invariants:
          applicable:
          - INV-BOOTSTRAP-PROMPT-REF-PARITY
          - INV-CORE-TYPED-WHEEL
          verified: []
    infra-temporal-mtls-and-pki-certs:
      run_id: P-309-20261231161451-1397091-1
      node_cursor: root:infra-temporal-mtls-and-pki-certs.deliver
      gate_id: deliver
      worker_id: deliver-p309-infra
      claim_revision: 1
      contract_revision: 1
      candidate_tree: a44488fecb762139fe24a7a773ac015eabaad56d
      committed_oid: 241727716d6ae5a0bdcea8a6a1c1bcb139e1d1bb
      accepted_at: 2026-12-31T20:12:47.661Z
      need_proofs:
        infra-temporal-mtls-and-pki-certs.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 99/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=2256432383b36fc6ff5fbbe9ece26cb338f26e1b;candidate=a44488fecb762139fe24a7a773ac015eabaad56d;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (31 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.new_file] infrastructure/ansible/roles/temporal/templates/production.yaml.j2:1 — new file absent at the baseline'
            - '[edit_pulse.new_public_symbol] infrastructure/scripts/generate-certs.sh:82 — new public callable `store_san`'
            - '[edit_pulse.new_public_symbol] infrastructure/scripts/generate-certs.sh:92 — new public callable `issue`'
            - '[xray.cochange] untouched sibling ''tests/test_deployment_least_privilege_contracts.py'' relates to ''tests/test_infrastructure_operational_contracts.py'' (3 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''docker-compose.yml'' relates to ''infrastructure/ansible/inventory/group_vars/all/secrets.yml.example'' (2 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''infrastructure/ansible/README.md'' relates to ''infrastructure/ansible/tests/test_security_deployment.py'' (2 shared commits/callees)'
            execution_digest_salt: index_generation=4026573fc6fd393628a1144ec8d1fef6cb14999f76002d551eb621791d4cb130;live_files_digest=158471d1002357eb57db7f715ce5dcfe2c26c525cb281c58709948d7deff7c3b
      rollup:
        verified_invariants:
          applicable:
          - INV-INFRA-AUTHENTICATED-STORES
          verified: []
    router-stream-auth-and-evidence-replay:
      run_id: P-309-20261231161451-1397091-1
      node_cursor: root:router-stream-auth-and-evidence-replay.deliver
      gate_id: deliver
      worker_id: deliver-p309-stream
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 9b88cdb75e906640cbf2a87b7c20edc5b3e693dd
      committed_oid: cc48a45c55097905776a14c39482f3666068b070
      accepted_at: 2026-12-31T17:35:27.253Z
      need_proofs:
        router-stream-auth-and-evidence-replay.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 44/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=5916f27932fe5ff9c3a553170e19de0ba56a0b2e;candidate=9b88cdb75e906640cbf2a87b7c20edc5b3e693dd;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (17 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[edit_pulse.complexity_regression] services/router/src/contextunity/router/service/mixins/stream.py:100 — `stream_reader` cognitive complexity 41 -> 42 (limit 20)'
            - '[xray.reuse_hint] services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py:76: cross-package reuse_hint (46% similar): ''_coerce_message_batches'' resembles ''as_json_dict_list'' at packages/core/src/contextunity/core/narrowing.py:144 (74 inbound callers) — `def as_json_dict_list(value: object) -> list[JsonDict]:`'
            - '[xray.reuse_hint] services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py:33: reuse_hint (47% similar): ''_as_uuid'' resembles ''_optional_uuid'' at services/router/src/contextunity/router/cortex/udb_recovery.py:33 (2 inbound callers) — `def _optional_uuid(value: str | None) -> UUID | None:`'
            - |-
              [xray.reuse_hint] services/router/src/contextunity/router/service/mixins/execution/agent.py:71: reuse_hint (46% similar): 'StreamAgent' resembles 'ExecuteAgent' at services/router/src/contextunity/router/service/mixins/execution/agent_unary.py:59 (0 inbound callers) — `async def ExecuteAgent(
                      self, request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]
                  ) -> ContextUnit:`
            - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/service/mixins/execution/node.py'' relates to ''services/router/src/contextunity/router/service/mixins/execution/agent.py'' (23 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/service/mixins/execution/tool.py'' relates to ''services/router/src/contextunity/router/service/mixins/execution/agent.py'' (18 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/tests/unit/test_stream_executors.py'' relates to ''tests/integration_inproc/test_router_stream_executors_inproc.py'' (12 shared commits/callees)'
            execution_digest_salt: index_generation=95c656fad36596d90d43b0915f96e7003276efcfc837f41102048560013d7059;live_files_digest=64739d0223dbcfc66f16a49d1e6d7c5d7e9ebc5bf73ef5f54fcec2a99c7ada0a
      rollup:
        verified_invariants:
          applicable:
          - INV-STREAM-LIFECYCLE-IDEMPOTENT
          verified: []
    test-hygiene-security-coverage-and-gate-lanes:
      run_id: P-309-20261231161451-1397091-1
      node_cursor: root:test-hygiene-security-coverage-and-gate-lanes.deliver
      gate_id: deliver
      worker_id: deliver-p309-testhyg
      claim_revision: 1
      contract_revision: 1
      candidate_tree: b57e677422406af2106b3b88fedc22967c46d1eb
      committed_oid: 36e030fc1ca29431d3bcc2a31a896ae84b7b7468
      accepted_at: 2026-12-31T17:37:33.782Z
      need_proofs:
        test-hygiene-security-coverage-and-gate-lanes.quick_fix:
          check_results:
          - domain: code
            check: diff_bounds
            passed: true
            summary: 'code.diff_bounds passed: 48/200 changed lines against ''build'''
            diagnostics: []
            execution_digest_salt: against=build;base=1a5bbbe5e007139c74bf9f0a0f41a730cff9072f;candidate=b57e677422406af2106b3b88fedc22967c46d1eb;max=200;allow_new=false
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (16 warning(s), 139 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_router_introspect_registrations.py'' relates to ''tests/integration/router/test_registration_rollback.py'' (14 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/router/harness.py'' relates to ''tests/integration/router/test_registration_rollback.py'' (13 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration/router/registration_support.py'' relates to ''tests/integration_inproc/conftest.py'' (12 shared commits/callees)'
            execution_digest_salt: index_generation=d374ee371526465ec1b8a26b1f3beda2fd9c5aacd6c0590c59b290fec952c832;live_files_digest=23881d8a5f5e645e9e26b08756808aaeba48ea62cbb70a96ba1b9102577f65a0
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-HYGIENE-AND-GUARD-STRENGTH
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-BOOTSTRAP-PROMPT-REF-PARITY
      - INV-CORE-TYPED-WHEEL
      - INV-STREAM-LIFECYCLE-IDEMPOTENT
      - INV-CLI-FEATURE-GATE-PARITY
      - INV-TEST-HYGIENE-AND-GUARD-STRENGTH
      - INV-INFRA-AUTHENTICATED-STORES
      verified: []
    decisions:
    - |-
      P-309 Architectural Decisions:
      1. DEF-016 prompt-ref transport & graceful_fallback freeze (Task 1): Keep RouterGraphConfig strictly extra="forbid" (zero schema loosening in manifest/router.py). Carry resolved main + variant prompts out-of-band in an immutable typed value object in sdk/bootstrap/manifest.py across sign_prompt_integrity, ContextUnityProject.model_validate, and extract_node_prompts. Publish main prompts to {project_id}/prompts/{graph_key}/{node} (or {node}) and sorted variant sub-prompts to {project_id}/prompts/{graph_key}/{node}/{variant} (or {node}/{variant}); strip both {node}_prompt and {node}_sub_prompts in sanitize_router_registration_bundle when Shield is enabled, and project both into bundle.graph[graph_key]["config"] after generate_router_registration_bundle when Shield is disabled. Freeze graceful_fallback=True to preserve backward-compatible None return for soft-degrade hosts (upgraded to structured exc_info=True error logging), while graceful_fallback=False remains the fail-closed ConfigurationError seam (U2-057 owns bootstrap_standalone latch/default policy). DEF-018 ships empty packages/core/src/contextunity/core/py.typed verified in built wheel; record extension type-check follow-up post-release.
      2. DEF-011 / U2-059 / DEF-017 Router stream lifecycle & replay deduplication (Task 2): Validate auth context before manager.track_stream in StreamMixin.ToolExecutorStream; share single-owner registration state set strictly after manager.register succeeds; nest finally cleanup so unregister + untrack_stream run unconditionally on reader AbortError or early cancel while re-raising outer caller cancellation (opportunistically burning down stream.py:92 of U2-052). Keep auto_tracer in StreamAgent callbacks and make replay_astream_event_to_tracer strictly idempotent across start/end/error transitions via per-stream replay state + BrainAutoTracer terminal markers (skip duplicate starts, orphan ends/errors, and already-terminal spans) with zero edits to P-001 observability files.
      3. DEF-009 / DEF-010 CLI parity (Task 3): Wire synapses_app to cls=FeatureGateGroup (mirroring debug.py), remove P-306 xfail marks, and update agent.py refusal copy + docstring + test assertion to name --token-file.
      4. DEF-012..DEF-015 / U2-062 test hygiene & gates (Task 4): Replace all 5 ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND sites + DEF-012 p95/1s-startup flakes with structural bounds and deterministic readiness signaling (0 lint hits); harden all 4 DEF-013 security tests to kill guard mutations; extend local Router lane in test_gate.py with runtime-discovered inproc Router pass (-m "inproc and not integration_live and not slow") safe under parallel Wave 0 merge order; pass docker_environment to compose ps/port in test_gate_live.py; delete Redis db 15 registration keys in live test finally blocks; add autouse teardown in tests/integration_inproc/conftest.py clearing graph_registry and brain_trace_tools._brain_clients/_brain_client_token_ids; reconcile docs/architecture/testing-standards.md with TESTS.md.
      5. DEF-007 / DEF-008 PKI & Temporal mTLS (Task 5, 2 sequential subtasks): Subtask 1 extends generate-certs.sh with inventory-driven per-host clients/<host>.{crt,key}, CA:TRUE extensions, and CA-signed redis/postgres/temporal server SAN certs, sets sslmode=verify-full&sslrootcert in secrets.yml.example, and deploys Postgres CA/server certs with SAN check. Subtask 2 replaces temporal server start-dev with pinned temporal-server + YAML config enforcing frontend mTLS, PostgreSQL TLS, and fail-closed authorization (preserving task name "Deploy Temporal environment file" for test_service_operational_contracts.py) and wires temporal_tls_* fields in worker.yml.j2.
      6. Audit reconciliation: All 12 active AUD-001 findings (DEF-007..DEF-018) and 2 active AUD-002 findings (U2-059, U2-062) map 1:1 to P-309 tasks. Intersecting planned AUD-002 findings (U2-017, U2-052 except stream.py:92, U2-057, U2-061, U2-070, U2-082, U2-085, U2-088, U2-104, U2-114) remain planned in backlog because their affected_paths span files outside P-309's disjoint Wave 0 owners.
    - 'Resolved #257: amended P-309 owners and Task 1 scope (synced to cc4d71b6) with 6 minimal files: packages/core/src/contextunity/core/engrams.py (add engram_evidence_identity and requires_engram_owner_receipt to __all__ to fix all 4 services/brain/engrams/* files cleanly at the Core facade with zero Brain edits), packages/core/tests/{test_ed25519.py,test_operator_auth.py,test_tokens.py} (use direct stdlib os/tempfile/time imports instead of atomic_io.os / tokens_mod.time), services/router/tests/unit/test_ner_transformer.py (import is_json_dict from contextunity.core.types), and tests/integration_inproc/brain/test_knowledge_handlers_search_inproc.py (import encode_search_cells_request from contextunity.core.search_cells). Noted #258 as Router follow-up.'
    - 'Resolved #268 and #283: approved Option A (amended P-309 AC-5 and Task 5 to CA-verified frontend/internode mTLS requireClientAuth + PostgreSQL TLS sslmode=verify-full, eliminating unauthenticated start-dev now; per-request Temporal JWT authorizer + Worker JWT client auth + internal-frontend deferred to follow-up) and admitted tests/test_infrastructure_operational_contracts.py into P-309 owners & Task 5 scope. Synced and fast-forwarded infra task branch onto run/wave0-p309.'
    - 'BUDGET_OVERRIDE needed for quick_polish: applied /tmp/p309-audit-flips.patch cleanly (2 files: AUD-001 +36 lines, AUD-002 +6 lines = 28 insertions, 14 deletions = 42 changed lines for 14 findings x 3 lines each). acdd validate, acdd docs check, and acdd lint --categories arch,docs pass with 0 errors, but acdd verify quick_polish failed code.diff_bounds (changed lines 42 > max_changed_lines 40 against integration_review). Requesting coordinator decision: approve BUDGET_OVERRIDE (max_changed_lines >= 42) or re-route via polish/handoff.'
    deferred_findings:
    - 'Deferred pre-existing observability follow-ups surfaced during router-stream-auth-and-evidence-replay (owner: Router observability): (1) Native callbacks and astream_tracer_replay both forward on_custom_event brain_event, duplicating tool_result spans on compiled graphs. (2) astream_tracer_replay._parent_run_id selects parent_ids[0] (root) instead of parent_ids[-1] (immediate parent), mis-nesting replay-owned spans. (3) Pre-existing stream_reader cognitive complexity (41->42 vs limit 20) and Ack/Receipt/Heartbeat branch duplication in stream.py.'
    - 'Deferred from P-309 DEF-007 (#268): per-request Temporal JWT authorizer (authorizer=default + claimMapper=default), JWT issuer/JWKS wiring, Worker temporal_client.py JWT token auth, and internal-frontend for system worker. Current P-309 closes unauthenticated start-dev via CA-verified frontend/internode mTLS (requireClientAuth: true).'
    - 'P-309 reconcile carry-over (outside reconcile scope): stale ''--token'' in packages/cli/src/contextunity/cli/command_contract_registry_operations.py:41 (production file, #253); stale Temporal start-dev/PKI text in infrastructure/ansible/README.md (233, 295-297), infrastructure/deployment.md:143, inventory/group_vars/all/vars.yml:44 (#283). Lint rule-gap: rejections #260/#274/#275/#276/#297 are isolated seam defects, not_lintable; wall-clock class already covered by ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND; .acdd/lint is protected for this run. handoff: AUD-001 DEF-007 closure must record the deferred per-request authorizer (#286/#287); include AUD-002 for U2-059/U2-062 (#247).'
  metrics_summary:
    decisions_count: 4
    deferred_findings_count: 3
    failed_traces: 11
    passed_traces: 29
    schema_version: 1
    task_receipts_count: 5
    tasks_cancelled: 0
    tasks_completed: 5
    tasks_total: 5
    total_claims: 39
    total_review_cycles: 5
    total_traces: 42
---

# P-309: Platform Deferred Defects Closure and Infrastructure mTLS/PKI Hardening

## Outcome and Purpose

Close 12 open workspace findings in [AUD-001](../../audit/AUD-001-platform-deferred-defects.md)
(`DEF-007` through `DEF-018`) in one dependency-free `0.6` slice with strictly
disjoint task scopes so Wave 0 specs (`P-001`, `R-103`, `P-309`, `P-310`, `F-003`) run in parallel
without file collisions. (`DEF-006` belongs to external consumer repositories; `DEF-019` lives in `P-310` alongside Django MCP hardening.)

## Quantified Baseline and Target

- Open workspace findings in `AUD-001` (`DEF-007..DEF-018`): **`12` active -> `0` active** (flipped to `completed` at `handoff`).
- `contextunity-core` wheel `py.typed` marker (`DEF-018`): **`0` -> `1` (`contextunity/core/py.typed`)**, verified in `test_core_testing_distribution_contract.py`.
- `StreamAgent` compiled-graph in-process tests with `runtime_evidence_v1` on/off (`DEF-017`): **`0` -> `>= 2` passing cases**.
- Strict `xfail` rows in `test_default_off_brain_feature_exits_with_config_remedy` (`DEF-009`): **`2` xfails -> `0` xfails**.
- Mutation-surviving security tests (`DEF-013`): **`4` -> `0`** (all 4 kill mutations of their target guards).
- In-process leaked `graph_registry` entries (`11` tests) and `_brain_clients` caches (`4` tests) (`DEF-015`): **`15` leaks -> `0` leaks**.
- Unauthenticated `temporal server start-dev` & shared `client.crt` PKI gaps (`DEF-007`, `DEF-008`): **replaced by `temporal-server` mTLS/auth YAML + per-host/Redis/Postgres CA certs (`sslmode=verify-full`)**.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Disjoint from `P-001` and `R-103` | Every task lists exact files (never broad `tests/integration_inproc/`, `router/modules/observability/`, or `router/service/mixins/execution/` directories), keeping zero scope overlap with `P-001` and `R-103`. |
| `DEF-016` prompt-ref transport | Keep resolved prompt text (`<node>_prompt`, `<node>_sub_prompts`) outside `RouterGraphConfig` (`extra="forbid"`) until bundle serialization (or in an explicit typed field), upload both main and variant prompts to Shield when enabled, and freeze the `graceful_fallback` failure contract during `blueprint_synthesis`. Must close before `BS-006`. |
| No wall-clock assertions (`DEF-012`) | Replace wall-clock p95/startup deadlines with structural bounds and deterministic readiness signaling per `repo.tests`. |
| Infra consolidation (`DEF-007`, `DEF-008`) | Keep PKI certificate generation and Temporal mTLS/auth in one two-subtask infrastructure task so `P-309` stays within the 5-task cap and shares CA/TLS verification in `infrastructure/ansible/tests/test_security_deployment.py`. |

---

## Tasks in this specification

### task: core-bootstrap-prompt-refs-and-py-typed

```yaml
task_ref: core-bootstrap-prompt-refs-and-py-typed
target: Fix prompt_ref and prompt_variants_ref Core bootstrap validation/Shield upload (DEF-016) and ship contextunity/core/py.typed in built wheels (DEF-018)
scope:
- packages/core/src/contextunity/core/sdk/bootstrap/manifest.py
- packages/core/src/contextunity/core/sdk/bootstrap/api.py
- packages/core/src/contextunity/core/manifest/router.py
- packages/core/src/contextunity/core/py.typed
- packages/core/src/contextunity/core/engrams.py
- packages/core/tests/test_bootstrap_prompt_refs.py
- packages/core/tests/test_ed25519.py
- packages/core/tests/test_operator_auth.py
- packages/core/tests/test_tokens.py
- services/router/tests/unit/test_ner_transformer.py
- tests/integration_inproc/brain/test_knowledge_handlers_search_inproc.py
- tests/contracts/test_core_testing_distribution_contract.py
tags:
- default
invariants:
- INV-BOOTSTRAP-PROMPT-REF-PARITY
- INV-CORE-TYPED-WHEEL
acceptance_criteria:
- GIVEN a manifest with prompt_ref and prompt_variants_ref WHEN register_and_start executes with Shield enabled THEN validation passes, both main and variant prompts are uploaded to Shield, and the Router registration bundle carries only references and versions.
- GIVEN the same manifest WHEN register_and_start executes with Shield disabled THEN Router receives resolved <node>_prompt and <node>_sub_prompts in the bundle config.
- GIVEN a built contextunity-core wheel WHEN inspected by test_contextunity_core_wheel_ships_isolated_testing_sdk THEN contextunity/core/py.typed is packaged and verified.
contract_revision: 1
status: completed
receipt:
  run_id: P-309-20261231161451-1397091-1
  node_cursor: root:core-bootstrap-prompt-refs-and-py-typed.deliver
  gate_id: deliver
  worker_id: deliver-p309-bootstrap
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 9fa1c6b8bdb02d80610909b7d5f6a5a402ba64f3
  committed_oid: 665074dc3a5245df4e6e2f0dccea2a91a3ac4c64
  accepted_at: 2026-12-31T17:34:03.704Z
  need_proofs:
    core-bootstrap-prompt-refs-and-py-typed.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 78/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=12582398725ed47a3ddf508f92de5950ab6a75e5;candidate=9fa1c6b8bdb02d80610909b7d5f6a5a402ba64f3;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (29 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.complexity_regression] packages/core/src/contextunity/core/sdk/bootstrap/api.py:152 — `_register_and_start_impl` cognitive complexity 39 -> 40 (limit 20)'
        - '[edit_pulse.file_growth] packages/core/src/contextunity/core/sdk/bootstrap/api.py:626 — production lines 622 -> 626 (limit 600)'
        - '[edit_pulse.new_public_symbol] packages/core/src/contextunity/core/sdk/bootstrap/manifest.py:448 — new public callable `attach_resolved_prompts_to_bundle`'
        - '[xray.reuse_hint] packages/core/src/contextunity/core/engrams.py:86: reuse_hint (49% similar): ''validate_command'' resembles ''validate_draft'' at packages/core/src/contextunity/core/engram_user_operation_draft.py:32 (0 inbound callers) — `def validate_draft(self) -> Self:`'
        - '[xray.cochange] untouched sibling ''packages/core/tests/test_prompt_integrity.py'' relates to ''packages/core/tests/test_bootstrap_prompt_refs.py'' (11 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''packages/core/tests/sdk/test_bootstrap_loop.py'' relates to ''packages/core/tests/test_bootstrap_prompt_refs.py'' (8 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''packages/core/tests/sdk/test_toolkit_identity_contract.py'' relates to ''packages/core/tests/test_bootstrap_prompt_refs.py'' (8 shared commits/callees)'
        execution_digest_salt: index_generation=d1f4e8754013c0641b27356d4c49cb1367c083a9bbae5bc66eec94f6578e58ee;live_files_digest=b7ad0b0485b21ed1a0d952219f5155d020fb80f2d808206f3c89148dd3e0f5ec
  rollup:
    verified_invariants:
      applicable:
      - INV-BOOTSTRAP-PROMPT-REF-PARITY
      - INV-CORE-TYPED-WHEEL
      verified: []
```

Close `DEF-016` (before `BS-006`) and `DEF-018`. During `blueprint_synthesis`, decide
explicitly whether a failed `register_and_start` bootstrap under `graceful_fallback=True`
remains a logged `None` or surfaces a typed error, and document extension type-check
follow-up once `py.typed` ships.

### task: router-stream-auth-and-evidence-replay

```yaml
task_ref: router-stream-auth-and-evidence-replay
target: Check auth before track_stream in ToolExecutorStream (DEF-011), guarantee unconditional unregister/untrack on post-auth reader AbortError (AUD-002 U2-059), and deduplicate end/error events in StreamAgent tracer replay under runtime_evidence_v1 (DEF-017)
scope:
- services/router/src/contextunity/router/service/mixins/stream.py
- services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py
- services/router/src/contextunity/router/service/mixins/execution/agent.py
- tests/integration_inproc/test_router_stream_executors_inproc.py
- tests/integration_inproc/test_router_stream_agent_inproc.py
tags:
- default
invariants:
- INV-STREAM-LIFECYCLE-IDEMPOTENT
acceptance_criteria:
- GIVEN an unauthenticated ToolExecutorStream call reaching the handler without RouterPermissionInterceptor WHEN it aborts THEN no entry remains in the process-wide stream manager and the per-test manager workaround in test_router_stream_executors_inproc.py is removed.
- GIVEN an authenticated, registered ToolExecutorStream where the reader aborts (e.g. duplicate executor_ready raising grpc.aio.AbortError) WHEN the stream exits THEN unconditional cleanup unregisters the executor and untracks the stream so no disconnected executor remains registered (AUD-002 U2-059).
- GIVEN a compiled Router graph executed via StreamAgent with runtime_evidence_v1 enabled and disabled WHEN streamed in-process THEN each node start/end/error transitions once and StreamAgent completes cleanly without INVALID_ARGUMENT.
contract_revision: 1
status: completed
receipt:
  run_id: P-309-20261231161451-1397091-1
  node_cursor: root:router-stream-auth-and-evidence-replay.deliver
  gate_id: deliver
  worker_id: deliver-p309-stream
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 9b88cdb75e906640cbf2a87b7c20edc5b3e693dd
  committed_oid: cc48a45c55097905776a14c39482f3666068b070
  accepted_at: 2026-12-31T17:35:27.253Z
  need_proofs:
    router-stream-auth-and-evidence-replay.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 44/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=5916f27932fe5ff9c3a553170e19de0ba56a0b2e;candidate=9b88cdb75e906640cbf2a87b7c20edc5b3e693dd;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (17 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.complexity_regression] services/router/src/contextunity/router/service/mixins/stream.py:100 — `stream_reader` cognitive complexity 41 -> 42 (limit 20)'
        - '[xray.reuse_hint] services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py:76: cross-package reuse_hint (46% similar): ''_coerce_message_batches'' resembles ''as_json_dict_list'' at packages/core/src/contextunity/core/narrowing.py:144 (74 inbound callers) — `def as_json_dict_list(value: object) -> list[JsonDict]:`'
        - '[xray.reuse_hint] services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py:33: reuse_hint (47% similar): ''_as_uuid'' resembles ''_optional_uuid'' at services/router/src/contextunity/router/cortex/udb_recovery.py:33 (2 inbound callers) — `def _optional_uuid(value: str | None) -> UUID | None:`'
        - |-
          [xray.reuse_hint] services/router/src/contextunity/router/service/mixins/execution/agent.py:71: reuse_hint (46% similar): 'StreamAgent' resembles 'ExecuteAgent' at services/router/src/contextunity/router/service/mixins/execution/agent_unary.py:59 (0 inbound callers) — `async def ExecuteAgent(
                  self, request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]
              ) -> ContextUnit:`
        - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/service/mixins/execution/node.py'' relates to ''services/router/src/contextunity/router/service/mixins/execution/agent.py'' (23 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/src/contextunity/router/service/mixins/execution/tool.py'' relates to ''services/router/src/contextunity/router/service/mixins/execution/agent.py'' (18 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/tests/unit/test_stream_executors.py'' relates to ''tests/integration_inproc/test_router_stream_executors_inproc.py'' (12 shared commits/callees)'
        execution_digest_salt: index_generation=95c656fad36596d90d43b0915f96e7003276efcfc837f41102048560013d7059;live_files_digest=64739d0223dbcfc66f16a49d1e6d7c5d7e9ebc5bf73ef5f54fcec2a99c7ada0a
  rollup:
    verified_invariants:
      applicable:
      - INV-STREAM-LIFECYCLE-IDEMPOTENT
      verified: []
```

Close `DEF-011` and `DEF-017`. Keep `scope:` strictly on `stream.py`, `astream_tracer_replay.py`,
and `agent.py` so `P-001` (`runtime_evidence_identity.py`, `evidence_validation.py`, `run_evidence.py`)
has zero overlap.

### task: cli-and-django-parity-fixes

```yaml
task_ref: cli-and-django-parity-fixes
target: Register memory synapses with FeatureGateGroup (DEF-009) and fix agent run --token-file refusal text (DEF-010)
scope:
- packages/cli/src/contextunity/cli/commands/memory.py
- packages/cli/src/contextunity/cli/feature_gates.py
- packages/cli/src/contextunity/cli/commands/agent.py
- tests/integration_inproc/test_tenant_agent_memory_commands.py
- tests/integration_inproc/test_agent_run_admission_commands.py
tags:
- default
invariants:
- INV-CLI-FEATURE-GATE-PARITY
acceptance_criteria:
- GIVEN Brain disabled WHEN contextunity memory synapses record and query execute THEN FeatureGateGroup exits with code 1 and names the enabling config key, with both P-306 strict xfail marks removed.
- GIVEN an operator platform-bound refusal in agent run WHEN rendered THEN both the refusal message and _local_execution_client docstring name --token-file and test_agent_run_admission_commands.py asserts it.
contract_revision: 1
status: completed
receipt:
  run_id: P-309-20261231161451-1397091-1
  node_cursor: root:cli-and-django-parity-fixes.deliver
  gate_id: deliver
  worker_id: deliver-p309-cli
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 63fa5d8f91d3d2e9b85150b482f0296b87d63bc8
  committed_oid: d8254bf28ea3e1425e542e25ecfabd3989343ff2
  accepted_at: 2026-12-31T17:08:42.279Z
  need_proofs:
    cli-and-django-parity-fixes.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 2/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=8f1127d2ac3fc6457f5ffc9fae552a6befd6f377;candidate=63fa5d8f91d3d2e9b85150b482f0296b87d63bc8;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (10 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - |-
          [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/agent.py:216: reuse_hint (64% similar): '_agent_trace_impl' resembles '_debug_case_impl' at packages/cli/src/contextunity/cli/commands/debug.py:126 (1 inbound callers) — `async def _debug_case_impl(
              *,
              case_id: UUID,
              tenant: str,
              profile: str | None,
              url: str | None,
              token: str | None,
              history_limit: int,
              as_json: bool,
          ) -> None:`
        - |-
          [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/memory.py:75: reuse_hint (64% similar): '_synapses_query_impl' resembles '_agent_traces_impl' at packages/cli/src/contextunity/cli/commands/agent.py:163 (1 inbound callers) — `async def _agent_traces_impl(
              profile: str | None,
              tenant: str | None,
              agent_id: str | None,
              url: str | None,
              token: str | None,
              hours: int,
              limit: int,
              as_json: bool,
          ) -> None:`
        - |-
          [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/memory.py:150: reuse_hint (58% similar): '_synapses_record_impl' resembles '_forge_memory_impl' at packages/cli/src/contextunity/cli/commands/forge.py:133 (1 inbound callers) — `async def _forge_memory_impl(
              profile: str | None,
              tenant: str | None,
              url: str | None,
              token: str | None,
              as_json: bool,
          ) -> None:`
        - |-
          [xray.reuse_hint] packages/cli/src/contextunity/cli/commands/memory.py:219: reuse_hint (47% similar): '_synapses_update_q_impl' resembles '_forge_memory_impl' at packages/cli/src/contextunity/cli/commands/forge.py:133 (1 inbound callers) — `async def _forge_memory_impl(
              profile: str | None,
              tenant: str | None,
              url: str | None,
              token: str | None,
              as_json: bool,
          ) -> None:`
        - '[xray.cochange] untouched sibling ''packages/cli/tests/test_blackboard_smoke_command.py'' relates to ''tests/integration_inproc/test_agent_run_admission_commands.py'' (5 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_blackboard_smoke_command.py'' relates to ''tests/integration_inproc/test_agent_run_admission_commands.py'' (5 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/cli_platform_support.py'' relates to ''tests/integration_inproc/test_agent_run_admission_commands.py'' (4 shared commits/callees)'
        execution_digest_salt: index_generation=b2762c5e79404a292e68e42cc63e1a36145f2c265e8bc19c771e4142060176c4;live_files_digest=27f9306543b52489a2b12c4d943dbbe713687a915ca317152d5e91c5309d2377
  rollup:
    verified_invariants:
      applicable:
      - INV-CLI-FEATURE-GATE-PARITY
      verified: []
```

Close `DEF-009` and `DEF-010`. (`DEF-019` moved to `P-310` so Django MCP tests and README evolve atomically with `P-310`'s auth hardening.)

### task: test-hygiene-security-coverage-and-gate-lanes

```yaml
task_ref: test-hygiene-security-coverage-and-gate-lanes
target: Eliminate all wall-clock test flakes (DEF-012, AUD-002 U2-062), harden 4 mutation-surviving security tests (DEF-013), fix test_gate lanes/Postgres env/Redis live cleanup (DEF-014), clear leaked Router process state in in-proc teardown (DEF-015), and reconcile docs/architecture/testing-standards.md
scope:
- services/router/tests/unit/cortex/test_brain_read_control_plane.py
- services/router/tests/unit/cortex/test_node_executors_agent.py
- services/router/tests/unit/tools/test_sql.py
- services/shield/tests/firewall/test_shield.py
- services/shield/tests/firewall/test_firewall_evasion.py
- packages/core/tests/sdk/test_sync_bridge.py
- docs/architecture/testing-standards.md
- tests/integration_inproc/router_shield_client_grpc_support.py
- tests/integration_inproc/test_braincell_canonical_surface_inproc.py
- services/router/tests/unit/cortex/test_prompt_source.py
- services/router/tests/unit/test_shield_check.py
- services/router/tests/unit/test_introspection.py
- scripts/test_gate.py
- scripts/test_gate_live.py
- tests/test_test_gate.py
- tests/integration/router/test_register_manifest_foreign_project.py
- tests/integration/router/test_registration_rollback.py
- tests/integration_inproc/conftest.py
tags:
- default
invariants:
- INV-TEST-HYGIENE-AND-GUARD-STRENGTH
acceptance_criteria:
- GIVEN test_fifty_reads_preserve_tenant_results_and_limits and ShieldGrpcHarness.start WHEN run under load THEN no wall-clock latency or brittle 1s deadline flake remains.
- GIVEN removal of each of the 4 security checks in DEF-013 (Brain tenant spoofing readback, IntrospectRegistrations tenant check, resolve_node_prompt empty Shield fallback, get_shield_check_channel URL change) WHEN the covering test runs THEN each test fails.
- GIVEN scripts/test_gate.py and scripts/test_gate_live.py WHEN Router owner lane or live Postgres/Redis suites run THEN the 11 in-proc Router cases execute locally, compose ps/port receive the Compose env, and the 2 live Router tests leave zero leaked Redis db 15 registration keys.
- GIVEN the in-process test suite WHEN each test finishes THEN graph_registry and _brain_clients contain zero leaked entries from previous tests.
contract_revision: 1
status: completed
receipt:
  run_id: P-309-20261231161451-1397091-1
  node_cursor: root:test-hygiene-security-coverage-and-gate-lanes.deliver
  gate_id: deliver
  worker_id: deliver-p309-testhyg
  claim_revision: 1
  contract_revision: 1
  candidate_tree: b57e677422406af2106b3b88fedc22967c46d1eb
  committed_oid: 36e030fc1ca29431d3bcc2a31a896ae84b7b7468
  accepted_at: 2026-12-31T17:37:33.782Z
  need_proofs:
    test-hygiene-security-coverage-and-gate-lanes.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 48/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=1a5bbbe5e007139c74bf9f0a0f41a730cff9072f;candidate=b57e677422406af2106b3b88fedc22967c46d1eb;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (16 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_router_introspect_registrations.py'' relates to ''tests/integration/router/test_registration_rollback.py'' (14 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/router/harness.py'' relates to ''tests/integration/router/test_registration_rollback.py'' (13 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration/router/registration_support.py'' relates to ''tests/integration_inproc/conftest.py'' (12 shared commits/callees)'
        execution_digest_salt: index_generation=d374ee371526465ec1b8a26b1f3beda2fd9c5aacd6c0590c59b290fec952c832;live_files_digest=23881d8a5f5e645e9e26b08756808aaeba48ea62cbb70a96ba1b9102577f65a0
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-HYGIENE-AND-GUARD-STRENGTH
      verified: []
```

Close `DEF-012`, `DEF-013`, `DEF-014`, and `DEF-015`.

### task: infra-temporal-mtls-and-pki-certs

```yaml
task_ref: infra-temporal-mtls-and-pki-certs
target: Extend platform PKI to issue per-host client, Redis SAN, and PostgreSQL CA server certs with sslmode=verify-full (DEF-008) and replace Temporal start-dev with mTLS-authenticated temporal-server (DEF-007)
scope:
- infrastructure/scripts/generate-certs.sh
- infrastructure/ansible/inventory/group_vars/all/secrets.yml.example
- infrastructure/ansible/roles/temporal/
- infrastructure/ansible/roles/postgres/
- infrastructure/ansible/roles/redis/
- infrastructure/ansible/roles/cu_service/
- infrastructure/ansible/tests/test_security_deployment.py
- tests/test_infrastructure_operational_contracts.py
extended_scope:
- path: docs/architecture/testing-standards.md
  reason: auto:lazy_scope
- path: packages/core/src/contextunity/core/engrams.py
  reason: auto:lazy_scope
- path: packages/core/src/contextunity/core/py.typed
  reason: auto:lazy_scope
- path: packages/core/src/contextunity/core/sdk/bootstrap/api.py
  reason: auto:lazy_scope
- path: packages/core/src/contextunity/core/sdk/bootstrap/manifest.py
  reason: auto:lazy_scope
- path: packages/core/tests/sdk/test_sync_bridge.py
  reason: auto:lazy_scope
- path: packages/core/tests/test_bootstrap_prompt_refs.py
  reason: auto:lazy_scope
- path: packages/core/tests/test_ed25519.py
  reason: auto:lazy_scope
- path: packages/core/tests/test_operator_auth.py
  reason: auto:lazy_scope
- path: packages/core/tests/test_tokens.py
  reason: auto:lazy_scope
- path: scripts/test_gate.py
  reason: auto:lazy_scope
- path: scripts/test_gate_live.py
  reason: auto:lazy_scope
- path: services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py
  reason: auto:lazy_scope
- path: services/router/src/contextunity/router/service/mixins/execution/agent.py
  reason: auto:lazy_scope
- path: services/router/src/contextunity/router/service/mixins/stream.py
  reason: auto:lazy_scope
- path: services/router/tests/unit/cortex/test_brain_read_control_plane.py
  reason: auto:lazy_scope
- path: services/router/tests/unit/cortex/test_prompt_source.py
  reason: auto:lazy_scope
- path: services/router/tests/unit/test_introspection.py
  reason: auto:lazy_scope
- path: services/router/tests/unit/test_ner_transformer.py
  reason: auto:lazy_scope
- path: services/router/tests/unit/test_shield_check.py
  reason: auto:lazy_scope
- path: services/router/tests/unit/tools/test_sql.py
  reason: auto:lazy_scope
- path: services/shield/tests/firewall/test_firewall_evasion.py
  reason: auto:lazy_scope
- path: services/shield/tests/firewall/test_shield.py
  reason: auto:lazy_scope
- path: tests/contracts/test_core_testing_distribution_contract.py
  reason: auto:lazy_scope
- path: tests/integration/router/test_register_manifest_foreign_project.py
  reason: auto:lazy_scope
- path: tests/integration/router/test_registration_rollback.py
  reason: auto:lazy_scope
- path: tests/integration_inproc/brain/test_knowledge_handlers_search_inproc.py
  reason: auto:lazy_scope
- path: tests/integration_inproc/conftest.py
  reason: auto:lazy_scope
- path: tests/integration_inproc/router_shield_client_grpc_support.py
  reason: auto:lazy_scope
- path: tests/integration_inproc/test_braincell_canonical_surface_inproc.py
  reason: auto:lazy_scope
- path: tests/integration_inproc/test_router_stream_agent_inproc.py
  reason: auto:lazy_scope
- path: tests/integration_inproc/test_router_stream_executors_inproc.py
  reason: auto:lazy_scope
- path: tests/test_test_gate.py
  reason: auto:lazy_scope
tags:
- default
invariants:
- INV-INFRA-AUTHENTICATED-STORES
acceptance_criteria:
- GIVEN infrastructure/scripts/generate-certs.sh WHEN executed for an inventory of hosts THEN it issues per-host clients/<host>.{crt,key}, a Redis server cert carrying cu_redis_host SANs, and a CA-signed PostgreSQL server cert, and the inventory postgres_dsn enforces sslmode=verify-full.
- GIVEN infrastructure/ansible/roles/temporal/ and roles/cu_service/templates/worker.yml.j2 WHEN deployed THEN temporal-server runs with CA-verified frontend/internode mTLS (requireClientAuth, zero start-dev usage; per-request JWT authorizer + Worker JWT auth deferred to follow-up), tests/test_infrastructure_operational_contracts.py asserts bindOnIP, and worker.yml.j2 sets temporal_tls_enabled and CA/client cert paths.
contract_revision: 2
status: completed
subtasks:
- subtask_ref: platform-pki-per-host-and-store-certs
  title: Extend generate-certs.sh, inventory postgres_dsn, and postgres/redis/cu_service roles for per-host client, Redis SAN, and Postgres CA certs with sslmode=verify-full
  status: completed
  evidence: 'test_security_deployment.py: real generate-certs.sh run (inventory + positional) verifies CA:TRUE, per-host clientAuth certs, redis/postgres/temporal SANs, 0600 keys; postgres role SAN assert pass/reject; DSN verify-full; mutations killed'
- subtask_ref: temporal-frontend-mtls-and-auth
  title: Replace temporal server start-dev with temporal-server mTLS/auth YAML config and set temporal_tls_enabled + CA/client cert paths in worker.yml.j2
  status: completed
  evidence: temporal.service.j2 runs temporal-server with production.yaml.j2 (frontend/internode requireClientAuth mTLS), worker.yml.j2 sets temporal TLS paths; test_ansible_temporal_and_postgres_are_internal_only asserts bindOnIP for all 4 services and failed under a bindOnIP=0.0.0.0 mutation (template restored, sha256 OK). JWT authorization deferred (#287).
receipt:
  run_id: P-309-20261231161451-1397091-1
  node_cursor: root:infra-temporal-mtls-and-pki-certs.deliver
  gate_id: deliver
  worker_id: deliver-p309-infra
  claim_revision: 1
  contract_revision: 1
  candidate_tree: a44488fecb762139fe24a7a773ac015eabaad56d
  committed_oid: 241727716d6ae5a0bdcea8a6a1c1bcb139e1d1bb
  accepted_at: 2026-12-31T20:12:47.661Z
  need_proofs:
    infra-temporal-mtls-and-pki-certs.quick_fix:
      check_results:
      - domain: code
        check: diff_bounds
        passed: true
        summary: 'code.diff_bounds passed: 99/200 changed lines against ''build'''
        diagnostics: []
        execution_digest_salt: against=build;base=2256432383b36fc6ff5fbbe9ece26cb338f26e1b;candidate=a44488fecb762139fe24a7a773ac015eabaad56d;max=200;allow_new=false
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (31 warning(s), 139 rule(s) evaluated)
        diagnostics:
        - '[edit_pulse.new_file] infrastructure/ansible/roles/temporal/templates/production.yaml.j2:1 — new file absent at the baseline'
        - '[edit_pulse.new_public_symbol] infrastructure/scripts/generate-certs.sh:82 — new public callable `store_san`'
        - '[edit_pulse.new_public_symbol] infrastructure/scripts/generate-certs.sh:92 — new public callable `issue`'
        - '[xray.cochange] untouched sibling ''tests/test_deployment_least_privilege_contracts.py'' relates to ''tests/test_infrastructure_operational_contracts.py'' (3 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''docker-compose.yml'' relates to ''infrastructure/ansible/inventory/group_vars/all/secrets.yml.example'' (2 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''infrastructure/ansible/README.md'' relates to ''infrastructure/ansible/tests/test_security_deployment.py'' (2 shared commits/callees)'
        execution_digest_salt: index_generation=4026573fc6fd393628a1144ec8d1fef6cb14999f76002d551eb621791d4cb130;live_files_digest=158471d1002357eb57db7f715ce5dcfe2c26c525cb281c58709948d7deff7c3b
  rollup:
    verified_invariants:
      applicable:
      - INV-INFRA-AUTHENTICATED-STORES
      verified: []
```

Close `DEF-007` and `DEF-008` in one cohesive infrastructure security task with
two sequential subtasks verified by `infrastructure/ansible/tests/test_security_deployment.py`.
