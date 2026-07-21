# ADR-0001: Agentic Swarm Ecosystem

## Status
Accepted

## Context
Phase 0 establishes the preflight doctrine to prevent architectural drift during the rebuilding of ContextUnity. The core premise of the system must be explicit before the implementation sequence (Phases 1-10) advances. We need a clear definition of what ContextUnity is, and who its primary actors are.

## Decision
ContextUnity is an **Agentic Swarm Ecosystem**: a governed runtime for agent swarms, memory, tools, policy, and human workspace. The platform is designed to let agents help build the platform itself, but only through bounded CLI/MCP/tool surfaces, auditable memory, and deterministic security gates.

## Alternatives considered
* Treating agents purely as external clients utilizing a traditional API. (Rejected: limits the ability for agents to participate in building and maintaining the ecosystem itself).
* Unrestricted self-modification by agents. (Rejected: unsafe, leads to rapid architecture degradation without boundaries).

## Consequences
* Core APIs must be stable, composable, auditable, and explicitly usable by both humans and agents.
* Every new feature or interface must consider the "agent-as-a-user" path.
* Bounded CLI/MCP/test tools must be maintained as first-class surfaces.

## Non-goals
* Creating a general-purpose artificial general intelligence (AGI).
* Providing unregulated code execution environments without governance or security bounds.
