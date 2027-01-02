---
title: "ContextForge architecture"
doc_type: architecture
---

# ContextForge architecture

ContextForge is the human and supervised-agent workspace service unifying observability dashboards, bounded MCP tools, documentation sync (`ForgeLibrarian`), review queues, and supervised Lab Mode. Source lives under `services/forge/src/contextunity/forge/`.

## Current surfaces

| Surface | Entrypoint | Owner |
|---|---|---|
| Web dashboard | `python -m contextunity.forge` | `app.py` and `dashboard/` |
| Operational CLI | `contextunity-forge status|traces|memory` (and umbrella `contextunity forge ...`) | `cli/` |
| MCP server *(planned)* | Planned Forge MCP surface (not mounted in `app.py` today) | `mcp/` and `data/` |

## Core boundary: Workspace and observer, never authority

ContextForge composes typed owner APIs (`Brain`, `Router`, `Worker`, `Shield`) for human inspection, review workflows, and supervised development without owning domain state or security authority:

- **Zero direct SQL**: Forge accesses upstream data exclusively through authenticated gRPC/SDK clients (such as `BrainAdminClient` in `forge/data/brain_admin_client.py`) and never opens service SQLite files or PostgreSQL tables directly.
- **Bounded per-domain views**: Observability is split into bounded application queries (Graph Journey, UDB `DebugCase` views, Context Lineage across `BrainCell` → `BrainSynapse` → `BrainEngram`, Worker Operations, TestMan Evaluation Workspace, and metadata-only Security/Tenant evidence) rather than a single platform-wide union or generic event ledger.
- **Review is evidence, not execution authority**: Forge Review Queues record append-only human verdicts bound to exact subject and `NeuroPath` digests. A Forge review approval never self-mints a Shield `EffectAuthorizationDecision`, alters `WorkerTestMan` metrics, or activates runtime artifacts directly; downstream target owners (`Shield`, `Brain`, `Router`) independently verify receipts before acting.
- **Ciphertext and secret opacity**: Today Forge inspects metadata and redacted trace/evidence views returned by Brain/Shield RPCs without holding keys or decrypting payloads. Planned ADR-0015 external-object views (`EncryptedExternalObjectRef` records and signed object-protection receipts) will follow the same metadata-only boundary once ADR-0015 external offload is implemented.

> [!IMPORTANT]
> - INV-FORGE-SERVICE-ISOLATION: ContextForge accesses upstream data exclusively through authenticated gRPC/SDK clients (such as [`BrainAdminClient`](../../services/forge/src/contextunity/forge/data/brain_admin_client.py)) and shared `contextunity.core` contracts (including [`calculate_model_cost`](../../packages/core/src/contextunity/core/pricing.py) in `dashboard/pages/cost.py`) without opening peer databases directly or importing peer services (enforced by `ARCH-FORGE-ISOLATION` in `.acdd/lint/rules.yaml`), and never acts as a token minter, effect-authorization allow source, or autonomous promotion authority.

## Web surface security

