---
id: P-201
title: SDK bootstrap and Django client
doc_type: contract
repository: contextunity
project: contextunity
status: active
owners:
- packages/core/src/contextunity/core/sdk/
- packages/django/
- types/django/
- extensions/commerce/src/contextunity/commerce/
- services/worker/src/contextunity/worker/
invariants:
- 'INV-SDK-SINGLETON-RUNTIME: One process-local SDK runtime per manifest identity with a dedicated event-loop thread, shared channel reuse across requests, and bounded cleanup on close.'
- 'INV-SDK-ELECTION: Exactly one worker process per deployment claims the OS election lock in .contextunity/runtime to publish manifest/secrets/schedules and run BiDi ToolExecutorStream. Non-owners run client-only mode.'
- 'INV-SDK-DJANGO-INTEGRATION: contextunity.django lives in an isolated packages/django package, hooking into standard ASGI lifespan and WSGI post-fork without overriding the host ASGI factory, exposing contextunity_client() with request-scoped auth binding.'
- 'INV-SDK-BOOTSTRAP-COMPATIBILITY: The deprecated bootstrap_django() entrypoint remains framework-neutral and uses the same process-local runtime and registration primitives as the Django integration without importing Django into Core or breaking existing callers.'
depends_on: []
started_at: 2026-10-13T02:23:35+00:00
---

# SDK bootstrap and Django client

## Outcome and purpose

Admit the unified SDK architecture from `H-platform-unified-sdk-bootstrap-and-django-client`.
Core owns the embedded project runtime, process-level executor election, reusable gRPC
transport, while the isolated `packages/django` package exposes `contextunity.django` and `contextunity_client`.
Commerce and Traverse consume this client through their host adapters. Commerce's
current router integration resolves the accessor dynamically; P-201 records the
typed dependency migration after EC-001 releases the shared Commerce owner.

---

## Tasks in this milestone

### task: django-client-bootstrap

```yaml
task_ref: django-client-bootstrap
target: Expose isolated packages/django integration package, typed contextunity_client accessor binding ADR-0017 signed project posture, manifest resolution from CU_MANIFEST_PATH or BASE_DIR, and request-bound auth
proof_policy: seam-test-first
contract_revision: 12
invariants:
  - 'INV-DJANGO-TYPING-OWNERSHIP: Every package-owned typing asset for contextunity.django, including any required .pyi, is owned and shipped by packages/django; the monorepo types/django bundle never owns the package contract.'
  - 'INV-DJANGO-TYPING-PACKAGE-SURFACE: The installed packages/django distribution resolves its public API without repository-local types/django or stubPath; unrelated third-party stubs remain owned by their consuming modules.'
  - 'INV-DJANGO-REQUEST-CREDENTIAL-ISOLATION: Request credentials may be held by a request-scoped client facade or provider for its calls, but never by process-shared runtime state or another request.'
scope:
  - packages/django/
  - packages/core/src/contextunity/core/sdk/client.py
  - packages/core/src/contextunity/core/sdk/bootstrap/preparation.py
  - packages/core/src/contextunity/core/sdk/bootstrap/helpers.py
  - packages/core/tests/sdk/test_bootstrap_client_auth.py
  - packages/django/tests/
  - types/
  - extensions/commerce/pyproject.toml
  - extensions/commerce/stubs/
  - extensions/commerce/src/contextunity/commerce/typing.py
  - extensions/commerce/src/contextunity/commerce/drf.py
  - extensions/commerce/src/contextunity/commerce/core/django_typing.py
  - extensions/commerce/src/contextunity/commerce/core/translations.py
  - extensions/commerce/src/contextunity/commerce/harvester/transformers/yml_transformer.py
  - extensions/commerce/src/contextunity/commerce/catalogue/admin/mixins.py
  - extensions/commerce/src/contextunity/commerce/tasks/harvester.py
  - extensions/commerce/src/contextunity/commerce/search/forms.py
  - extensions/commerce/src/contextunity/commerce/pim/
  - extensions/commerce/tests/
  - services/worker/src/contextunity/worker/trace_artifact_archive.py
  - services/worker/tests/
  - tests/contracts/
  - tests/integration_inproc/core/test_django_sdk_client_inproc.py
  - tests/test_test_gate.py
  - scripts/test_gate.py
  - scripts/test_gate_selection.py
  - README.md
  - docs/testing/type-checking.md
  - website/src/content/docs/architecture.md
  - website/src/content/docs/quickstart.md
  - website/src/content/docs/development/code-quality.md
  - infrastructure/ansible/tests/test_security_deployment.py
  - pyproject.toml
  - uv.lock
  - pyrightconfig.json
  - forge-mcp.yaml
  - .github/workflows/ci.yml
  - .gitignore
```

