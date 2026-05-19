# ADR-0002: Manifest-First Architecture

## Status
Accepted

## Context
As the ecosystem scales with multiple projects and tools, wiring them together via ad-hoc Python code leads to brittle connections, scattered configuration, and opaque system behavior. We need a deterministic, declarative way to define how projects connect to the platform.

## Decision
We adopt a **Manifest-First Architecture**. Projects connect and configure their integration with the platform exclusively through a `contextunity.project.yaml` manifest file. 

## Alternatives considered
* Programmatic Python wiring (e.g., DSLs in code). (Rejected: difficult to statically analyze, harder for agents to modify safely, prone to hidden side-effects).
* Environment variables or separate JSON configs. (Rejected: too fragmented, lacks a unified declarative structure for graph behavior).

## Consequences
* Graph behavior, tool registration, and service connections enter the system through the manifest compiler.
* Ad-hoc Python wiring for core configuration is strictly forbidden.
* The manifest compiler becomes a critical system component enforcing architectural invariants (Phase 1).

## Non-goals
* Replacing all runtime logic with YAML (business logic still resides in Python).
* Forcing dynamic runtime state into static files.
