# ContextZero — Agent Instructions

Privacy Proxy: PII anonymization, persona engine, LangGraph privacy pipeline, gRPC service, and ephemeral encryption.

**License**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `services/zero/`
- **Run**: `uv run contextzero serve` (gRPC on port 50053)
- **Tests**: `uv run --package contextunity-zero pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/zero/
├── __main__.py          # Entrypoint
├── cli.py               # CLI (Typer): `contextzero serve`
├── config.py            # ZeroConfig (pydantic-settings, CU_ZERO_ prefix)
├── anonymizer.py        # Anonymizer — mask/unmask pipeline
├── persona.py           # PersonaEngine, PersonaTemplate, Persona
├── middleware.py         # PrivacyMiddleware — Router integration contract
├── proxy.py             # ProxyService — session management, per-call rule merging
├── graph.py             # LangGraph privacy pipeline (8 nodes)
├── qa.py                # QA / BulkRunner batch testing
├── schemas.py           # Request/response schemas
├── brain_token.py       # Brain token utilities
│
├── masking/             # PII masking subsystem
│   ├── config.py        # MaskingConfig, EntityRule
│   ├── defaults.py      # DEFAULT_MASKING_CONFIG (built-in UA + int'l rules)
│   ├── masker.py        # PIIMasker (text + DataFrame masking)
│   ├── unmasker.py      # PIIUnmasker (token → real value restoration)
│   ├── store.py         # MappingStore (session-scoped token vault, SQLite)
│   ├── scanner.py       # PostMaskScanner (leak detection)
│   ├── encryption.py    # FernetBackend / PlaintextBackend
│   └── tokens.py        # TokenGenerator
│
└── service/             # gRPC service
    ├── server.py        # gRPC server setup
    ├── servicer.py      # ZeroServicer (RPC implementations)
    └── interceptors.py  # gRPC interceptors

masking/rules/
└── defaults.yaml        # YAML-driven PII detection rules (no Python deploy needed)
```

## Strict Boundaries
- **Ephemeral by Default**: Session keys in RAM only, destroyed with `DestroySession`. Never persisted.
- **Zero Trust**: NO PII touches external services. Shield DETECTS, Zero MASKS.
- **Consumer-Configurable**: Each project defines its own PII rules via `entity_rules` in Anonymize payload.
- **Pluggable Encryption**: `PlaintextBackend` for dev, `FernetBackend` (AES-256) for production.
- **Rule Updates via YAML**: `masking/rules/defaults.yaml` — add PII patterns without Python redeploy.
- **Fail Secure**: If anonymization fails, the request is blocked (not passed through).

## gRPC RPCs

| RPC | Description |
|-----|-------------|
| `Anonymize` | Mask PII in input (with optional per-call entity_rules) |
| `Deanonymize` | Restore original values from tokens |
| `ScanPII` | Scan text for PII entities (detection only) |
| `ProcessPrompt` | Full anonymize → LLM → deanonymize pipeline |
| `DestroySession` | Wipe session AES keys from RAM |
| `GetStats` | Privacy metrics |

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_ZERO_ENABLED` | `false` | Enable privacy proxy globally |
| `CU_ZERO_ANONYMIZE_OUTBOUND` | `true` | Mask PII before LLM calls |
| `CU_ZERO_RESTORE_INBOUND` | `true` | Unmask PII in LLM responses |
| `CU_ZERO_PERSONA_ENABLED` | `false` | Enable persona injection |
| `CU_ZERO_DEFAULT_PERSONA` | `neutral` | Default persona template |
| `CU_ZERO_SESSION_KEY_TTL_SECONDS` | `3600` | Ephemeral AES-256 key TTL |
| `CU_ZERO_AUDIT_ENABLED` | `true` | Log anonymization events |

## Golden Paths

### Adding a PII Entity Rule
1. Add rule to `masking/rules/defaults.yaml` with `entity_type`, `prefix`, `pattern`
2. Rules auto-loaded into `DEFAULT_MASKING_CONFIG` at startup
3. Add tests in `tests/test_masking.py`
4. No Python code changes needed

### Adding a Persona Template
1. Define `PersonaTemplate` in `persona.py` with `name`, `display_name`, `system_prompt`, `traits`, `language`
2. Register in `PersonaEngine` builtin templates
3. Add tests in `tests/test_persona.py`

### Modifying the Privacy Graph
1. Edit `graph.py` — 8-node pipeline: session_init → anonymize → leak_check → persona_inject → forward_to_llm → deanonymize → audit → session_cleanup
2. Maintain the node ordering (leak_check must follow anonymize)
3. Add tests in `tests/test_graph.py`

### Adding a gRPC RPC
1. Add to `zero.proto` in `packages/core/protos/` — append only
2. Run `uv run python scripts/build_protos.py`
3. Implement handler in `service/servicer.py`
4. Add conformance test

## Further Reading
- [Astro Docs: ContextZero](../../docs/website/src/content/docs/zero.mdx)
- [Security Model Skill](../../.agents/skills/enforce-security-model/SKILL.md)
