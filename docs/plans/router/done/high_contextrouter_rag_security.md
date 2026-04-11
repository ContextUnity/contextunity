# Contextrouter RAG: Internal Authorization Architecture

## Overview

**Encapsulated Security Context** for `contextunity.router` RAG package. Decouples host authentication (JWT/OAuth) from internal agent authorization (ContextToken).

**Architecture**:
- **Host Layer**: Standard authentication (BFF, Cookies, JWT, OAuth)
- **Contextrouter Layer**: Internal authorization via ContextToken (zero-trust between agents)
- **ContextUnit Integration**: ContextToken validates against ContextUnit.security scopes for capability-based access control

**Security Model**: Prevents LLM hallucination attacks by cryptographically enforcing policies at agent boundaries.

---

## Architecture Flow

```
User → Host (authenticate) → contextunity.router (mint token) → Orchestrator (attenuate) → Agent (verify policy)
```

**Sequence**:
1. Host authenticates user, extracts context `{user_id, role, permissions}`
2. Host calls `contextunity.router.process(query, user_ctx=context)`
3. Entry point mints root ContextToken (signed with private key)
4. Orchestrator attenuates token for sub-agents (restricts permissions, adds TTL)
5. Agents verify token policies and ContextUnit.security scopes before executing tools
6. Response flows back through chain as ContextUnit instances

---

## Responsibilities

### Host Application (`apps/api`)
- Authenticate user (JWT/OAuth/Sessions)
- Extract user context from authenticated session
- Pass `user_ctx` dict to contextunity.router
- Provide a signing capability for Biscuit root tokens (see **Key Management** below)

### Contextrouter Package
- Mint root ContextToken from `user_ctx` at entry point
- Attenuate tokens when delegating to sub-agents
- Validate ContextToken against ContextUnit.security scopes
- Enforce capability-based policies in agents before tool execution
- Manage token lifecycle (TTL, expiration)

---

## Implementation Plan

### Phase 1: Core Infrastructure

**Dependencies**:
```toml
# packages/contextunity.router/pyproject.toml
dependencies = [
    "biscuit-auth>=0.5.0",  # Python Biscuit (Rust bindings)
]
```

**Key Components**:
- `contextunity.router/security/token_builder.py` - High-level Python API (abstracts Datalog)
- `contextunity.router/security/policies.py` - Datalog policy definitions
- Update `invoke_agent()` and `stream_agent()` to mint tokens
- Update orchestrator to attenuate tokens for agents

**Key Management (Security-by-Design)**:
- **No raw private keys in repo** and avoid “paste a key into env vars” as a default.
- Support key rotation via `kid` (key id) and multi-key verification.
- Development may use ephemeral keys, but **production must fail fast** if a stable signing configuration is not provided.
- **Enterprise** key/secrets posture (KMS/HSM-backed signing, Secret Manager) is defined in `security/high-enterprise-security-controls.md`.

**Configuration (high level)**:
- `CU_ROUTER_DEBUG=0/1` — toggles safe debug logs (must not leak token contents).
- `CU_ROUTER_SIGNING_BACKEND=kms|local` — backend selection.
- `CU_ROUTER_SIGNING_KEY_ID=<kid>` — references a key id (not the key material).

**API Design**:
```python
# High-level API (no raw Datalog)
token = root_token.restrict(
    readonly=True,
    ttl_seconds=30,
    allowed_operations=["read"],
    resource_scope="database:users"
)

# Zero-config for development
rag = contextunity.router()  # Auto-generates ephemeral key

# Production
rag = contextunity.router(private_key=os.getenv("CU_ROUTER_PRIVATE_KEY"))
```

### Phase 2: Developer Experience

**High-Level Python API**:
- Fluent interface: `token.restrict()`, `token.allow_operation()`, `token.set_ttl()`
- Type hints and validation
- Translates to Datalog internally
- File: `contextunity.router/security/token_builder.py`

**Zero-Config Mode**:
- Auto-generate Ed25519 key if `private_key=None`
- Log warning: "Using ephemeral key - not suitable for production"
- Enable instant testing without configuration

**Debug Mode**:
- `debug=True` parameter or `CU_ROUTER_DEBUG=1` env var
- Human-readable token failure messages
- Structured logging (JSON) for observability
- Example: "Token verification failed: Time limit exceeded (100s over limit)"

**Environment Variable Support**:
- Auto-load from `CU_ROUTER_PRIVATE_KEY` if not provided
- Support `CU_ROUTER_PRIVATE_KEY_PATH` for file-based keys
- Document Kubernetes Secret mounting pattern

### Phase 3: Token Lifecycle

**Token TTLs**:
- Root token (user request): 5 minutes (matches request timeout)
- Agent tokens: 30 seconds (short-lived, no revocation needed)
- Strategy: Short TTLs eliminate need for revocation lists

**Token Attenuation**:
- Orchestrator creates restricted tokens for sub-agents
- Restrictions: readonly, time-bound, operation-specific, resource-scoped
- Example: Database agent gets read-only token with 30s TTL