> [!IMPORTANT]
> - INV-FORGE-SAFE-REDIRECT: Post-login redirects accept only same-origin relative paths after full percent-decoding in [`_safe_next_path`](../../services/forge/src/contextunity/forge/auth/login.py); backslash, control-character, whitespace, scheme-bearing, and authority-bearing targets (including a decoded leading `//`) fall back to `/`.
> - INV-FORGE-STATE-CHANGE-PROTECTED: [`ForgeWebSecurityMiddleware`](../../services/forge/src/contextunity/forge/auth/web_security.py) rejects every unsafe-method request without a valid session CSRF token (including `/login/` and `/logout/`, with no Authorization-header exemption), logout is `POST`-only, and every HTML response carries a nonce-based `Content-Security-Policy` without `unsafe-inline` or `unsafe-eval` scripts.
> - INV-FORGE-SINGLE-POSTURE-GUARD: [`resolve_http_posture`](../../services/forge/src/contextunity/forge/config.py) resolves bind host, TLS mode, and `https_only` from `ForgeConfig` once, and both [`create_app`](../../services/forge/src/contextunity/forge/app.py) (`uvicorn contextunity.forge.app:app`) and the CLI entry point refuse a non-loopback host without `native` or `proxy` TLS outside explicit `local-dev-plaintext`.
> - INV-FORGE-SINGLE-ASYNC-AUTH-VERIFIER: Every Forge HTTP credential passes [`resolve_context_token_from_bearer`](../../services/forge/src/contextunity/forge/auth/operator_bearer.py), which checks the signature, a finite unexpired `exp_unix`, the project binding, and revocation, and fails closed when a required revocation check cannot reach Redis. On a path that requires authentication, a request that presents an `Authorization` or `X-Context-Token` header is judged by that one credential alone; a browser session is neither used nor changed (enforced in part by `AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER`).
> - INV-FORGE-HONEST-MACHINE-AND-CHART-OUTPUT: `contextunity-forge` commands write `--json` output through [`emit_json`](../../services/forge/src/contextunity/forge/cli/_output.py) as raw stdout JSON, [`chart_data_payload`](../../services/forge/src/contextunity/forge/dashboard/pages/builders.py) returns only `labels` and the measured `total` per hour, and every external script tag in served HTML carries the Subresource Integrity digest from `PINNED_SCRIPTS`: Forge templates write it, and [`pin_script_integrity`](../../services/forge/src/contextunity/forge/auth/web_security.py) adds it to the tags GridViewSpec renders and clears each external script URL in the `#grid-view-config` runtime config that no pinned tag on the page loads.
> - INV-FORGE-PREFS-TRANSACTION-ISOLATION: [`SqlitePrefs`](../../services/forge/src/contextunity/forge/dashboard/host.py) runs each operation as one autocommitted statement under its lock, so a failed write is rolled back before the next operation and can never be committed by it (connection mode enforced by `ARCH-FORGE-SQLITE-AUTOCOMMIT`).

GridViewSpec browser code inserts a script only for a runtime config URL that no tag on the page
loads. After `pin_script_integrity`, only same-origin URLs are left there.

## Key symbols and inputs/outputs

```mermaid
flowchart LR
  Browser["Operator Browser"] --> ASGI["Starlette Dashboard (lifespan, healthz, routes)"]
  Operator["Operator Shell"] --> CLI["contextunity-forge CLI"]
  ASGI --> Client["BrainAdminClient + Core SDK Clients"]
  CLI --> Client
  Client --> Peers["Brain / Router / Worker / Shield gRPC"]
```

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`lifespan`](../../services/forge/src/contextunity/forge/app.py) | Forge ASGI lifecycle manager | Starlette app startup/shutdown -> registers/unregisters Forge HTTP runtime |
| [`resolve_http_posture`](../../services/forge/src/contextunity/forge/config.py) | Single Forge HTTP serving-posture guard | `ForgeConfig` (`FORGE_HTTP_HOST`, `FORGE_HTTP_TLS_MODE`, cert/key, session secret, bootstrap bearer) -> frozen `ForgeHttpPosture` (bind host, `https_only`, TLS files) or `ConfigurationError` |
| [`create_app`](../../services/forge/src/contextunity/forge/app.py) | Forge ASGI app factory (module-level `app` for `uvicorn contextunity.forge.app:app`) | Resolved posture -> Starlette app whose session and CSRF cookies follow `https_only`; refused posture fails construction |
| [`healthz`](../../services/forge/src/contextunity/forge/app.py) | HTTP liveness probe | `GET /healthz` -> `200 OK` `JSONResponse` |
| [`ForgeWebSecurityMiddleware`](../../services/forge/src/contextunity/forge/auth/web_security.py) | CSRF, CSP nonce, and HTML security headers (between `SessionMiddleware` and `ForgeAuthMiddleware`) | Unsafe-method request + session CSRF token vs `X-CSRFToken` header or `csrf_token` form field -> pass or `403 CSRF_FAILED`; HTML response -> `Content-Security-Policy` (per-request script nonce, no `unsafe-inline` scripts), `nosniff`, `Referrer-Policy`, mirrored `csrftoken` cookie |
| [`ForgeAuthMiddleware`](../../services/forge/src/contextunity/forge/auth/middleware.py) | Authentication and permission gate for every path except `/healthz`, `/login/`, `/logout/`, and `/static/` | Header credential, else browser session -> verified token on the request, `401`, or a `/login/` redirect for an HTML page request without a header; missing `admin:read` (safe methods and `/grid/preferences/`) or `admin:write` (every other unsafe method) -> `403` |
| [`login_routes`](../../services/forge/src/contextunity/forge/auth/login.py) | Dashboard login/logout | `GET`/`POST /login/` (CSRF form field, `next` accepted only as a same-origin path after full percent-decoding, else `/`; success rotates the CSRF token) and `POST /logout/` only |
| [`BrainAdminClient`](../../services/forge/src/contextunity/forge/data/brain_admin_client.py) | Authenticated Brain admin gRPC client | Operator bearer + bounded query args -> Brain traces, memory, and UDB views |

