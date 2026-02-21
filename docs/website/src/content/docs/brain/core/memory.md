---
title: "Agent Memory System"
description: "How ContextBrain provides unified, persistent memory for AI agents (Episodic, Declarative, and Working Memory)."
---

**ContextBrain** provides a comprehensive memory architecture designed for fully autonomous AI agents over long-term interactions. It replaces ephemeral, stateless chatbot sessions with a unified memory governance model tightly integrated into the Postgres database.

## The Tripartite Memory Model

The architecture separates memory into three distinct systems, mimicking human cognitive patterns:

```mermaid
graph TD
    A[Agent Action / Chat] --> B[Working Memory]
    B -->|Periodic Reflection| C[Episodic Memory]
    B -->|Periodic Reflection| D[Declarative Memory]

    subgraph "Working Memory (Hot State)"
        B[wm:tenant:session:*]
    end

    subgraph "Episodic Memory (Events)"
        C[Table: episodic_events]
    end

    subgraph "Declarative Memory (Facts)"
        D[Table: user_facts]
    end
```

### 1. Working Memory (Hot State)
* **What**: Ephemeral, rapidly changing state during an active session (e.g., current active product, selected language, UI filters).
* **Storage**: Redis-backed (prefixed by `wm:{tenant_id}:{session_id}:*`). Redis exists strictly as a cache within Brain.
* **Retrieval**: Exact key-value lookups with 1-hour TTLs via the `BrainClient` SDK.
* **Client SDK**:
  ```python
  await brain.set_working_memory(tenant_id="acme", session_id="s1", key="prefs", value={"lang": "uk"})
  ```

### 2. Episodic Memory (Events & Interactions)
* **What**: Chronological records of significant events, conversations, and agent actions ("What happened", "What I did").
* **Storage**: Postgres `episodic_events` table (includes `event_type`, `summary`, and pgvector `embedding`).
* **Retrieval**: Semantic vector search across episodes.
* **Schema**:
  - `event_type`: "interaction" | "system_action" | "state_change"
  - `summary`: Natural language description
  - `embedding`: Vector for similarity search

### 3. Declarative Memory (Facts & Preferences)
* **What**: Asserted, persistent truths about the user, system, or environment ("User has 3 kids", "Prefers short responses").
* **Storage**: Postgres `user_facts` table. Includes collision paths (to overwrite old facts) and pgvector `embedding`.
* **Retrieval**: Keyword and vector retrieval based on entity IDs/topics.
* **Schema**:
  - `fact_key`: E.g., `preference:language`
  - `fact_value`: E.g., `Ukrainian`
  - `confidence`: Float `0.0 - 1.0`

---

## Agent Traces: Observability Memory

Admin and observability services cannot rely on scattered application logs. To solve this, all agent executions emit **traces** directly into the `agent_traces` table within Postgres.

```sql
CREATE TABLE agent_traces (
    id UUID PRIMARY KEY,                   -- trace_id from ContextUnit
    tenant_id TEXT NOT NULL,
    session_id TEXT NULL,
    agent_id TEXT NOT NULL,                -- Engine/Router ID
    intent TEXT NOT NULL,                  -- Goal of the agent
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    status TEXT NOT NULL,                  -- 'running', 'completed', 'error'
    security_flags JSONB DEFAULT '[]',     -- Shield validations
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);
```
Traces provide a permanent, queryable history for the ContextView dashboard, enabling Admins to audit precisely what an agent did and why.

---

## Memory Governance & Compilation

Agents do not directly insert SQL queries to fetch their memory. Instead, the `MemoryManager` performs *Prompt Compilation*. 

Before an agent executes its LLM call, ContextRouter calls the Brain SDK `compile_context()` method, which outputs a strictly formatted Markdown block containing:
1. Hard Working Memory state
2. N-most relevant semantic Facts
3. N-most relevant recent Episodes

### Automatic Reflection
Instead of writing facts mid-turn, agents use `reflect_interaction()`. At the end of a session, ContextRouter invokes a background workflow (using Temporal in ContextWorker) that passes the session transcript to an LLM, generating structured `EPISODE` and `FACT` payloads, which are then upserted via the new Brain RPCs: `AddEpisode` and `UpsertFact`.