**Policy Enforcement**:
- Each agent verifies token before executing tools
- Datalog policies defined per agent type
- Failures logged with debug context

### Phase 4: Integration

**Host Application Changes** (`apps/api`):
1. Implement JWT authentication (replace `X-Username` header)
2. Extract user context: `{id, role, permissions, tenant_id}`
3. Pass context to contextunity.router: `invoke_agent(..., user_ctx=context)`
4. Provide private key during initialization

**Integration Recipes**:
- `recipes/fastapi_integration.py` - FastAPI + JWT example
- `recipes/langchain_integration.py` - LangChain wrapper
- `recipes/cli_integration.py` - CLI tool example
- Each recipe: copy-paste ready, fully functional, includes tests

### Phase 5: Documentation

**Security-First Documentation**:
- Lead with threat model (LLM hallucination attacks)
- Explain why complexity is necessary (defense in depth)
- Include attack scenarios (e.g., `DROP TABLE` via SQL agent)
- Link to OWASP LLM Top 10

**Performance Documentation**:
- Token minting: <1ms (Rust core, Ed25519)
- Token verification: <0.5ms (Rust core)
- Token attenuation: <0.5ms (Rust core)
- LLM latency: 1-5 seconds (dominates)
- Conclusion: Cryptographic overhead <0.1% of total request time

---

## Security Rationale

**Threat Model**: LLM hallucination and prompt injection attacks can cause agents to execute unauthorized actions (e.g., `DROP TABLE`, access unauthorized data, bypass rate limits).

**Solution**: Biscuit tokens enforce policies cryptographically. Even if LLM is compromised, agents verify tokens independently. Token attenuation limits damage scope.

**Benefits**:
- Zero-trust between agents
- Defense in depth (host compromise doesn't bypass internal policies)
- Cryptographic traceability (audit trail)
- Platform-agnostic (works in CLI, API, Telegram)

**Trade-offs**:
- Complexity (mitigated by high-level API)
- Learning curve (mitigated by recipes and documentation)
- Performance overhead (negligible: <1ms vs seconds for LLM)
- Less mature ecosystem than JWT (but sufficient for use case)

---

## Migration Strategy

**Phase 1**: Host Authentication
- Implement JWT in `apps/api` (python-jose)
- Replace `X-Username` header
- Set httpOnly cookies

**Phase 2**: Context Passing
- Extract user context from JWT
- Pass `user_ctx` to contextunity.router
- Maintain backward compatibility

**Phase 3**: Biscuit Integration
- Add biscuit-auth dependency
- Implement token minting at entry points
- Add basic Datalog policies
- Test token verification

**Phase 4**: Token Attenuation
- Implement attenuation in orchestrator
- Create restricted tokens for agents
- Add time-bound and operation restrictions

**Phase 5**: Testing & Hardening
- Security audit of policies
- Performance testing
- Integration testing
- Documentation updates

---

## Implementation Checklist

**Core Infrastructure**:
- [ ] Add `biscuit-auth` dependency
- [ ] Create `contextunity.router/security/token_builder.py` (high-level API)
- [ ] Create `contextunity.router/security/policies.py` (Datalog definitions)
- [ ] Update `invoke_agent()` to mint root token
- [ ] Update `stream_agent()` to mint root token
- [ ] Update orchestrator to attenuate tokens

**Developer Experience**:
- [ ] Implement zero-config mode (ephemeral keys)
- [ ] Implement debug mode (verbose logging)
- [ ] Add environment variable support
- [ ] Create integration recipes (FastAPI, LangChain, CLI)

**Documentation**:
- [ ] Security rationale section (threat model)
- [ ] Performance benchmarks
- [ ] Integration guide
- [ ] API reference

**Testing**:
- [ ] Unit tests for token minting/attenuation
- [ ] Integration tests for agent policy enforcement
- [ ] Performance benchmarks
- [ ] Security audit

---

## Configuration

```bash
# Required (production)
CU_ROUTER_PRIVATE_KEY=<ed25519-private-key>

# Optional
CU_ROUTER_DEBUG=0  # Enable verbose token failure logging
CU_ROUTER_PRIVATE_KEY_PATH=/path/to/key  # File-based key loading
```

**Key Generation**:
```bash
openssl genpkey -algorithm Ed25519 -out private_key.pem
```

---

## Standards Compliance

✅ Zero-Trust Architecture Principles
✅ Defense in Depth
✅ Least Privilege (via attenuation)
⚠️ Not a standard (unlike JWT RFC 7519)
⚠️ Requires custom policy definitions

---

## References

- [Biscuit Specification](https://www.biscuitsec.org/)
- [Biscuit Python Library](https://github.com/biscuit-auth/biscuit-python)
- [Datalog Tutorial](https://www.biscuitsec.org/docs/datalog)
- [OWASP Zero Trust Architecture](https://owasp.org/www-community/Zero_Trust_Architecture)
- [OWASP LLM Top 10](https://owasp.org/www-project-top-10-for-large-language-model-applications/)
