# ContextShield — Agent instructions

Security layer: AI Firewall, Policy Engine, compliance checker, audit trail, and token signing backends.

**License Context**: This service operates under the **Paid Commercial Enterprise Service 🔒**.

## Navigation & Entry
- **Workspace**: `services/contextshield/`
- **Tests**: run `uv run --package contextshield pytest` from the monorepo root.

## Architecture Context (Current Code State)
- **AI Firewall (`firewall/`)**: Central validation framework. 
  - `pii.py`: Contains the `PIIValidator`. Unlike ContextZero (which masks), Shield **detects and blocks** requests containing PII based on a configured `Severity` (e.g., `Severity.HIGH`).
  - **Rules**: PII patterns are dynamically loaded from `firewall/rules/pii.yaml`. The `PIIValidator` takes an optional `rules_path` allowing dynamic tenant-specific rule sets without Python redeploys.
  - **Presidio**: Optional ML integration (Strategy 2) alongside fast Regex matching (Strategy 1).
- **Security Primitives**:
  - `policy.py` — PolicyEngine with composable conditions (Permission, Tenant, Operation).
  - `signing/` — Ed25519 and KMS signing backends verifying `ContextToken`.
- **Relationship with Zero**: The system flows as: **Shield DETECTS → Zero MASKS → Router EXECUTES → Zero UNMASKS**.

## Documentation Strategy
When modifying or extending this service, update documentation strictly across these boundaries:
1. **Technical Specifications**: `services/contextshield/contextshield-fulldoc.md`. Document any new Validator implementations, YAML schema additions, or new cryptographic backends here.
2. **Public Website**: `docs/website/src/content/docs/shield/`. Keep high-level features mapped to enterprise compliance value props.
3. **Plans & Architecture**: `plans/shield/` (E.g., migrating `firewall/` to Rust).

## Rules specific to ContextShield
- Any change to validation logic must preserve sub-millisecond overhead times for the regex fallback strategy.
- Run `uv run pytest services/contextshield/tests/` to verify firewall checks.
- Adhere to the `ContextUnit` envelope protocol for any gRPC interception.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
- `rules/contextshield-rules.md` (Specific constraints for the **contextshield** domain)
