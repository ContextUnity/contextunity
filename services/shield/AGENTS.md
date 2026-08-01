# ContextShield — Agent Instructions

Security layer: AI Firewall, Policy Engine, PKI & token signing, compliance auditing, gRPC service, and secret management.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & Execution

Run from monorepo root (`contextunity/`) unless noted.

| Task | Command |
|------|---------|
| Workspace | `services/shield/` |
| Run | `uv run python -m contextunity.shield` |
| Tests | `uv run --package contextunity-shield pytest services/shield/tests` |
| Lint | `cd services/shield && uv run ruff check src tests` |
| Types (shield scope) | `uv run basedpyright services/shield/src/contextunity/shield --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Core guards (interceptors / metadata) | [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) |

## Type hardening & skills

gRPC metadata must accept `tuple`, `list`, and `grpc.aio.Metadata` (see `test_security.py` / §8.1). Token fields come from `ContextToken`, never from payload identity keys.

| Trigger | Skill |
|---------|-------|
| New security feature / policy surface / auth flow | **`contextunity-acdd`** → security reference |
| Typing, JSON/gRPC, secrets payloads, basedpyright | **`contextunity-acdd`** → contract-boundaries + testing references |
| Interceptors, scopes, policy | **`contextunity-acdd`** → security reference |
| Core crypto / tokens | Core invariants + **`contextunity-acdd`** contract boundaries |
| Bug / regression | `diagnose` |
| Implementation loop (Red-Green after ACDD or small fix) | `tdd` |

Workflows: [ContextUnity ACDD](../../.agents/skills/contextunity-acdd/SKILL.md), [contract-boundaries reference](../../.agents/skills/contextunity-acdd/references/contract-boundaries.md). Monorepo: [AGENTS.md](../../AGENTS.md).

## Platform Invariants
Follow `packages/core/AGENTS.md` for proto and exception rules. In this service:
- **Config**: use `SharedSecurityConfig` / Shield config models — no bare `os.getenv()` or `os.environ`.
- **Exceptions**: inherit `contextunity.core.exceptions.ContextUnityError`.
- **Crypto/tokens**: use `contextunity.core.token_utils` and Shield KMS backends — no inline HMAC or encryption.

## Strict Boundaries & Security Invariants
1. **Secure by Default**: Default deny, fail-closed. No opt-out. Policy evaluation failures must result in immediate `PERMISSION_DENIED`.
2. **Token-Centric Execution**: All authorization decisions are derived solely from the signature and fields of `ContextToken`. Payloads must never declare user identity fields.
3. **KMS Cryptographic Isolation**: Private signing keys MUST be encrypted at rest using a hardware security module (HSM), Cloud KMS, or a local Fernet backend keyed by `SHIELD_MASTER_KEY`.
4. **Secret Management Boundaries**: Shield acts as the vault manager. API keys, DB credentials, and external tokens are stored encrypted and only retrieved by authorized services via token validation.
5. **Prompt Namespace Contract**: `{project}/prompts/{node}` reads require coarse `shield:secrets:read`, tenant scope, verified `project_id`, and `agent_id=node:{project}:{node}`. Do not require per-prompt read/write scopes.
6. **Jailbreak and PII Detection**: Shield intercepts prompts to scan for prompt injections, jailbreaks, and PII. Shield detects and flags PII, while Router handles PII masking.
7. **Sub-millisecond Performance**: All prompt regex filters and signature evaluations MUST complete in under 1ms to prevent blocking the LLM gateway pipeline.
8. **Project ID Format**: Project IDs must follow the pattern `[a-z0-9][a-z0-9_-]{0,62}`. Delimiters (like colons) are strictly forbidden to prevent token spoofing.
