---
title: "ContextUnity documentation index"
doc_type: guide
---

# ContextUnity documentation index

This directory documents the current `contextunity` repository. When sources
disagree, use this order:

1. Protobuf contracts, runtime code, configuration models, and tests.
2. Human-authored pages in this directory.
3. Historical evidence under [`audit/`](audit/). Generated context dumps are derived output.

## Start

- [Repository README](../README.md) — what ContextUnity is, quickstart, and repository map.
- [Glossary](naming/canonical_vocabulary.md) — coined terms with implemented/planned status.
- [Architecture index](architecture/index.md) — service boundaries and cross-service contracts.
- [Roadmap](roadmap.md) — release direction; domain specs, audits, and backlog live in [`specs/`](specs/README.md).

## Operate

- [Environment reference](environment.md) — environment variables and ports.
- [Operator authentication](reference/operator-auth.md) — operator credentials and sessions.
- [Runbooks](runbooks/README.md) — commands for local development, service operations, and deployment.
- [Local and production parity](architecture/local-prod-parity.md) — PATH L and PATH T placement.

## Extend

- [Manifest specification](architecture/manifest-specification.md) — `contextunity.project.yaml` schema.
- [Project and tenant registration](architecture/project-tenant-registration.md) — how projects register with the platform.
- [Router model extension guide](guides/router-model-extension-guide.md) — adding models and providers.
- [Extension boundaries](policy/extensions_boundary.md) and [platform boundary](architecture/platform-boundary.md) — what belongs in an extension.
- [Tenant policy](policy/tenant_policy.md) — tenant classification rules.

## Reference

- [Core contracts](architecture/core-contracts.md), [ContextUnit protocol](architecture/contextunit-protocol.md), and [type boundaries](architecture/type-boundaries.md).
- [Security model](architecture/security-model.md).
- [Rejected and legacy terms](naming/rejected_terms.md).

## Decisions

- [ADR index](adr/index.md) — accepted decisions. An ADR describes a decision, not necessarily a completed implementation.

## Contributor and agent process

- [Release process](development/release.md) — lockstep `vX.Y.Z` releases.
- [`TESTS.md`](../TESTS.md), [test failure recovery](testing/test-failure-recovery.md), [type checking](testing/type-checking.md), and [independent review](testing/independent-review.md).
- [Delivery readiness](architecture/delivery-readiness.md), [code quality](architecture/code-quality.md), and [testing standards](architecture/testing-standards.md).
- [Agent boundaries](boundaries/agent_boundaries.md) and [agent work contract](boundaries/agent_work_contract.md).
- [Testing procedures and templates](testing/) — phase gates, rollback, rescan, and boundary examples.
- [Documentation authoring rules](AGENTS.md) — frontmatter, invariants, and spec taxonomy.
- [Repository agent instructions](../AGENTS.md).

## Generated files

Do not edit `contextunity-llm-context/` by hand. `scripts/collect-llm-context.sh`
regenerates it from the repository root after source and documentation settle.
