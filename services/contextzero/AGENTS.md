# ContextZero — Agent instructions

Privacy Proxy layer: PII detection, redaction (masking), persona engine, LangGraph privacy subgraph, and reverse anonymization.

**License Context**: This service operates under the **Paid Commercial Enterprise Service 🔒**.

## Navigation & Entry
- **Workspace**: `services/contextzero/`
- **Tests**: run `uv run --package contextzero pytest` from the monorepo root.

## Architecture Context (Current Code State)
- **Rules Engine (`masking/rules/defaults.yaml`)**: Zero loads default PII detection rules dynamically via `pyyaml` from YAML files. You do not hardcode PII Regex strings in Python anymore. To add new PII detection logic, simply update the YAML rules.
- **Config**: `MaskingConfig.from_yaml()` drives the core entity redaction.
- **Masking Subsystem (`masking/`)**: `Masker`, `Unmasker`, `Scanner`, and `EntityRule`.
- **Proxy Orchestrator (`proxy.py`)**: `ProxyService` manages sessions, merges per-call entity rules with defaults, and triggers the `masker` and `unmasker`. 
- **Graph (`graph.py`)**: Offers a LangGraph subgraph for integrating privacy checks inside the ContextRouter pipelines.
- **gRPC Service (`service/`)**: Exposes `Anonymize`, `Deanonymize`, `ScanPII`, etc., reading `entity_rules` explicitly from the incoming `ContextUnit` payload.

## Documentation Strategy
When modifying or extending this service, update documentation strictly across these boundaries:
1. **Technical Specifications**: `services/contextzero/contextzero-fulldoc.md`. Update this when adding new YAML capabilities, modifying PII entities, or changing proxy logic.
2. **Public Website**: `docs/website/src/content/docs/zero/`. For high-level updates reflecting new compliance features.
3. **Plans & Architecture**: `plans/zero/` (No active plans, meaning the service is stable).

## Rules specific to ContextZero
- Ensure new dependencies are added to `pyproject.toml` (e.g., `pyyaml`).
- Always run the 130+ unit tests if modifying masking logic: `uv run pytest services/contextzero/tests/`
- Inherit exceptions from `contextcore.exceptions`.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
