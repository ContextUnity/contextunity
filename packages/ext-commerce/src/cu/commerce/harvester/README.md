# harvester module

`harvester` provides project-agnostic ingestion primitives for raw supplier/catalog inputs.

## responsibilities

- parse source records into normalized structures
- validate required fields and schema constraints
- prepare handoff payloads for matching/enrichment stages

Project-specific connector behavior should be implemented in project repositories, not in this service module documentation.
