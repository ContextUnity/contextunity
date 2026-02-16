# ContextZero — Agent instructions

Privacy layer: PII anonymization, persona engine, proxy service, LangGraph privacy subgraph.

- **Entry**: `services/contextzero/`
- **Key modules**:
  - `proxy.py` — ProxyService (session mgmt, per-call rule merging, anonymize/deanonymize)
  - `anonymizer.py` — Core anonymization engine
  - `masking/` — MaskingConfig, EntityRule, Masker, Unmasker
  - `masking/defaults.py` — DEFAULT_MASKING_CONFIG (built-in Ukrainian + int'l PII rules)
  - `persona.py` — PersonaEngine (built-in personas)
  - `graph.py` — LangGraph privacy subgraph (registered in Router dispatcher)
  - `middleware.py` — Request/response middleware
  - `qa.py` — Quality assurance for anonymization
  - `service/` — gRPC ZeroServicer (parses `entity_rules` from payload)
  - `config.py` — ZeroConfig
- **Tests**: `uv run --package contextzero pytest`
- **Docs**:
  - plans: `plans/zero/`
  - service reference: `services/contextzero/contextzero-fulldoc.md`
- **Trackers**:
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`
