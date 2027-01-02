# ContextShield — Agent Instructions

Security service: AI firewall scans, encrypted secret store, per-project PKI and session tokens, token revocation, and trace-artifact protection over gRPC.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & Execution

Run from monorepo root (`contextunity/`) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/shield/` |
| Run | `uv run python -m contextunity.shield` |
| Tests | [`TESTS.md`](../../TESTS.md) |
| Lint | `cd services/shield && uv run ruff check src tests` |
| Types (shield scope) | `uv run basedpyright services/shield/src/contextunity/shield --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Core guards (interceptors / metadata) | [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) |

## Components

Paths are relative to `services/shield/src/contextunity/shield/`.

| Path | Owns |
|------|------|
| `service/server.py`, `service/interceptors.py` | Server startup, RPC permission map, and bearer verification |
| `service/shield_service.py` | RPC entry points, tenant resolution, and wiring from `ShieldConfig` |
| `service/handlers/secrets.py` | Secret path rules, secret authorization, and `PutSecret` |
| `service/handlers/pki*.py` | `IssueSessionToken`, `SyncProjectPolicy`, `GetProjectPublicKey`, and `RotateProjectKey` |
| `service/trace_artifact_authorization.py`, `trace_artifact_protector.py` | Identity-bound `Encrypt` and `Decrypt` of trace artifacts |
| `firewall/` | Scan size limit, prompt-injection, jailbreak, PII, and RAG validators |
| `secrets/` | Secret backends: encrypted SQLite, and in-memory storage for `DEV_MODE` |
| `db/` | Project keys, admin credentials, policy ceilings, and worker-thread SQLite access |
| `key_derivation.py` | Master-key validation and purpose keys |
| `token_hash.py` | Admin-token hashing |
| `revocation.py`, `redis_access.py` | Redis-backed session revocation and project epochs |
| `config.py`, `exceptions.py` | `ShieldConfig` and the typed error hierarchy |
| `cli.py`, `admin.py`, `forge_provisioning.py` | `contextshield` commands, key rotation, and the remote admin client |

## Type hardening & skills

gRPC metadata must accept `tuple`, `list`, and `grpc.aio.Metadata` (see `packages/core/tests/test_security.py` / [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md)). Token fields come from `ContextToken`, never from payload identity keys.

| Trigger | Skill |
|---------|-------|
| New security feature / policy surface / auth flow | `security-implementation` |
| Typing, JSON/gRPC, secrets payloads, basedpyright | [type boundaries](../../docs/architecture/type-boundaries.md) + `core-contract-change` + [`TESTS.md`](../../TESTS.md) |
| Interceptors, scopes, policy | `security-implementation` |
| Core crypto / tokens | `core-contract-change` + [type boundaries](../../docs/architecture/type-boundaries.md) |
| Bug / regression | `close-review-findings` |
| Tests authoring/refactoring | `test-suite-rules` |

Workflows: [type boundaries](../../docs/architecture/type-boundaries.md), [`TESTS.md`](../../TESTS.md), and `security-implementation`. Monorepo: [AGENTS.md](../../AGENTS.md).

## Platform Invariants
Follow `packages/core/AGENTS.md` for proto and exception rules. In this service:
- **Config**: use `SharedSecurityConfig` / Shield config models — no bare `os.getenv()` or `os.environ`.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **RPC failures**: raise a typed error from `exceptions.py`, or Core `SecurityError` for a denial, and let `grpc_error_handler` set the status. Do not call `context.abort` or return an `error` field in an OK response. Map new error codes in Core `grpc_error_classification.py`.
- **Crypto/tokens**: use `contextunity.core.token_utils` and `key_derivation.py` — no inline HMAC or encryption.

## Strict Boundaries & Security Invariants
1. **Secure by Default**: Default deny, fail-closed. No opt-out.
2. **Token-Centric Execution**: All authorization decisions are derived solely from the signature and fields of `ContextToken`. Payloads must never declare user identity fields.
3. **Encryption at Rest**: Outside `DEV_MODE`, private signing keys and secrets MUST be encrypted with their purpose key derived from `SHIELD_MASTER_KEY`.
4. **Secret Management Boundaries**: Shield acts as the vault manager. API keys, DB credentials, and external tokens are stored encrypted and only retrieved by authorized services via token validation.
5. **Prompt Namespace Contract**: `{project}/prompts/{node}` reads require coarse `shield:secrets:read`, tenant scope, verified `project_id`, and `agent_id=node:{project}:{node}`. Do not require per-prompt read/write scopes.
6. **Jailbreak and PII Detection**: Shield intercepts prompts to scan for prompt injections, jailbreaks, and PII. Shield detects and flags PII, while Router handles PII masking.
7. **Event Loop**: Run scans, key derivation, and SQLite work on worker threads. Keep scan patterns linear-time and scan input bounded by `SHIELD_SCAN_MAX_CHARS`.
8. **Project ID Format**: Project IDs must follow the pattern `[a-z0-9][a-z0-9_-]{0,62}`. Delimiters (like colons) are strictly forbidden to prevent token spoofing.