## ForgeLibrarian and documentation-as-memory

`ForgeLibrarian` orchestrates continuous documentation synchronization and drift detection (additions, edits, renames, deletions, and source-hash mismatches across docs, ADRs, `.proto` contracts, and config schemas) exclusively through canonical `_doc` `BrainCell` APIs (`IngestDocument`, `DeleteDocument`, `SearchCells`). It introduces no duplicate documentation database or competing MCP search authority.

## Self-evolving platform loop and `NeuroPath`

ContextUnity separates read-only architectural assistance, candidate generation, sandbox verification, human review, and target activation across distinct service owners:

1. **Headless Lab read kernel (`B-101`)**: default-off CLI/MCP read-only memory kernel indexing allowlisted blueprints into `_doc` `BrainCells` (`scope_path = system.blueprints.*`) and answering source-linked Graph-First queries without proposing patches or mutating state.
2. **Candidate generation with Immune Memory Recall (`R-301` `RouterArchitect`)**: queries existing governed `BrainEngrams` (durable `Procedure BrainEngram` recall arrives with `B-202` in 0.13), active `UDB` `DebugCase` anti-patterns, and low-Q `BrainSynapse` paths before emitting immutable `ArtifactCandidateRef` and `TaskDagPlanCandidate` proposals plus `NeuroPath` Checkpoint 1 (`generated`) with zero auto-registration or execution.
3. **Deterministic classification (`S-202` Shield `Constitution`)**: inspects candidate plans, patches, and scripts via deterministic rule/AST checks (`allow_sandbox | require_human_review | deny`), locking policy- or auth-touching changes to human review (`NeuroPath` Checkpoint 2).
4. **Isolated execution & evaluation (`W-102` `WorkerSandman` + `W-201`/`W-202` `WorkerTestMan`)**: runs classified candidates in ephemeral sandboxes and produces immutable `TestRunRecord` / `EvaluationSummary` bundles (`NeuroPath` Checkpoint 3).
5. **Supervised review, Q-feedback & Lab Mode (`F-201` / `F-202`)**: Forge Review Queues record append-only human verdicts (`NeuroPath` Checkpoint 4) and emit Brain `ReportOutcomeObservation` Q-feedback; Forge Lab Mode wraps coding-agent adapters inside `ContextToken`-scoped worktrees and packages high-Q `Procedure BrainEngrams` + recurring `UDB` patterns into candidate manifest/template workflow diffs.
6. **Target-owner promotion & HITL activation (`B-202` / `F-202` / `B-501`)**: `Brain` promotes governed procedure `BrainEngrams` (auto-recalled on subsequent runs), `F-202` syncs human-approved manifest diffs to `Shield`/`Router`, and `Router`/`Shield` gate `seed:*` installations only after independently verifying the complete `NeuroPath` receipt chain.

### Governed `lab://` MCP resource scheme

Lab tools expose read-only context over canonical owner APIs through closed `lab://` URIs (unknown schemes and path escapes fail closed):

| URI pattern | Backing owner | Purpose |
|---|---|---|
| `lab://docs/{package}` | Brain `_doc` | Cached external package/framework documentation |
| `lab://blueprints/{id}` | Brain `_doc` (`system.blueprints.*`) | Indexed ContextUnity architecture, ADR, and milestone sections |
| `lab://experience/{pattern}` | Brain `BrainSynapse` | High-Q positive experience patterns |
| `lab://negative/{fault_class}` | Brain UDB / low-Q `BrainSynapse` | Recurring fault cases and negative experience |
| `lab://engram/{engram_id}` | Brain `BrainEngram` / `Engram View` | Compiled doctrine and procedures |
| `lab://step0/{module_path}` | ACDD / Forge code-map & `_doc` | Structural module ownership and seam summary |
| `lab://review/{review_id}` | Forge Review Queues | Candidate proposal and evaluation evidence bundle |
| `lab://audit/{finding_id}` | Brain `_audit` + Shield signature | Signed derived audit finding |

## Verification

Use [TESTS.md](../../TESTS.md) for the Forge owner suite and process tests. Use [operator authentication](../reference/operator-auth.md) for dashboard and CLI credentials.
