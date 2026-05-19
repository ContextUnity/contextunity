# Source Authority Stack

In the ContextUnity ecosystem, multiple sources of truth exist: architecture documents, planning checklists, legacy code, and protobuf contracts. When these sources disagree, this **Source Authority Stack** dictates which source wins.

## 1. The Stack (Highest to Lowest Priority)

1. **The Ecosystem Manifesto & Canonical Vocabulary** (`docs/naming/canonical_vocabulary.md`, `docs/architecture/legacy_to_canonical_bridge.md`)
   * *Why:* This is the final agreed-upon target state. If code or old plans contradict the canonical vocabulary, the canonical vocabulary wins.

2. **Phase Documents & Milestones** (`planner/roadmap/phase-XX/phase-XX.md`, `planner/roadmap/phase-XX/milestone.md`)
   * *Why:* These define the scope and hard boundaries of the current execution phase.

3. **Active Plans** (`planner/plans/active/`)
   * *Why:* These contain the agreed-upon technical execution steps for the current feature or refactor.

4. **gRPC Protobuf Contracts** (`packages/core/protos/`)
   * *Why:* The `.proto` files define the strict boundaries between microservices. If Python code disagrees with a `.proto` file, the `.proto` file wins until formally updated.

5. **Current Code Implementation** (`packages/`, `services/`, `extensions/`)
   * *Why:* The actual code is the ground truth of what *is*, but it is the least authoritative on what *should be* (due to legacy debt).

## 2. Conflict Resolution Rule

If you discover a conflict while working:
1. **Stop and Escalate:** Do not guess. If an active plan contradicts a Phase milestone, ask the user for clarification.
2. **Never blindly trust legacy code:** If the code uses a term like `knowledge_nodes`, but the bridge document says `BrainCell`, the bridge document wins. Do not propagate legacy terms.
