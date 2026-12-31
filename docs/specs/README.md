---
title: "Component Specifications (docs/specs/)"
doc_type: guide
---

# Component Specifications (`docs/specs/`)

Domain-scoped `SpecDocument` commitments in `docs/specs/` define the `0.6 → 0.14`
parallel execution DAG across ContextUnity packages and services.

## Collections and Ownership

| Collection | Directory | Prefixes | `roadmap` | Scope & Responsibilities |
| :--- | :--- | :--- | :--- | :--- |
| **`platform`** | `docs/specs/platform/` | `P` | `true` | Core types, token identity/verification, trace artifacts, CLI, SDK, Django adapter, test harnesses, infrastructure, and release gates |
| **`router`** | `docs/specs/router/` | `R` | `true` | Manifest routing, provider CLI subscriptions, Runtime hardening, dynamic DAGs, channels, ACP, RouterArchitect, economics, and ContextProjection |
| **`brain`** | `docs/specs/brain/` | `B` | `true` | Scope paths, CellEdges, Engrams, Headless Lab, governed lifecycle, ContextRank, ContextSnapshot, path-scope RLS, and ContextSeed |
| **`shield`** | `docs/specs/shield/` | `S` | `true` | ShieldVault PG, Ed25519/KMS signer, hardening, effect authorization, Constitution gate, shadow swap, and tenant lifecycle/erasure |
| **`worker`** | `docs/specs/worker/` | `W` | `true` | Execution kernel, Huey/Temporal parity, Strongman, Sandman, TestMan, Auditor, and autonomous candidate execution |
| **`forge`** | `docs/specs/forge/` | `F` | `true` | Forge service posture, lineage/UDB views, ForgeLibrarian, review queues, and supervised Lab Mode |
| **`backlog`** | `docs/specs/backlog/` | `BKL-*` (free) | `false` | Long-lived ideas, deferred designs, research spikes, and `0.15+` evolutionary capabilities (`.acdd/specs/backlog.yaml`) |
| **`audits`** | `docs/specs/audit/` | `AUD` | `false` | First-class codebase audit findings (`AUD-NNN-*.md`, `.acdd/specs/audit.yaml`) with mandatory `lint_guard`, `owner_spec`, and closure tracking |

Completed domain specifications are archived inside their collection's `archive/` directory (`docs/specs/<domain>/archive/`).

## Common Commands

- View dependency waves and release grouping: `acdd roadmap [--group-by release] [--ready] [--tasks]`
- Inspect a single domain track: `acdd roadmap --spec platform` / `--spec router` / `--spec backlog`
- Validate schemas, `protected_paths`, and DAG integrity: `acdd validate`
- Start an admitted specification: `acdd start <spec_path> --worktree`
- Run a structured codebase audit: `acdd start --goal "<scope>" --workflow audit`
