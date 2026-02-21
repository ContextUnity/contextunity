# ContextUnity Data Topology

This document visualizes the data architecture for ContextUnity, specifically focusing on the division of responsibilities between PostgreSQL (Durable Storage) and Redis (Ephemeral State/Cache), and the hybrid strategy for LangGraph checkpoints.

## 1. High-Level Data Flow

```mermaid
graph TD
    subgraph "Ephemeral State (Redis)"
        R1[Agent Memory (Hot)]
        R2[Pub/Sub (Events)]
        R3[Task Locks]
        R4[Rate Limits]
    end

    subgraph "Durable Storage (PostgreSQL)"
        db1[pgvector embeddings]
        db2[Temporal Workflow History]
        db3[Router Checkpoints (Archive)]
        db4[Shield Secrets (Encrypted)]
    end

    Router -->|Reads/Writes (Fast)| R1
    Router -->|Background Archive| db3
    Brain  -->|Search| db1
    Worker -->|Orchestration| db2
    Shield -->|Secrets| db4
```

## 2. PostgreSQL Schema (Durable Layer)

Central "Crown Jewels" store (`cu-data` container).

### `brain` Schema (Knowledge Graph & RAG)
| Table | Description | Retention |
|-------|-------------|-----------|
| `vectors` | Embeddings for semantic search (pgvector) | Permanent |
| `documents` | Original text content and metadata | Permanent |
| `entities` | Knowledge Graph nodes | Permanent |
| `relations` | Knowledge Graph edges | Permanent |

### `temporal` Schema (Workflow Orchestration)
| Table | Description | Retention |
|-------|-------------|-----------|
| `executions` | State of running workflows | Until complete + retention (e.g. 30 days) |
| `history` | Detailed event history | Until complete + retention |
| `tasks` | Active task items | Until processed |

### `router` Schema (Long-Term Memory & Checkpoints)
| Table | Description | Retention |
|-------|-------------|-----------|
| `checkpoints` | Persisted state of agent conversations using `langgraph-checkpoint-postgres`. <br> Includes `thread_id`, `checkpoint_id`, `parent_checkpoint_id`, `checkpoint`, `metadata`. | **Configurable Policy:** <br> - Default: 24h (Rolling Window) <br> - Flagged: Permanent (Review/History) |
| `traces` | Detailed execution traces (steps, inputs, outputs) | 7 days (Rolling) |

### `shield` Schema (Security Authority)
| Table | Description | Retention |
|-------|-------------|-----------|
| `secrets` | Encrypted keys and credentials | Permanent |
| `audit_log` | Security event log | 1 year (Compliance) |

---

## 3. Redis Schema (Ephemeral Layer)

Fast cache and coordination layer (`cu-infra` container).

### Keyspace Structure

| Key Pattern | Type | TTL | Description |
|-------------|------|-----|-------------|
| **Router (Hot State)** | | | |
| `router:thread:{id}:checkpoint` | Hash | 1h | Latest state of active conversation. Fast resume. |
| `router:thread:{id}:lock` | String | 10s | Distributed lock for thread access. |
| **Brain (Caching)** | | | |
| `brain:doc:{hash}` | String | 24h | Cached document content/embedding. |
| `brain:search:{query_hash}` | String | 5m | Cached search results for frequent queries. |
| **Shield (Key Distribution)** | | | |
| `contextunity:keys:{tenant}:pub` | String | None | Public keys for verify. Updated on rotation. |
| `contextunity:keys:_version` | String | None | Key version counter. |
| **Infrastructure** | | | |
| `temporal:metrics` | Hash | 1m | Real-time queue depths. |

---

## 4. Hybrid Checkpointing Strategy (Router)

The Router uses a **Write-Behind** strategy to balance speed and durability.

1.  **Fast Path (Interactive):** The LLM agent reads and writes state directly to Redis (`router:thread:{id}:checkpoint`). This ensures minimal latency (~1-2ms) between reasoning steps.
2.  **Background Path (Durability):** After each step, a background task asynchronously pushes the checkpoint to PostgreSQL (`router.checkpoints`).
3.  **Retention Policy (The 24h Rule):**
    *   **PostgreSQL:** Stores checkpoints for 24 hours by default.
    *   **Cleanup Job:** A nightly job (Temporal workflow or simple Cron) runs `DELETE FROM router.checkpoints WHERE created_at < NOW() - INTERVAL '24 HOURS' AND NOT keep_forever`.
    *   **"Keep Forever":** Specific threads marked by users (e.g., "Save this conversation") set a flag `keep_forever=TRUE` and bypass cleanup.

### Failure Recovery Scenarios (Latest-Write-Wins)
*   **Redis Restart:** Ephemeral cache is lost. Router fetches state from PostgreSQL (if < 24h) and re-hydrates Redis.
*   **PostgreSQL Restart:** Durable storage temporarily unavailable.
    *   **Strategy:** Continue working in Redis. Mark thread as "dirty".
    *   **Recovery:** When DB is back, write **only the latest** checkpoint.
    *   **Optimization:** Do not queue intermediate steps. If the task finishes while DB is down, we only write the final "Done" state. Intermediate states are discarded as irrelevent for resuming.
*   **Both Down:** Service unavailable. State persists in PostgreSQL on disk (up to last successful commit).

```mermaid
sequenceDiagram
    participant User
    participant Router
    participant Redis (Hot)
    participant Postgres (Archive)

    User->>Router: Send Message
    Router->>Redis: Get State (1ms)
    Redis-->>Router: Checkpoint
    Router->>Router: Execute Step (LLM)
    Router->>Redis: Save New State (1ms)
    Router-->>User: Streaming Response...
    
    par Background Archive
        Router->>Postgres: INSERT into checkpoints (Async)
    end
```