#### Contract and acceptance criteria

- Keep Django imports and lifecycle wiring inside the isolated `packages/django` distribution. Register the package in the root uv workspace and Forge ownership map, keep the lockfile current, and expose its source and tests to BasedPyright.
- Resolve the manifest from `CU_MANIFEST_PATH` when configured and otherwise from Django `BASE_DIR`. Attach the integration to standard ASGI lifespan and WSGI post-fork hooks without replacing the host ASGI factory.
- Expose the typed `contextunity_client(request=...)` accessor. Bind each call to the request's verified ADR-0017 project posture. Request credentials may be held by the request-scoped client facade or provider for its calls; prove they never enter process-shared runtime state or another request's calls.
- Keep `contextunity.core.sdk.bootstrap.bootstrap_django()` as a deprecated, framework-neutral compatibility entrypoint. Route it through the shared process-local runtime and registration primitives used by the Django package, preserve existing callers, and keep Django imports and request types out of Core. Test compatibility behavior and prove the wrapper does not create a second runtime or registration path.
- Prove the public Django-to-SDK auth path in `tests/integration_inproc/core/test_django_sdk_client_inproc.py` with the real in-process gRPC server/client lane. Cover overlapping requests with distinct signed `Authorization` tokens carrying different caller identities but the same manifest project binding, shared transport reuse, and rejection of tampered signatures or project mismatches before an RPC is served.
- Keep package tests selectable through the local test gate and CI, including build/type-check coverage. Add the package owner and dispatch target with focused selection coverage in `tests/test_test_gate.py`. The PR integration job that runs the in-process Django auth seam must select `packages/django/**` changes as well as its Core and test dependencies, depend on `build-contextdjango`, and run the seam when those changes are selected.
- Make the existing Django release route reachable and complete: add `contextunity-django-v*` to the workflow tag trigger and release detector, verify the tag against `packages/django/pyproject.toml`, and publish the version-matched `contextunity-django` wheel only after the same lint, type, build, and integration gates required by sibling package releases.
- Keep the repository `.gitignore` Forge protection block consistent with task guidance: `.forge/acdd/**` and `.forge/frameworks/**` remain trackable, followed by the six Forge runtime ignore rules.

#### Subtask: retire the monorepo Django typing bundle

`packages/django` exclusively owns the public typing contract for
`contextunity.django`. Ship `py.typed` and add package-owned `.pyi` files only
when a demonstrated public contract cannot be expressed in the Python source.
Include every required typing asset in the installed `contextunity-django`
distribution. Never use the monorepo's `types/django` directory or a
repository-local `stubPath` to resolve this package API.

Treat `types/django` as a legacy inventory of third-party stubs, not as an
owner of Django integration types. Keep the retirement subtask focused on
finding and dispositioning those unrelated stubs and removing their repository
references. Resolve a third-party typing gap through its maintained upstream
package or its actual consuming module; never move an unrelated stub into
`packages/django`.

Commerce-local third-party stubs required by its strict type gate live under
`extensions/commerce/stubs/` and are resolved as Commerce-owned inputs by the
root type configuration. Do not include them in the `contextunity-django`
distribution. For every `.pyi` in `types/django`, record the external module,
the production or test consumer, the type-checker configuration that loads it,
and its disposition. A retained file needs an identified consumer and an
explicitly verified host; an unverified external host is a blocker, not a reason
to treat the file as package-owned. Do not keep duplicate shared Huey or DRF
stubs after their Commerce copies are verified against each affected host.

After consumer-owned replacements are in place, remove `types/django/` and
remove the root `types/` directory when empty. Update the root uv workspace and
lock, Pyright configuration, Forge ownership, CI filters, deployment workspace
assertion, type-checking scripts, and all published host setup guidance that
points at the shared bundle. Document external Django hosts as consumers of the
typed `contextunity-django` distribution and verify its installed package
surface without relying on repository-local source files or `stubPath`. Keep
architecture and type-checking guidance aligned with the actual root and
Commerce type search paths while any separately owned third-party stubs remain.

