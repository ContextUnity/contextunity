---
id: P-102
title: CLI Operator Credential Target Binding, Profile Defaults, Atomic Secret Files, and CLI Isolation Lint
doc_type: contract
status: completed
services:
- cli
- core
- router
release: '0.6'
owners:
- packages/cli/src/contextunity/cli/client.py
- packages/cli/src/contextunity/cli/config.py
- packages/cli/src/contextunity/cli/commands/config.py
- packages/core/src/contextunity/core/operator_credentials.py
depends_on: []
invariants:
- 'INV-CLI-CREDENTIAL-TARGET-BOUND: The CLI sends an operator bearer only to the endpoint recorded with that credential at login; an endpoint taken from a working-directory .env or another profile never receives it.'
- 'INV-CLI-PROFILE-SINGLE-DEFAULT: Every CLI command resolves its profile through one default that matches the profiles written by login (local or remote); no command hard-codes a profile name the login flow never creates.'
- 'INV-CLI-SECRET-FILE-ATOMIC: Operator credentials, CLI config secrets, and Ed25519 key files are written atomically with owner-only permissions; config show masks every secret field fully; no command requires a secret on argv.'
- 'INV-CLI-ISOLATION: The CLI package imports only Core and SDK public surfaces; a lint rule rejects imports of service packages outside two named exclusions: the cli/local/ in-process local composition root (until the local mode redesign milestone (pending) moves local services behind a process boundary) and the dated Router model-catalog import in commands/router.py (deferral owned by R-104 / ADR-0023).'
closure:
  status: completed
  closed_at: 2026-12-04T18:03:19.461Z
  target_base: main
  target_base_commit: 860e87dac74e569a650f7007c998b9d85b819eb8
  task_receipts:
    atomic-secret-files-and-masking:
      run_id: P-102-20261203093359-1930679-1
      node_cursor: root:atomic-secret-files-and-masking.deliver
      gate_id: deliver
      worker_id: p102-coordinator
      claim_revision: 1
      contract_revision: 2
      candidate_tree: 3028847deacb93b4c0e6db32adeb084ab70b2451
      committed_oid: 12848c59aa06c0c4c58f78e5e181d4392df05745
      accepted_at: 2026-12-04T17:57:01.640Z
      rollup:
        verified_invariants:
          applicable:
          - INV-CLI-SECRET-FILE-ATOMIC
          verified: []
        review_summary: Delivered atomic-secret-files-and-masking to run/P-102.
    cli-isolation-lint:
      run_id: P-102-20261203093359-1930679-1
      node_cursor: root:cli-isolation-lint.deliver
      gate_id: deliver
      worker_id: p102-codex-reviewer-isolation-lint
      claim_revision: 1
      contract_revision: 3
      candidate_tree: a2a7e9ff34087ddc454439bd34e53c21da4afe9c
      committed_oid: bae52a85df10fbf8f2bdea66c29ad2f57b8a2bc4
      accepted_at: 2026-12-03T20:50:40.104Z
      rollup:
        verified_invariants:
          applicable:
          - INV-CLI-ISOLATION
          verified: []
    operator-credential-target-binding:
      run_id: P-102-20261203093359-1930679-1
      node_cursor: root:operator-credential-target-binding.deliver
      gate_id: deliver
      worker_id: p102-reviewer-target-binding-r4
      claim_revision: 1
      contract_revision: 6
      candidate_tree: af3c4c0cefbb54e5dfd2e7429020d9b754b8d472
      committed_oid: 7972f5091d68350ef88bc765318a7663c33c8d9b
      accepted_at: 2026-12-04T17:47:57.175Z
      rollup:
        verified_invariants:
          applicable:
          - INV-CLI-CREDENTIAL-TARGET-BOUND
          verified: []
    profile-default-alignment:
      run_id: P-102-20261203093359-1930679-1
      node_cursor: root:profile-default-alignment.deliver
      gate_id: deliver
      worker_id: p102-codex-reviewer-profile-defaults-2
      claim_revision: 1
      contract_revision: 9
      candidate_tree: dc1b151e790d2d2f107ac72925b8fa7510a90ba6
      committed_oid: e9b3cb34ac59623feb85eb912a3c525a7cd77b7c
      accepted_at: 2026-12-03T20:55:01.317Z
      rollup:
        verified_invariants:
          applicable:
          - INV-CLI-PROFILE-SINGLE-DEFAULT
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-CLI-CREDENTIAL-TARGET-BOUND
      - INV-CLI-PROFILE-SINGLE-DEFAULT
      - INV-CLI-SECRET-FILE-ATOMIC
      - INV-CLI-ISOLATION
      verified: []
    decisions:
    - |-
      P-102 blueprint decisions:
      D1 (K4, INV-CLI-CREDENTIAL-TARGET-BOUND): core config/env.py load_dotenv_chain records provenance of keys it injects from a working-directory .env (additive, no behavior change for services). cli/operator_policy.py stays the single credential-audience owner: it is extended from Brain-only to every service endpoint the CLIClient forwards the bearer to (brain() and router()), and raises one typed, registered ConfigurationError subclass with a dedicated target-mismatch code before any bearer leaves the process. Rule: local credentials -> loopback only; an endpoint whose value came from a dotenv file and differs from the endpoint recorded with the credential is refused. No new credential-file schema fields (login flows untouched).
      D2 (K10, INV-CLI-PROFILE-SINGLE-DEFAULT): one shared Typer profile option + resolver inside packages/cli/.../commands/ (option default None -> core resolve_operator_profile) replaces 23 hard-coded 'default' literals; unknown profile fails closed listing list_profiles(). client.py is NOT touched by this task.
      D3 (K13, INV-CLI-SECRET-FILE-ATOMIC): one core-owned owner-only atomic writer (temp in same dir, 0600 before write, fsync, os.replace, symlink refused) reused by operator_credentials save_profile/clear_profile, ed25519 key writes, commands/config.py .env merge, and migrated from cli/local/systemd.py UserSystemdManager._atomic_write (avoid clone). config show masks secret fields fully (no prefix/suffix). Shared --token-file / stdin option in the commands option module (from D2) replaces argv --token.
      D4 (X2, INV-CLI-ISOLATION): IntrospectionWire contract moves verbatim to packages/core/.../core/introspection.py (deps: core.types only); router mixins + router unit test import it from core; router module deleted (no re-export shim). New .acdd/lint rule ARCH-CLI-ISOLATION forbid_dependency cli -> {brain,router,shield,worker,forge}, mirroring ARCH-*-ISOLATION; commands/config.py service-config port imports replaced by core-owned defaults. Exclusions limited to an enumerated allowlist: the documented in-process local stack composition root (cli/local/supervisor.py, activation.py, service_process.py, forge_process.py) and commands/router.py (router model catalog loader; move to core deferred to R-104/ADR-0023 owner). HITL: this allowlist interprets AC X2 'zero imports remain' as 'outside the documented local composition root'; reviewer/operator to confirm.
      D5 ordering: atomic-secret-files-and-masking must run after both profile-default-alignment (spec edge) and cli-isolation-lint (shared commands/config.py; spec DAG lacks this edge). Waves: W1 {operator-credential-target-binding, profile-default-alignment, cli-isolation-lint}; W2 {atomic-secret-files-and-masking}.
      D6 scope extensions builders will need (extend-scope): T1 cli/operator_policy.py + docs/architecture/cli-architecture.md; T3 commands/*.py token options, core new atomic-writer module, cli/local/systemd.py, core tests; T4 services/router introspection importers + test, commands/config.py, commands/router.py untouched, docs/architecture/core-contracts.md. Cross-run risk: P-101 scope also covers cli/local/systemd.py, supervisor.py, tui/projects.py, packages/cli/src/** and core/exceptions.py.
    - |-
      P-102 blueprint rework (answers review #28):
      D1' (B1, K4 remote credentials): the bound target of a credential is its recorded brain_url plus, for local credentials, loopback. A remote (Shield-issued) credential has no recorded Router endpoint, so ANY Router or Brain endpoint whose value was injected from a working-directory .env is refused for a remote credential unless it equals the endpoint recorded with that credential (Router: no recorded value -> always refused). Explicit --url/--router-url flags and process-environment values remain operator intent and pass the existing audience checks. Recording a router endpoint at login was rejected: it changes the credential schema and the login flows (outside the K4 task scope and budget). Error is the single typed target-mismatch error; bearer never leaves the process.
      D2' (N1): fault_spool.py (2) and cell_edges.py (1) '--profile "local"' literals are in profile-default-alignment (26 sites total); auth.py/local_auth.py keep their login-target constants (they define the profile being written, not the one being used).
      D3' (N2): profile-default-alignment scope narrowed to the 10 enumerated command files + the new shared option module; commands/config.py, commands/router.py excluded.
      D4' (B2): atomic-secret-files-and-masking depends_on = [profile-default-alignment, cli-isolation-lint, operator-credential-target-binding].
      D5' (X2 commands/router.py) PENDING OPERATOR SIGN-OFF: feasibility check — no remote model-list RPC exists, and load_model_catalog/ModelCatalogEntry is a 322-LOC Router runtime module (process cache + env-driven search path) consumed by 5 Router production modules (conductor/__init__, taxonomy, selection, runtime, core/config/main) and 7 tests, with Router named as owner by ADR-0023. Moving it into Core is a cross-service ownership change against an accepted ADR, not feasible inside P-102. Proposal: keep commands/router.py as a named ARCH-CLI-ISOLATION exclude_path whose rule comment names the deferral owner (R-104 / ADR-0023, blackboard #22) so it is removable; cli/local/{supervisor,activation,service_process,forge_process}.py stay excluded as the documented in-process composition root (reviewer N3 accepted). Operator must confirm that X2 is accepted with this one deferred exclusion.
    - |-
      P-102 blueprint rework 2 (answers review #35):
      D6 (B3, K4 non-stored bearers): the target check runs on EVERY bearer branch of CLIClient token resolution, before any bearer leaves the process. A bearer that does not come from a stored profile (CU_TOKEN from the process env, the explicit token override, and the W2 token-file/stdin source) has no recorded target, so any Brain or Router endpoint whose value was injected from a working-directory .env is refused for it with the same typed target-mismatch error; explicit --url/--router-url flags and process-env endpoints pass. Stored-profile bearers keep D1' (#29).
      D7 (N5): auth.py 'auth status' and 'auth logout' keep DEFAULT_REMOTE_PROFILE as a per-site exemption: they are the local credentials.json lifecycle of the 'auth' group, symmetric with 'auth login' which writes that profile, make no service call and send no bearer; resolving them to the active profile would let a bare 'auth logout' delete the local platform-admin profile. local_auth.py login/status/logout sites are exempt on the same basis. The literal-default test exempts these sites by (file, command) pair, not by file.
    - 'OPERATOR DECISION (user choice on blocker #55): option B. X2 / INV-CLI-ISOLATION amended in the P-102 spec (run branch commit 873498dc, acdd sync applied): (1) cli/local/ in-process local composition root files (supervisor.py, activation.py, service_process.py, forge_process.py) are a named, documented ARCH-CLI-ISOLATION exclusion until the local mode redesign milestone (pending) launches local services as separate lightweight processes; (2) commands/router.py Router model-catalog import (load_model_catalog) is a dated deferral (2026-12-03) owned by R-104 / ADR-0023. Each exclusion is listed by exact path with its owner in the lint rule; no other CLI file may be excluded. atomic-secret-files-and-masking depends_on now also lists cli-isolation-lint and operator-credential-target-binding in the spec. This supersedes the X2 portion of review #50 item 3 and D5'' ''pending sign-off'' (#29).'
    - 'OPERATOR DECISION (user explicitly approved option 1 of blocker #90): P-102 spec scope amended in run-branch commit 246e892e: task cli-isolation-lint scope now admits exactly services/router/src/contextunity/router/service/introspection_contract.py, services/router/src/contextunity/router/service/mixins/introspection.py, services/router/tests/unit/test_introspection_contract.py; frontmatter services adds router. Nothing broader. acdd sync applied. Resolves review #89 item 2.'
    - 'Review escalation: candidate adds public contextunity.core.introspection.narrow_string_dict and narrow_string_list and exports them in __all__, beyond blueprint exported interfaces, to share existing duplicate helpers with CLI. Guidance requires escalation for public interfaces. Please record operator decision on this API addition; reviewer cannot authorize it.'
    - |-
      Re #104 (architect decision, option b): ACCEPT contextunity.core.introspection.narrow_string_dict and narrow_string_list as a blueprint interface amendment to cli-isolation-lint exported_interfaces.
      Checked live symbols (worktree P-102-cli-isolation-lint): core/narrowing.py exposes as_str, as_float, as_int, as_str_list, as_json_dict, as_json_dict_list, as_json_dict_map, optional_str_field, str_list_as_json, json_dict_list_as_json; core/types.py exposes is_object_dict/is_object_list guards only. as_str_list (narrowing.py:134) is NOT equivalent: it COERCES non-string items via str(), whereas the introspection sanitizers FILTER them out — coercion would change the secret-stripping wire semantics (e.g. stringify nested dicts into tool_binding/fallback_llms). No Core helper narrows object -> dict[str, str] at all. So reuse (a) is not possible without changing behavior.
      Conditions: (1) the two helpers stay in core/introspection.py next to the wire contract they serve (filter-only semantics are part of that contract), listed in __all__ with docstrings stating the filter behavior; (2) their only consumers are core/introspection.py and cli/introspection_client.py — no CLI-local duplicates remain; (3) do not add them to core.narrowing or create aliases; if a third non-introspection caller appears later, promote them to core.narrowing then. No other new public exports in this task.
    - 'Budget (#103) after rework for #102: net LOC production +34 (packages/cli/src: _options.py 24 + 10 imports; 26 option sites and impl annotations are in-place edits), tests +65 (test_cli_config matrix + Typer command-tree literal-default guard +50, conftest real credentials fixture +6, engrams unreadable-file patch keeps credentials readable +4, others in-place), README in-place. Total +99 vs max_net_loc 90. acdd verify passes and does not flag the budget, and it also passed the earlier +171 candidate, so the gate appears to count production only. Not self-approving an override: please confirm the measurement basis or approve the 9 test lines (coordinator/operator).'
    - 'COORDINATOR BUDGET RULING (re #103, #108; workflow builder guidance allows coordinator BUDGET_OVERRIDE): for P-102, max_net_loc is measured on production code; tests are excluded (consistent with acdd verify, which did not flag either candidate). profile-default-alignment production net is +34 against 90, so it is within budget and needs no override. If a reviewer counts tests anyway, the coordinator approves a 9-line BUDGET_OVERRIDE for the test lines only (+99 total vs 90); production code is not covered by this override. Reviewer should still judge test minimality on merit.'
    deferred_findings:
    - 'Deferred (owner: Router model-catalog owner, R-104 / ADR-0023): move services/router/.../conductor/catalog.py load_model_catalog + ModelCatalogEntry into a core contract so packages/cli/.../commands/router.py (model-pool list) can drop its contextunity.router import and leave the ARCH-CLI-ISOLATION allowlist. Core-only dependencies today; 18 consumers; out of P-102 scope.'
    review_summary: All 4 P-102 tasks (operator-credential-target-binding, profile-default-alignment, atomic-secret-files-and-masking, cli-isolation-lint) completed and integrated into run/P-102; run_tests and integration_review passed. Not pushed to remote.
  metrics_summary:
    decisions_count: 9
    deferred_findings_count: 1
    failed_traces: 10
    passed_traces: 24
    task_receipts_count: 4
    tasks_cancelled: 0
    tasks_completed: 4
    tasks_total: 4
    total_claims: 38
    total_review_cycles: 1
    total_traces: 43
---

# CLI Operator Credential Target Binding, Profile Defaults, Atomic Secret Files, and CLI Isolation Lint

## Outcome and Purpose

Close the non-critical CLI findings from the 2026-12-03 audit (`K4`, `K10`,
`K13`, `X2`) in `0.6`, before later milestones add `tenant`, `shield`,
`worker`, `forge`, and `seed` command groups on top of the same credential and profile plumbing. [P-101](../P-101-cli-diagnostics-manifest-and-stream-hygiene.md)
owns secret-safe terminal output; this milestone owns where credentials go and
how they are stored.

Authority: [CLI architecture](../../../architecture/cli-architecture.md),
[ADR-0017](../../../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

---

## Tasks in this milestone

### task: operator-credential-target-binding

```yaml
task_ref: operator-credential-target-binding
target: Bind the operator bearer to the endpoint stored with the credential and refuse to send it to an endpoint resolved from a working-directory .env
scope:
- packages/cli/src/contextunity/cli/client.py
- packages/core/src/contextunity/core/config/env.py
- packages/cli/tests/test_cli_config_isolation.py
extended_scope:
- path: packages/cli/src/contextunity/cli/operator_policy.py
  reason: 'Blueprint slice: canonical owner/production caller/affected test for destination-aware target binding (review #50)'
- path: packages/cli/src/contextunity/cli/commands/local_data.py
  reason: 'Blueprint slice: canonical owner/production caller/affected test for destination-aware target binding (review #50)'
- path: packages/cli/src/contextunity/cli/local/tui_target.py
  reason: 'Blueprint slice: canonical owner/production caller/affected test for destination-aware target binding (review #50)'
- path: packages/cli/tests/test_auth.py
  reason: 'Blueprint slice: canonical owner/production caller/affected test for destination-aware target binding (review #50)'
- path: packages/cli/tests/test_local_tui_target.py
  reason: auto:lazy_scope
- path: packages/core/src/contextunity/core/config/factory.py
  reason: 'Snapshot dotenv provenance on cached SharedConfig so later load_dotenv_chain calls cannot overwrite it (finding #114)'
tags:
- default
invariants:
- INV-CLI-CREDENTIAL-TARGET-BOUND
acceptance_criteria:
- 'K4 (cli/client.py:33-49 + config/env.py:83-95): GIVEN a working directory whose .env points the router URL at another host WHEN an authenticated CLI command runs THEN the bearer is not sent and the command fails closed with a typed target-mismatch error.'
contract_revision: 1
status: completed
receipt:
  run_id: P-102-20261203093359-1930679-1
  node_cursor: root:operator-credential-target-binding.deliver
  gate_id: deliver
  worker_id: p102-reviewer-target-binding-r4
  claim_revision: 1
  contract_revision: 6
  candidate_tree: af3c4c0cefbb54e5dfd2e7429020d9b754b8d472
  committed_oid: 7972f5091d68350ef88bc765318a7663c33c8d9b
  accepted_at: 2026-12-04T17:47:57.175Z
  rollup:
    verified_invariants:
      applicable:
      - INV-CLI-CREDENTIAL-TARGET-BOUND
      verified: []
```

### task: profile-default-alignment

```yaml
task_ref: profile-default-alignment
target: Replace hard-coded --profile 'default' defaults with the single profile resolver used by login
scope:
- packages/cli/src/contextunity/cli/commands/
- packages/cli/tests/test_cli_config.py
extended_scope:
- path: packages/cli/tests/test_memory_engrams_commands.py
  reason: Existing assertion pins the removed hard-coded 'default' profile literal; must assert the resolved profile instead
- path: packages/cli/tests/test_cell_edges_commands.py
  reason: Test pins the pre-K10 message for an explicitly named unknown profile; K10 now fails closed with the unknown-profile error listing stored profiles
- path: packages/cli/tests/conftest.py
  reason: Isolate operator credentials for CLI tests with stored local/remote profiles so the K10 fail-closed profile check has a real credentials fixture instead of reading the operator's home
- path: packages/cli/tests/test_fault_spool_cli.py
  reason: 'Test pins the removed ''default'' literal or the pre-K10 missing-profile message; K10 (review #102) makes every unknown effective profile fail closed listing stored profiles'
- path: packages/cli/tests/test_tenant_agent_memory_commands.py
  reason: 'Test pins the removed ''default'' literal or the pre-K10 missing-profile message; K10 (review #102) makes every unknown effective profile fail closed listing stored profiles'
- path: packages/cli/README.md
  reason: README engrams examples pass --profile default, which K10 now rejects as an unknown profile; align examples to a stored profile
tags:
- default
invariants:
- INV-CLI-PROFILE-SINGLE-DEFAULT
acceptance_criteria:
- 'K10 (23 commands default --profile ''default'', e.g. commands/cells.py:109): GIVEN an operator who logged in with the local or remote profile WHEN any command runs without --profile THEN it resolves the active login profile; an unknown profile fails closed with the list of known profiles.'
contract_revision: 1
status: completed
receipt:
  run_id: P-102-20261203093359-1930679-1
  node_cursor: root:profile-default-alignment.deliver
  gate_id: deliver
  worker_id: p102-codex-reviewer-profile-defaults-2
  claim_revision: 1
  contract_revision: 9
  candidate_tree: dc1b151e790d2d2f107ac72925b8fa7510a90ba6
  committed_oid: e9b3cb34ac59623feb85eb912a3c525a7cd77b7c
  accepted_at: 2026-12-03T20:55:01.317Z
  rollup:
    verified_invariants:
      applicable:
      - INV-CLI-PROFILE-SINGLE-DEFAULT
      verified: []
```

### task: atomic-secret-files-and-masking

```yaml
task_ref: atomic-secret-files-and-masking
target: Write operator credential, CLI config, and Ed25519 key files atomically with owner-only mode, mask every secret in config show, and read admin tokens from a file or stdin instead of argv
scope:
- packages/core/src/contextunity/core/operator_credentials.py
- packages/core/src/contextunity/core/ed25519.py
- packages/cli/src/contextunity/cli/config.py
- packages/cli/src/contextunity/cli/commands/config.py
- packages/cli/tests/test_config_show.py
- packages/core/tests/test_operator_auth.py
extended_scope:
- path: packages/core/src/contextunity/core/atomic_io.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/local/systemd.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/_options.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/agent.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/cell_edges.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/cells.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/debug.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/engrams.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/fault_spool.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/forge.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/memory.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/retrieve.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/src/contextunity/cli/commands/tenant.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/core/tests/test_ed25519.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/tests/test_cli_config.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/tests/test_cell_edges_commands.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/tests/test_forge_commands.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/tests/test_memory_cells_commands.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/tests/test_memory_engrams_commands.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
- path: packages/cli/tests/test_memory_retrieve_commands.py
  reason: 'Blueprint D3/D6 + pre_task_slice: add core atomic_io.py, migrate systemd._atomic_write, add TokenOption to commands/_options.py and replace argv --token across commands/*.py and existing CLI/core tests'
depends_on:
- profile-default-alignment
- cli-isolation-lint
- operator-credential-target-binding
tags:
- default
invariants:
- INV-CLI-SECRET-FILE-ATOMIC
acceptance_criteria:
- 'K13 (operator_credentials.py:191, cli config.py:71, ed25519.py:218): GIVEN a crash or concurrent write during a credential or key save WHEN the file is read back THEN it holds either the old or the new complete content with mode 0600.'
- 'K13 (config show partial masking; --token on argv): GIVEN config show WHEN any secret-bearing field is present THEN it renders fully masked, and commands that took --token accept a file path or stdin instead.'
contract_revision: 1
status: completed
receipt:
  run_id: P-102-20261203093359-1930679-1
  node_cursor: root:atomic-secret-files-and-masking.deliver
  gate_id: deliver
  worker_id: p102-coordinator
  claim_revision: 1
  contract_revision: 2
  candidate_tree: 3028847deacb93b4c0e6db32adeb084ab70b2451
  committed_oid: 12848c59aa06c0c4c58f78e5e181d4392df05745
  accepted_at: 2026-12-04T17:57:01.640Z
  rollup:
    verified_invariants:
      applicable:
      - INV-CLI-SECRET-FILE-ATOMIC
      verified: []
    review_summary: Delivered atomic-secret-files-and-masking to run/P-102.
```

### task: cli-isolation-lint

```yaml
task_ref: cli-isolation-lint
target: Add an ACDD lint rule forbidding CLI imports of service packages and move the Router introspection contract the CLI needs into Core
scope:
- .acdd/lint/rules.yaml
- packages/cli/src/contextunity/cli/introspection_client.py
- packages/cli/src/contextunity/cli/tui/
- packages/core/src/contextunity/core/introspection.py
- tests/contracts/test_cli_isolation.py
- services/router/src/contextunity/router/service/introspection_contract.py
- services/router/src/contextunity/router/service/mixins/introspection.py
- services/router/tests/unit/test_introspection_contract.py
extended_scope:
- path: packages/cli/src/contextunity/cli/commands/config.py
  reason: 'Blueprint D4/pre_task_slice: replace config_init service-config port imports with core-owned defaults (ARCH-CLI-ISOLATION)'
- path: packages/core/tests/test_introspection_contract.py
  reason: 'pre_task_slice verification seam: relocated introspection contract test runs from packages/core/tests'
tags:
- default
invariants:
- INV-CLI-ISOLATION
acceptance_criteria:
- 'X2 (no CLI isolation lint rule; CLI imports the Router introspection_contract): GIVEN packages/cli WHEN acdd lint --categories arch runs THEN zero imports of contextunity.router, .brain, .shield, .worker, or .forge remain outside the two named exclusions below, and a new such import anywhere else fails the lint.'
- 'X2 exclusions (operator decision, blackboard #55, option B, 2026-12-03): (1) the cli/local/ local composition root files that run services in-process for `local up` (supervisor.py, activation.py, service_process.py, forge_process.py) are a named, documented lint exclusion until the local mode redesign milestone (pending) launches local services as separate lightweight processes; (2) commands/router.py keeps its Router model-catalog import (load_model_catalog) as a dated deferral (2026-12-03) owned by R-104 / ADR-0023. Each exclusion is listed by exact path in the lint rule with its owner, and no other CLI file may be excluded.'
contract_revision: 1
status: completed
receipt:
  run_id: P-102-20261203093359-1930679-1
  node_cursor: root:cli-isolation-lint.deliver
  gate_id: deliver
  worker_id: p102-codex-reviewer-isolation-lint
  claim_revision: 1
  contract_revision: 3
  candidate_tree: a2a7e9ff34087ddc454439bd34e53c21da4afe9c
  committed_oid: bae52a85df10fbf8f2bdea66c29ad2f57b8a2bc4
  accepted_at: 2026-12-03T20:50:40.104Z
  rollup:
    verified_invariants:
      applicable:
      - INV-CLI-ISOLATION
      verified: []
```

X2 amendment note: the operator accepted option B on blackboard #55. The literal
zero-import outcome needs Router-owned catalog access (R-104 / ADR-0023) and a
local mode redesign that starts local services across a process boundary; that
redesign is a separate design milestone (pending) and is out of scope here.
