# ContextCommerce service-agnostic roadmap

## scope

This roadmap defines reusable `contextunity.commerce` capabilities that apply across projects.

## phase 1: core data model

- Canonical product schema and validation contracts
- Supplier ingestion interfaces and normalization pipeline
- Product identity and deduplication primitives

## phase 2: enrichment and quality

- Attribute enrichment pipeline interfaces
- Classification and taxonomy mapping abstractions
- Audit trail model for automated and human-applied patches

## phase 3: integration contracts

- Generic outbound sync adapters and queue contracts
- Provider-neutral API and event contracts
- Access control and token propagation checks for service boundaries

## phase 4: governance

- Observability and traceability defaults
- Data retention and provenance policies
- Compatibility matrix for project adapters

## out of scope

- Project-specific channel logic
- Project-specific supplier naming
- Project-specific pricing and merchandising policies