Start the Commerce consumer edits after `commerce/EC-001:catalogue-models`
completes so the shared Commerce owner is not written concurrently. If an
external-host compatibility requirement cannot be verified through the
installable package surface, retain the affected files and record the exact
blocker instead of claiming full bundle retirement.

Subtask acceptance and evidence:

- The installed `contextunity-django` package is the sole typing authority for
  its public API. No public declaration for `contextunity.django` remains in
  `types/django`, and no consumer resolves that API through the monorepo bundle
  or a repository-local `stubPath`.
- Inventory every shared `.pyi` with its upstream module, concrete production
  or test consumer, active type-checker configuration, and disposition. Move
  in-repository third-party stubs to their consuming module or use maintained
  upstream typing, then remove the shared copies. Commerce-local replacements
  belong under `extensions/commerce/stubs/`. Retain a shared file only when an
  identified external host still requires it and its type-check path is
  verified; name any unverified host and missing verification as a blocker.
  Delete `types/django/` after no retained stub needs it, and delete root
  `types/` when its remaining files are also removed or relocated.
- After retirement, no root workspace, lock, Pyright, Forge, CI,
  deployment-test, script, or published-documentation consumer references
  `types/django`.
- `packages/django` includes its typing metadata in the built distribution, and
  an isolated installed-package check resolves every public API without
  repository source files or `types/django` on `stubPath`. Record the exact
  wheel-build and isolated-install commands, wheel filename and digest,
  inspected typing metadata, type-check command, and their results in the
  P-201 work record; a summary without attributable commands and outputs is
  insufficient.
- `uv sync --all-packages --locked` succeeds, and
  `UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run basedpyright --project pyrightconfig.json --warnings`
  checks the Django package, Commerce, and Worker with zero errors or warnings.
- The Commerce typing boundary tests and
  `infrastructure/ansible/tests/test_security_deployment.py::test_stale_workspace_lock_blocks_export`
  pass. The stale-lock fixture must stage every declared workspace member,
  including `packages/django/pyproject.toml`, before changing only the lock
  input; prove export fails because the lock is stale, not because a workspace
  member is missing. Record the exact commands and results in the P-201 work record.
- The Commerce runtime's dynamic `contextunity.django` consumer is recognized
  in the dependency contract. After EC-001 releases the shared Commerce owner,
  declare the `contextunity-django` dependency and use its public typing surface
  for the existing router client integration; do not rely only on a dynamic
  import and a locally asserted protocol.
- Review the type-checking and Django host setup docs against
  `pyrightconfig.json`: remove claims that the root checker extends or resolves
  `types/django`, and describe Commerce's `extensions/commerce/stubs/` path.
  `types/django/README.md` and its stub inventory must no longer claim Commerce
  is wired to the shared bundle and must record a disposition for every
  remaining `.pyi` file.

#### Contract evidence

- Public request seam: `contextunity.django.contextunity_client(request=...)` through the SDK's per-call token provider.
- Production auth boundary: signed token verification and exact project binding remain authoritative in Core; tests must send a serialized signed `Authorization` token rather than relying on a pre-attached request token.
- Proof lane: the in-process integration test starts a real localhost gRPC server on an ephemeral port and exercises the public Django accessor. Existing Core bootstrap tests remain focused unit coverage for compatibility and token-provider behavior.

### task: in-process-runtime

```yaml
task_ref: in-process-runtime
target: Run Router calls through long-lived SDK event-loop thread with reusable channels, bounded sync stream bridge, and InProcessTransport
proof_policy: seam-test-first
contract_revision: 4
depends_on:
  - django-client-bootstrap
scope:
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py
  - packages/core/src/contextunity/core/sdk/clients/
  - packages/core/src/contextunity/core/sdk/streaming/sync_bridge.py
  - packages/core/tests/sdk/test_inproc_runtime.py
```

### task: executor-election

```yaml
task_ref: executor-election
target: Enforce single-worker OS-lock election in .contextunity/runtime so only one worker registers the manifest and runs BiDi ToolExecutorStream, while non-owners operate client-only
proof_policy: seam-test-first
contract_revision: 4
depends_on:
  - in-process-runtime
scope:
  - packages/core/src/contextunity/core/sdk/bootstrap/election.py
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/tests/sdk/test_election.py
```
