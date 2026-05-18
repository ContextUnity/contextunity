

# ==========================================================================
# FILE: docs/plans/brain/duckdb_analytical_engine.md
# ==========================================================================

# 🦆 DuckDB Analytical Engine (In-Memory OLAP) Plan

## 📌 Overview
Currently, ContextUnity's architecture relies on **PostgreSQL (via ContextBrain)** as the primary and single store for both short-term memory (sessions, chat) and long-term memory (vectors via `pgvector`, execution traces).
However, Postgres (an OLTP database) struggles with heavy analytical queries or dealing with gigabytes of unstructured / "flat" data (CSV, Parquet).

This plan outlines the strategy to fully adopt **DuckDB** as a supplementary **in-memory OLAP (analytical) engine** for our workloads. DuckDB is already partially implemented in ContextBrain (as `DuckDBStore` and `Journal`) but is not yet fully integrated into the business logic of other services and agents.

---

## 🚀 Potential Use Cases

### 1. 💉 Medical & Secure Data Analysis (ContextRouter / CONTEXTMED Agents)
For the analytical agent in the CONTEXTMED project, it is unacceptable to leak gigabytes of confidential patient reports into the shared PostgreSQL for LLM semantic search.
**DuckDB Solution**:
- Data lies at rest as secure Parquet files (e.g., `/data/secure_reports.parquet`).
- The analytical agent (in ContextRouter) is given a specific tool (`SQLDataAnalyzerTool`) backed by an `in-memory DuckDB` connection.
- The agent independently generates SQL queries (`SELECT MKB10, COUNT(*) FROM read_parquet(...) GROUP BY MKB10`), sends them to the tool, and receives only the aggregated, anonymized results.
- The raw data never leaves the isolated Worker space. When the query finishes, the in-memory database is instantly destroyed (zero risk of data leakage).

### 2. 📊 Dashboard Analytics Acceleration (ContextView)
Right now, `ContextView` executes slow aggregate queries against `brain.agent_traces` (average `timing_ms`, token counts, grouped by `agent_id`).
**DuckDB Solution**:
- Implement periodic dumping (e.g., daily) of `agent_traces` logs into `.parquet` backup files.
- `ContextView` can process months or years of history dashboards via `DuckDBStore` and Parquet files thousands of percent faster than "pure" Postgres, freeing the primary DB from heavy full-table scans.

### 3. 🛍️ Catalog and Price List Management (ContextCommerce)
When integrating PIM systems, we often receive gigantic price lists or catalogs from suppliers (CSV/Excel).
**DuckDB Solution**:
- `ContextCommerce` can import and parse a "dirty" `.csv` via DuckDB in a fraction of a second.
- Perform a fast in-memory `JOIN` between our existing transactional products table and the supplier's file to find deltas or new products by SKU.
- Only *changed* rows are then sent to the primary database for updates. This relieves Postgres from massive "dummy" `UPSERT` operations.

### 4. 🧠 Agent Reflection and Memory (Journal)
The current `ContextBrain/journal.py` code contains a `reflections` table running in DuckDB.
**DuckDB Solution**:
- Switch the `Journal` engine from `:memory:` to persisting to a local file (e.g., `brain_journal.duckdb`).
- Allow Router agents to query the journal (`BrainService.GetReflections`) before making critical decisions ("Have I made similar mistakes in the past?").
- Agents can summarize a "reflection report" over 10,000 previous entries in a few milliseconds, as DuckDB computes these aggregations instantly.

---

## 🛠️ Implementation Plan

### Phase 1: Integrate `DuckDB` into ContextRouter Tools
- [ ] Write a `DuckDBAnalyticalTool` inside the `cu/router/modules/tools/` directory.
- [ ] Bind this tool to specific agents in their `AgentConfig` (especially for the CONTEXTMED project).
- [ ] Train the LLM (update system prompts) to generate valid DuckDB SQL queries against connected `.parquet`/`.csv` datasets.
- [ ] Write tests ensuring destructive queries (DROP, DELETE, INSERT) are blocked, or enforce a strict READ ONLY mode on the connection.

### Phase 2: Validate Commerce & Journal Use Cases
- [ ] Enable file-backed persistence for `ContextBrain`'s `Journal` component (pass a file path to `db_path`).
- [ ] Link the "Reflection" capability on the router side with the gRPC memory read method (via Brain Service).
- [ ] Extensively test parsing huge price lists (using `read_csv_auto()` / `read_parquet()`) in `ContextCommerce`.

### Phase 3: Offload Heavy Aggregations to Background (Worker/Temporal)
- [ ] Write a Temporal workflow (in `ContextWorker`) that runs nightly to export "cold" traces into `.parquet` files via `COPY TO`.
- [ ] Update `brain_db.py` in `ContextView` to mix data sources: pull hot/recent data from PostgreSQL, and query historical statistics efficiently from Parquet files via DuckDB.

---

## 🔒 Security Model
- **Strict Read-Only Mode**: All agent tools executing LLM-generated SQL against DuckDB MUST spawn connections with `read_only=True` or rigidly restrict table mutations. The agent is strictly forbidden from modifying or dropping analytical dumps.
- **Path Confinement (Sandboxing)**: High-speed reading functions (e.g., `read_csv`, `read_parquet`) MUST only have permissions to read files inside a pre-approved `/data/analytics` directory. Potential Remote File Inclusion (LFI) attempts by the LLM (e.g., `SELECT * FROM read_csv('/etc/passwd')`) must be strictly blocked by path interceptors or by restricting DuckDB from accessing unsafe system directories.


# ==========================================================================
# FILE: docs/plans/brain/high_adaptive_agent_memory.md
# ==========================================================================

# 🧠 Adaptive Agent Memory — Brain Enhancement Plan

> **Status**: ⏩ Superseded by [Flat Memory Architecture](./high_flat_memory_architecture.md)
> **Priority**: High
> **Blast Radius**: Medium (Brain, Router, Worker)
> **Origin**: Analysis of AI SDK memory engines (Letta, Mem0, Hindsight, Supermemory)
> **Date**: 2026-02-27
> **Superseded**: 2026-04-13

> [!IMPORTANT]
> **This plan is superseded.** All four phases are absorbed into [Flat Memory Architecture](./high_flat_memory_architecture.md):
> - Phase 1 (Core Memory Injection) → Flat Memory Phase C.1–C.2 (compiler-level auto-inject)
> - Phase 2 (LLM Distillation) → Flat Memory Phase D.2 (Temporal workflow activity)
> - Phase 3 (Auto-Extract) → Flat Memory Phase C.3–C.5 (platform node + PII check)
> - Phase 4 (Observability) → Flat Memory Phase G (expanded with Experience Browser + reward signal loop)
>
> **This file is retained as implementation reference** — Python code examples below remain valid for implementing the corresponding Flat Memory phases.

---

## 📌 Executive Summary

ContextBrain already implements a capable memory engine (episodic events, user facts, knowledge graph, hybrid search). However, the current implementation is **passive** — agents must explicitly call memory tools, and there's no automatic learning from conversations.

This plan introduces three enhancements inspired by industry memory engines, **without adding any external dependencies**:

| Enhancement | Inspired By | Where |
|------------|-------------|-------|
| **Core Memory Injection** | Letta (core_memory → always in context window) | Router |
| **LLM Fact Distillation** | Hindsight (reflect), Letta (archival condensation) | Worker |
| **Auto-Extract from Conversations** | Mem0 (transparent memory layer) | Router |

All three build on existing infrastructure:
- `episodic_events` table (Brain)
- `user_facts` table (Brain)
- `brain_memory_tools.py` (Router)
- `retention.py` job (Worker)
- Temporal schedules (Worker)

---

## 🏗️ Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                     ContextRouter                           │
│                                                             │
│  ┌──────────────────┐    ┌────────────────────────────────┐ │
│  │  Core Memory     │    │  Auto-Extract Post-Processor   │ │
│  │  Injector        │    │  (after each conversation)     │ │
│  │                  │    │                                │ │
│  │  user_facts →    │    │  conversation → LLM extract →  │ │
│  │  system prompt   │    │  UpsertFact / AddEpisode       │ │
│  └────────┬─────────┘    └────────────┬───────────────────┘ │
│           │                           │                     │
└───────────┼───────────────────────────┼─────────────────────┘
            │ GetUserFacts (gRPC)       │ UpsertFact (gRPC)
            ▼                           ▼
┌─────────────────────────────────────────────────────────────┐
│                     ContextBrain                            │
│                                                             │
│  ┌─────────────┐  ┌──────────────┐  ┌───────────────────┐  │
│  │ user_facts  │  │  episodic_   │  │  knowledge_nodes  │  │
│  │ (entity     │  │  events      │  │  + knowledge_     │  │
│  │  memory)    │  │ (episodes)   │  │    edges (KG)     │  │
│  └──────┬──────┘  └──────┬───────┘  └───────────────────┘  │
│         │                │                                  │
└─────────┼────────────────┼──────────────────────────────────┘
          │                │ GetOldEpisodes (gRPC)
          │                ▼
┌─────────┼────────────────────────────────────────────────────┐
│         │          ContextWorker                              │
│         │                                                    │
│         │    ┌──────────────────────────────────┐            │
│         │    │  Distillation Workflow            │            │
│         │    │  (Temporal scheduled, daily)      │            │
│         │    │                                   │            │
│         │    │  old episodes → LLM summarize →   │            │
│         └────│  UpsertFact + delete episodes     │            │
│              └──────────────────────────────────┘            │
└──────────────────────────────────────────────────────────────┘
```

---

## Phase 1: Core Memory Injection (Letta Pattern)

### Concept

Letta's key insight: **core memory** (persistent facts about the user) should be **always present** in the context window, not fetched on-demand. This means the agent doesn't need to "decide" to remember — it always has context.

Currently in Router, memory tools (`recall_user_facts`, `recall_episodes`) exist but the agent must explicitly call them. Most agents never do.

### What to Build

**A `CoreMemoryInjector` middleware** in ContextRouter that:
1. Before each LLM call, fetches `user_facts` for the current user from Brain
2. Formats them into a structured block
3. Prepends this block to the system prompt

### Implementation

#### 1.1 — Core Memory Formatter (`cu/router/modules/memory/core_memory.py`)

```python
"""Core Memory Injection — always-in-context-window user facts.

Inspired by Letta's core_memory pattern. Facts are fetched once
per conversation turn and injected into the system prompt.
"""

from __future__ import annotations
import logging
from typing import Any

logger = logging.getLogger(__name__)

# Maximum facts to inject (to avoid bloating context window)
MAX_CORE_FACTS = 20

# Template for injecting facts into system prompt
CORE_MEMORY_TEMPLATE = """
<core_memory>
## Known Facts About This User
{facts_block}
</core_memory>
"""

FACT_LINE = "- **{key}**: {value} (confidence: {confidence:.0%})"


async def fetch_and_format_core_memory(
    *,
    user_id: str,
    tenant_id: str = "default",
) -> str:
    """Fetch user facts from Brain and format for system prompt injection.

    Returns empty string if no facts or user_id is missing.
    """
    if not user_id:
        return ""

    try:
        from contextunity.router.modules.tools.brain_memory_tools import _get_brain_client
        brain = _get_brain_client()
        facts = await brain.get_user_facts(
            tenant_id=tenant_id,
            user_id=user_id,
        )

        if not facts:
            return ""

        # Sort by confidence (highest first), limit to MAX_CORE_FACTS
        sorted_facts = sorted(
            facts,
            key=lambda f: f.get("confidence", 0),
            reverse=True,
        )[:MAX_CORE_FACTS]

        lines = [
            FACT_LINE.format(
                key=f.get("fact_key", ""),
                value=f.get("fact_value", ""),
                confidence=float(f.get("confidence", 1.0)),
            )
            for f in sorted_facts
        ]

        return CORE_MEMORY_TEMPLATE.format(facts_block="\n".join(lines))

    except Exception as e:
        logger.warning("Failed to fetch core memory for %s: %s", user_id, e)
        return ""
```

#### 1.2 — Integrate into Cortex LLM Pipeline

**File**: `cu/router/cortex/llm.py` — `build_rag_prompt()`

The core memory block should be injected into the system prompt, right after the persona/style instructions but before the RAG context. This ensures the LLM always "knows" about the user.

```python
# In build_rag_prompt(), after style_prompt injection:
core_memory = await fetch_and_format_core_memory(
    user_id=state.get("user_id", ""),
    tenant_id=state.get("tenant_id", "default"),
)
if core_memory:
    system_parts.append(core_memory)
```

#### 1.3 — Agent Config Flag

Add an `enable_core_memory: bool = False` flag to `AgentConfig` (in ContextView DB). This allows per-agent control — some agents benefit from memory, others (e.g., one-off tools) don't need it.

```python
# In agent config (Django model or YAML)
{
    "agent_id": "medical-assistant",
    "enable_core_memory": true,    # ← New field
    "memory_max_facts": 20,        # ← Optional override
}
```

### Files Affected
- `services/cu/router/src/cu/router/modules/memory/` — **NEW** module
- `services/cu/router/src/cu/router/cortex/llm.py` — inject core memory
- `services/cu/router/src/cu/router/cortex/state.py` — add `user_id` to state
- Agent config schema (ContextView Django model or YAML)

### Risk Assessment
| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Latency increase per turn | Medium | Low | Cache facts per session (TTL 5 min) |
| Context window bloat | Low | Medium | Cap at MAX_CORE_FACTS (20), ~500 tokens |
| Brain unavailable | Low | Low | Graceful fallback, empty string |

---

## Phase 2: LLM-Based Fact Distillation (Hindsight + Letta Pattern)

### Concept

Hindsight has `reflect` — periodically reviewing past interactions to build a "mental model" of the user. Letta has archival memory condensation. ContextWorker already has `retention.py` with `_extract_facts_simple()` — but it only extracts basic statistics (interaction count, date range).

**The upgrade**: replace the heuristic extractor with an LLM-based one that truly understands conversations and extracts meaningful facts.

### What to Build

**Replace `_extract_facts_simple()` with `_extract_facts_llm()`** in `retention.py`, activated when `distill=True`.

### Implementation

#### 2.1 — LLM Fact Extractor (`cu/worker/jobs/distillation.py`)

```python
"""LLM-based fact distillation from episodic memory.

Takes a batch of old episodes for a user and asks the LLM to
extract persistent facts, preferences, and patterns.
"""

from __future__ import annotations
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

DISTILLATION_PROMPT = """You are a memory analyst. Given the following conversation episodes
with a user, extract persistent facts about them.

Focus on:
- Personal preferences (language, communication style, tools)
- Professional context (role, specialty, organization)
- Behavioral patterns (typical requests, working hours)
- Constraints or requirements they've mentioned
- Important decisions or milestones

Output JSON array of objects with keys:
- "key": short snake_case identifier (e.g., "preferred_language")
- "value": the fact value
- "confidence": 0.0-1.0 how certain you are

Only include facts you are confident about. Do not invent information.
If no meaningful facts can be extracted, return an empty array.

Episodes:
{episodes_text}

JSON output:"""


async def extract_facts_with_llm(
    *,
    episodes: list[dict],
    model: str = "anthropic/claude-haiku",
    max_episodes: int = 50,
) -> list[dict[str, Any]]:
    """Extract user facts from episodes using LLM.

    Args:
        episodes: List of episode dicts with 'content', 'created_at', 'metadata'.
        model: LLM model to use (should be fast and cheap).
        max_episodes: Max episodes to include in prompt.

    Returns:
        List of dicts with 'key', 'value', 'confidence'.
    """
    if not episodes:
        return []

    # Format episodes for prompt
    truncated = episodes[:max_episodes]
    episodes_text = "\n\n".join(
        f"[{ep.get('created_at', 'unknown')}] {ep.get('content', '')}"
        for ep in truncated
    )

    prompt = DISTILLATION_PROMPT.format(episodes_text=episodes_text)

    try:
        # Use Router's LLM infrastructure (via gRPC or direct)
        from contextunity.worker.subagents.rlm_tool import call_llm
        response = await call_llm(
            prompt=prompt,
            model=model,
            max_tokens=1024,
            temperature=0.1,  # Low temperature for factual extraction
        )

        # Parse JSON from response
        facts = json.loads(response.strip())
        if not isinstance(facts, list):
            logger.warning("LLM returned non-list: %s", type(facts))
            return []

        # Validate structure
        valid_facts = []
        for f in facts:
            if isinstance(f, dict) and "key" in f and "value" in f:
                valid_facts.append({
                    "key": str(f["key"])[:100],
                    "value": str(f["value"])[:500],
                    "confidence": min(1.0, max(0.0, float(f.get("confidence", 0.7)))),
                })

        logger.info("LLM extracted %d facts from %d episodes", len(valid_facts), len(truncated))
        return valid_facts

    except json.JSONDecodeError as e:
        logger.warning("Failed to parse LLM distillation output: %s", e)
        return []
    except Exception as e:
        logger.error("LLM distillation failed: %s", e)
        return []
```

#### 2.2 — Update `retention.py` to use LLM extractor

```python
# In _distill_episodes():

if use_llm:
    from contextunity.worker.jobs.distillation import extract_facts_with_llm
    facts_list = await extract_facts_with_llm(episodes=user_episodes)
    facts = {f["key"]: f["value"] for f in facts_list}
    confidences = {f["key"]: f["confidence"] for f in facts_list}
else:
    facts = _extract_facts_simple(user_episodes)
    confidences = {k: 0.8 for k in facts}
```

#### 2.3 — Temporal Schedule Enhancement

Update the `retention-daily` schedule to run with `distill=True` and `use_llm=True`:

```python
# In schedules.py, update retention config:
ScheduleConfig(
    schedule_id="retention-daily",
    workflow_name="RetentionWorkflow",
    task_queue="retention-tasks",
    cron="0 3 * * *",
    args=[{
        "tenant_id": "default",
        "retention_days": 30,
        "distill": True,
        "use_llm": True,
        "batch_size": 200,
    }],
    description="Daily episodic memory retention with LLM distillation at 03:00 UTC",
),
```

### Files Affected
- `services/cu/worker/src/cu/worker/jobs/distillation.py` — **NEW** module
- `services/cu/worker/src/cu/worker/jobs/retention.py` — integrate LLM extractor
- `services/cu/worker/src/cu/worker/schedules.py` — update schedule args

### Risk Assessment
| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| LLM hallucinating facts | Medium | High | Low temperature, confidence threshold 0.5, human review in View |
| Cost of daily LLM calls | Low | Low | Use cheap model (Haiku), batch by user, skip if <5 episodes |
| Overwriting good facts | Medium | Medium | Only overwrite if new confidence > existing confidence |

---

## Phase 3: Auto-Extract from Conversations (Mem0 Pattern)

### Concept

Mem0's key insight: **memory extraction should be transparent**. After every conversation, automatically analyze the dialogue and extract facts/preferences without the agent explicitly calling `learn_user_fact`.

### What to Build

**A post-processing hook in Router's LangGraph pipeline** that runs after each conversation turn completes. It:
1. Takes the full conversation (user messages + assistant responses)
2. Asks a lightweight LLM to identify any new facts
3. Calls `UpsertFact` for each discovered fact
4. Optionally stores the conversation summary as an episode

### Implementation

#### 3.1 — Memory Extractor Hook (`cu/router/modules/memory/auto_extract.py`)

```python
"""Auto-extract facts and episodes from completed conversations.

Transparent memory layer inspired by Mem0. Runs as a post-processing
step after each agent turn completes. Uses a lightweight LLM to
identify new facts without requiring agent tool calls.
"""

from __future__ import annotations
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

EXTRACT_PROMPT = """Analyze this conversation between an AI assistant and a user.
Extract any NEW facts, preferences, or important information about the user
that should be remembered for future interactions.

Rules:
- Only extract facts explicitly stated or strongly implied by the USER
- Do not extract facts from the assistant's responses
- Do not extract trivial or temporary information
- Focus on persistent preferences, context, and identity

Conversation:
{conversation}

Output a JSON object with:
- "facts": array of {{"key": "snake_case_key", "value": "fact value", "confidence": 0.0-1.0}}
- "episode_summary": one-sentence summary of this conversation (or null if trivial)

JSON output:"""

# Minimum messages to trigger extraction (skip very short exchanges)
MIN_MESSAGES_FOR_EXTRACTION = 3

# Debounce: skip extraction if last extraction was < N seconds ago
EXTRACT_COOLDOWN_SECONDS = 60


async def auto_extract_memory(
    *,
    messages: list[dict[str, str]],
    user_id: str,
    tenant_id: str = "default",
    session_id: str | None = None,
    model: str = "anthropic/claude-haiku",
) -> dict[str, Any]:
    """Extract and store memory from a completed conversation turn.

    This runs asynchronously after the response is sent to the user,
    so it does not affect response latency.

    Args:
        messages: List of {"role": "user"|"assistant", "content": "..."}.
        user_id: User identifier.
        tenant_id: Tenant for isolation.
        session_id: Current session.
        model: Cheap/fast model for extraction.

    Returns:
        Dict with counts of facts and episodes stored.
    """
    if not user_id or len(messages) < MIN_MESSAGES_FOR_EXTRACTION:
        return {"facts_stored": 0, "episode_stored": False}

    # Format conversation
    conversation = "\n".join(
        f"{m['role'].upper()}: {m['content']}"
        for m in messages[-20:]  # Last 20 messages max
    )

    try:
        from contextunity.router.modules.tools.brain_memory_tools import _get_brain_client

        # Call lightweight LLM
        response = await _call_extraction_llm(
            prompt=EXTRACT_PROMPT.format(conversation=conversation),
            model=model,
        )

        result = json.loads(response)
        brain = _get_brain_client()

        # Store facts
        facts_stored = 0
        for fact in result.get("facts", []):
            if fact.get("confidence", 0) >= 0.6:  # Confidence threshold
                try:
                    await brain.upsert_fact(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        key=fact["key"],
                        value=fact["value"],
                        confidence=fact.get("confidence", 0.7),
                        source_id=f"auto_extract:{session_id or 'unknown'}",
                    )
                    facts_stored += 1
                except Exception as e:
                    logger.warning("Failed to store auto-extracted fact: %s", e)

        # Store episode summary
        episode_stored = False
        summary = result.get("episode_summary")
        if summary:
            try:
                await brain.add_episode(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    content=summary,
                    session_id=session_id,
                    metadata={"source": "auto_extract", "facts_count": facts_stored},
                )
                episode_stored = True
            except Exception as e:
                logger.warning("Failed to store auto-extracted episode: %s", e)

        logger.info(
            "Auto-extract: user=%s, facts=%d, episode=%s",
            user_id, facts_stored, episode_stored,
        )
        return {"facts_stored": facts_stored, "episode_stored": episode_stored}

    except Exception as e:
        logger.warning("Auto-extract failed for user %s: %s", user_id, e)
        return {"facts_stored": 0, "episode_stored": False}
```

#### 3.2 — Integration Points in Router

The auto-extract hook should run **fire-and-forget** after the response is sent, to avoid latency impact:

```python
# Option A: As a LangGraph post-processing node
# In the graph definition, add a final node that runs after response

# Option B: As an async callback in the gRPC/REST handler
import asyncio

async def handle_chat_request(request):
    # ... process and stream response ...
    response = await run_agent(messages, ...)

    # Fire-and-forget: extract memory in background
    asyncio.create_task(
        auto_extract_memory(
            messages=messages,
            user_id=request.user_id,
            tenant_id=request.tenant_id,
            session_id=request.session_id,
        )
    )

    return response
```

#### 3.3 — Rate Limiting and Cost Control

Auto-extraction runs on **every conversation turn**, so cost control is critical:

```python
# Config options (in AgentConfig or RouterConfig)
MEMORY_AUTO_EXTRACT_ENABLED = True
MEMORY_AUTO_EXTRACT_MODEL = "anthropic/claude-haiku"  # Cheapest model
MEMORY_AUTO_EXTRACT_MIN_MESSAGES = 3                  # Skip short exchanges
MEMORY_AUTO_EXTRACT_COOLDOWN = 60                     # Seconds between extractions per user
MEMORY_AUTO_EXTRACT_CONFIDENCE_THRESHOLD = 0.6        # Min confidence to store
```

### Files Affected
- `services/cu/router/src/cu/router/modules/memory/auto_extract.py` — **NEW**
- `services/cu/router/src/cu/router/cortex/runners/chat.py` — add post-processing hook
- Router config — add auto-extract settings

### Risk Assessment
| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| LLM cost (per conversation) | High | Medium | Use cheapest model, cooldown timer, skip short chats |
| Extracting wrong facts | Medium | Medium | Confidence threshold, `source_id` tracking for review |
| Privacy: storing PII as facts | Medium | High | Run facts through Shield anonymizer before storage |
| Latency (if not truly async) | Low | High | Must be fire-and-forget, never block response |

---

## Phase 4: Observability & Management (ContextView)

### What to Build

A **Memory Dashboard** in ContextView to visualize and manage the memory system.

#### 4.1 — User Facts Browser

```
/admin/memory/facts/?tenant=default&user=user-123
```

Table showing all facts for a user:
- `fact_key`, `fact_value`, `confidence`, `source_id`, `updated_at`
- Actions: Edit, Delete, Mark as verified
- Filter by: source (manual / auto_extract / retention / distillation)

#### 4.2 — Memory Stats Dashboard

```
/admin/memory/stats/
```

Per-tenant metrics:
- Total episodes / Total facts
- Episodes per day (timeline chart)
- Facts by source (pie chart: manual vs auto-extracted vs distilled)
- Distillation history (last run, facts created, episodes deleted)

#### 4.3 — MCP Server Extension

Add memory management to the existing ContextView MCP server:

```python
# New MCP tools:
- get_user_facts(user_id, tenant_id) → list of facts
- delete_user_fact(user_id, fact_key, tenant_id)
- get_memory_stats(tenant_id) → episode and fact counts
- trigger_distillation(tenant_id, user_id) → run distillation on-demand
```

### Files Affected
- `services/cu/view/templates/admin/memory/` — **NEW** templates
- `services/cu/view/src/cu/view/admin/views/memory.py` — **NEW** views
- `services/cu/view/src/cu/view/mcp/tools.py` — extend with memory tools

---

## 🗺️ Implementation Sequence

```
Phase 1 (Core Memory Injection) ──────────────────── 2-3 days
  ├── 1.1 Core memory formatter module
  ├── 1.2 Integrate into cortex/llm.py
  ├── 1.3 Agent config flag
  └── 1.T Tests

Phase 2 (LLM Distillation) ──────────────────────── 2-3 days
  ├── 2.1 LLM fact extractor module
  ├── 2.2 Update retention.py
  ├── 2.3 Temporal schedule update
  └── 2.T Tests

Phase 3 (Auto-Extract) ──────────────────────────── 3-4 days
  ├── 3.1 Auto-extract module
  ├── 3.2 Router integration (fire-and-forget)
  ├── 3.3 Rate limiting / cost control
  ├── 3.4 Shield integration (PII check)
  └── 3.T Tests

Phase 4 (Observability) ──────────────────────────── 2-3 days
  ├── 4.1 User facts browser
  ├── 4.2 Memory stats dashboard
  └── 4.3 MCP server extension
```

**Total estimated effort: 9-13 days**

---

## 🔒 Security Considerations

1. **PII in Facts**: Auto-extracted facts may contain PII. Before storing, pipe fact values through ContextShield's anonymizer (or at minimum, check sensitivity level).

2. **Fact Poisoning**: A malicious user could deliberately feed false information to pollute their memory profile. Mitigation:
   - All auto-extracted facts get `confidence < 1.0`
   - Source tracking (`source_id`) enables audit
   - Admin can review and delete facts via View

3. **Cross-Tenant Isolation**: All memory operations go through Brain's `validate_tenant_access()` — already enforced.

4. **Token Permissions**: Core memory injection uses `MEMORY_READ`, auto-extract uses `MEMORY_WRITE` — already defined in permission model.

---

## 🚀 Key Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| 1 | **No external memory services** | ContextBrain already exceeds capabilities of Mem0/Supermemory; adding external deps adds latency, cost, and data sovereignty risk |
| 2 | **Facts over embeddings for core memory** | user_facts table is structured (key/value) and cheap to query; embedding search is for knowledge/RAG, not user preferences |
| 3 | **Fire-and-forget auto-extract** | NEVER block response latency for memory operations |
| 4 | **Per-agent opt-in** | Not all agents need memory; AI matcher, one-off tools should skip it |
| 5 | **Cheapest model for extraction** | Haiku-class model is sufficient for fact extraction; don't waste Sonnet tokens on metadata |

---

## 📊 Success Metrics

| Metric | Target |
|--------|--------|
| Core memory injection latency | < 50ms per turn (with caching) |
| Auto-extract cost | < $0.001 per conversation turn |
| Fact distillation accuracy | > 80% relevant facts (manual review) |
| Agent personalization improvement | Qualitative: user reports better context awareness |
| Episode storage reduction | > 70% episodes distilled and deleted after 30 days |

---

## 📚 References

- [AI SDK Memory Documentation](https://ai-sdk.dev/docs/agents/memory) — source of inspiration
- [Letta Architecture](https://letta.com) — core_memory vs archival pattern
- [Mem0 Auto-Extract](https://mem0.ai) — transparent memory layer concept
- [Hindsight Reflect](https://ai-sdk.dev/providers/community-providers/hindsight) — reflect/distill pattern
- Existing code:
  - `services/cu/brain/src/cu/brain/storage/postgres/store/episodes.py`
  - `services/cu/router/src/cu/router/modules/tools/brain_memory_tools.py`
  - `services/cu/worker/src/cu/worker/jobs/retention.py`


# ==========================================================================
# FILE: docs/plans/brain/high_flat_memory_architecture.md
# ==========================================================================

# Flat Memory Architecture — ContextBrain as Shared Cognitive Space

**Status**: 🚧 In Progress (Phase A blackboard infra done)
**Priority**: High
**Blast Radius**: High (Brain, Router, Worker, Core)
**Date**: 2026-04-13

**Related Plans:**
- [Adaptive Agent Memory](./high_adaptive_agent_memory.md) — Phase 1-3 implementation details (Letta/Mem0/Hindsight patterns). Becomes a sub-component of this architecture.
- [DuckDB Analytical Engine](./duckdb_analytical_engine.md) — OLAP layer for cold memory analytics
- [Router: Unified Graph Compiler](../router/high_graph_compiler.md) — Graph nodes that consume and produce memory references
- [Router: Autonomous Graph Generation](../router/high_autonomous_graph_generation.md) — Phase 7 agents that reason against shared memory
- [Security Mitigation](../router/high_security_mitigation.md) — Token-based memory scoping
- [Router: Autonomous Model Distillation](../router/high_autonomous_model_distillation.md) — Q-values from `agent_experiences` as training signal for LoRA fine-tuning
- [Graceful Degradation](../_platform/high_graceful_degradation.md) — Local Brain MCP for dev agents, SQLite-vec storage backend, In-Process Mesh

---

## 1. Vision

Traditional agent architecture treats memory as a **tool** — agents explicitly call `recall_facts()` or `search_memory()`. This forces every agent to know when, what, and how to remember. Most don't.

Flat Memory inverts this: memory becomes the **medium** in which agents operate. Instead of passing data blobs through gRPC, agents read from and write to a shared PostgreSQL-based knowledge space. `ContextUnit` becomes a **reference envelope** — carrying UUIDs to records that sit immovably in Brain, not copies of data that bloat every hop.

### End State

```
┌─────────────────────────────────────────────────────────────────────┐
│                     Flat Memory (ContextBrain PostgreSQL)            │
│                                                                     │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────────┐ │
│  │ Knowledge    │ │ Experiences  │ │ Entity       │ │ Plans &    │ │
│  │ Nodes        │ │ (Episodes +  │ │ Memory       │ │ Q-Values   │ │
│  │ (vectors,    │ │  Q-values)   │ │ (User Facts, │ │ (intent    │ │
│  │  KG, ltree)  │ │              │ │  Peer Models)│ │  weights)  │ │
│  └──────┬───────┘ └──────┬───────┘ └──────┬───────┘ └─────┬──────┘ │
│         │                │                │               │        │
│         └────────────────┴────────────────┴───────────────┘        │
│                         Unified Query Layer                         │
│                    (spatial + semantic + temporal)                   │
│     ┌──────────────────────────────────────────────────────────┐    │
│     │  RLS: tenant_id + user_id from ContextToken → PG session  │    │
│     └──────────────────────────────────────────────────────────┘    │
└────────────────────────────┬────────────────────────────────────────┘
                             │ gRPC (ContextUnit with UUID refs)
        ┌────────────────────┼────────────────────┐
        ▼                    ▼                    ▼
  ContextRouter        ContextWorker         Consumer Project
  (graph execution,    (Sleep/Distill,       (federated tools,
   LLM calls,          Q-value updates,      domain data via
   memory injection)   synthesis)            BiDi)
```

---

## 2. Infrastructure Mapping

### What already exists ✅

| Concept | Current Infrastructure | Status |
|:--------|:---------------------|:-------|
| **Vector storage** | `knowledge_nodes` + pgvector HNSW index | ✅ Production |
| **Knowledge Graph** | `knowledge_edges` + `knowledge_aliases` | ✅ Production |
| **Episodic memory** | `episodic_events` (UUID PK, embedding) | ✅ Production |
| **Entity memory** | `user_facts` (key/value, confidence, source_id) | ✅ Production |
| **Spatial paths** | `taxonomy_path LTREE` on `knowledge_nodes` + GIST index | ✅ Production |
| **Taxonomy hierarchy** | `catalog_taxonomy` with `LTREE` paths | ✅ Production |
| **Tenant isolation (app-level)** | `tenant_id` column on all tables + WHERE filters | ✅ Production |
| **RLS policies** | `_rls_policies()` — per-table ROW LEVEL SECURITY on tenant_id + user_id | ✅ Defined, needs activation |
| **Full-text search** | `search_vector TSVECTOR` + GIN index on `knowledge_nodes` | ✅ Production |
| **Hybrid search** | pgvector cosine + tsvector BM25 + taxonomy scope | ✅ Production |
| **DuckDB OLAP** | `MatchDuckDB` RPC + analytical engine plan | ✅ Proto exists |
| **Distillation (basic)** | `retention.py` in Worker — simple fact extraction | ✅ Basic |
| **LLM distillation** | `high_adaptive_agent_memory.md` Phase 2 — full plan | 📋 Planned |
| **Auto-extract** | `high_adaptive_agent_memory.md` Phase 3 — Mem0 pattern | 📋 Planned |
| **Core memory injection** | `high_adaptive_agent_memory.md` Phase 1 — Letta pattern | 📋 Planned |
| **Agent traces** | `agent_traces` table + `LogTrace`/`GetTraces` RPCs | ✅ Production |
| **Execution provenance** | `provenance TEXT[]` column on `agent_traces` | ✅ Production |

### What needs to be built 🔧

| Concept | Source | What's missing |
|:--------|:-------|:-------------|
| **Pass-by-Reference** | Core idea | ContextUnit payload carrying UUID refs instead of data blobs |
| **Blackboard read/write** | Core idea | Unified write/read RPCs for blackboard pattern |
| **Q-values / experience weights** | OpenExp | New columns or table for outcome-based reward scoring |
| **Spatial filtering (Wing/Room)** | MemPalace | Formalizing ltree paths as Wing.Room hierarchy for memory |
| **Semantic synthesis ("Sleep")** | SimpleMem + Honcho | Worker workflow that compresses, synthesizes, resolves conflicts |
| **Peer dynamics** | Honcho | Agent-about-agent fact modeling (theory of mind) |
| **Context Seeds** | TrustGraph | Portable knowledge packages with versioning |
| **Intent-aware retrieval** | SimpleMem | Query planner that determines search depth/scope |
| **Compiled graph memory injection** | Graph Compiler gap | `pipeline: memory: true` translates to actual nodes |

---

## 3. Architectural Components

### 3.1 Pass-by-Reference Protocol

Current ContextUnit carries full payload data through gRPC:
```
Agent A → Router → Agent B: ContextUnit { payload: { huge_text: "..." } }
```

Flat Memory pattern: ContextUnit carries UUID references:
```
Agent A writes to Brain → gets UUID
Agent A → Router → Agent B: ContextUnit { payload: { memory_ref: "uuid-123" } }
Agent B reads from Brain by UUID → gets full data
```

**Infrastructure impact**: Minimal. ContextUnit payload is already `dict[str, Any]`. Convention, not schema change.

**I/O Load Profile**: For simple graphs with `pipeline: memory: true`, Brain receives ~2 gRPC calls (memory_load + memory_save). However, complex autonomous DAGs can generate **significantly higher load**: a Meta-Planner spawning 10 sub-agents, each with `experience_lookup: true`, produces 10+ `QueryExperiences` calls; a Commerce batch enriching 50 products writes 50 blackboard records. The architecture must handle this gracefully via:
- **PgBouncer** in transaction pooling mode (already in production for Brain)
- **Batched RPCs**: `ReadBlackboard` accepts `ids: [UUID, ...]` — always batch, never N+1
- **Session-level cache**: Router maintains a per-graph-run in-memory cache of resolved UUIDs (same record is never fetched twice within one graph execution)
- **Write coalescing**: Multiple small blackboard writes within the same node can be buffered and flushed as a single batch INSERT

**New Brain RPCs**:
```protobuf
// Write arbitrary data to the blackboard, return UUID
// Request payload: {tenant_id, scope_path: "medical.analysis.report_123",
//                   content, metadata?, ttl_seconds?}
// Response payload: {id: UUID, scope_path, created_at}
rpc WriteBlackboard(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);

// Read one or more records by UUID(s) — STRICTLY BATCHED, never single-id
// Request payload: {ids: [UUID, ...]}
// Response payload: {records: [{id, content, metadata, scope_path}]}
rpc ReadBlackboard(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
```

**PostgreSQL**: New `blackboard_records` table:
```sql
CREATE UNLOGGED TABLE IF NOT EXISTS blackboard_records (
    -- UNLOGGED: no WAL overhead (2-3x faster writes). Acceptable because
    -- blackboard is ephemeral scratch data — loss on PostgreSQL crash is OK,
    -- the graph will re-execute. Trade-off: not replicated to standby.
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   TEXT NOT NULL,
    scope_path  LTREE NOT NULL,           -- spatial: "tenant.project.session.step"
    content     JSONB NOT NULL,
    embedding   VECTOR(dim) NULL,         -- optional semantic index
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    ttl_until   TIMESTAMPTZ NULL,         -- auto-expire scratch data
    created_by  TEXT NULL,                -- agent_id / node_name
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX blackboard_scope_gist ON blackboard_records USING GIST (scope_path);
CREATE INDEX blackboard_tenant_idx ON blackboard_records (tenant_id);
CREATE INDEX blackboard_ttl_idx ON blackboard_records (ttl_until) WHERE ttl_until IS NOT NULL;
```

**Key design**: `scope_path` uses ltree for spatial filtering (see §3.3). TTL enables automatic cleanup of ephemeral graph state — non-durable scratch data auto-expires. Table is `UNLOGGED` to minimize I/O overhead from high-frequency writes (no WAL). Trade-off: data lost on PostgreSQL crash (acceptable for scratch data) and not replicated to standby replicas.

### 3.2 Experience Memory & Q-Values (OpenExp Pattern)

Each experience record (an agent's action + outcome) carries a Q-value that indicates historical success. Subsequent agents consult these when choosing plans.

**New table**: `agent_experiences`
```sql
CREATE TABLE IF NOT EXISTS agent_experiences (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       TEXT NOT NULL,
    agent_id        TEXT NOT NULL,
    graph_name      TEXT NULL,
    graph_run_id    UUID NULL,              -- links all experiences from one graph execution
    
    -- What was done
    action_type     TEXT NOT NULL,         -- "plan", "tool_call", "llm_prompt", ...
    action_data     JSONB NOT NULL,        -- the action itself
    context_summary TEXT NULL,             -- compressed context that led to this action
    client_id       TEXT NULL,             -- for pipeline outcome resolution (e.g., product_id, patient_id)
    
    -- Node classification (for credit assignment)
    node_role       TEXT NOT NULL DEFAULT 'worker'
                    CHECK (node_role IN ('planner','worker','terminal','router')),
    fault_class     TEXT NULL
                    CHECK (fault_class IN ('agent_fault','infra_fault','upstream_fault')),
    
    -- Lifecycle (OpenExp 8-state pattern)
    status          TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active','confirmed','outdated',
                                      'archived','contradicted','superseded','merged','deleted')),
    
    -- Outcome assessment (3-layer from OpenExp)
    q_action        DOUBLE PRECISION NOT NULL DEFAULT 0.5,  -- did the action succeed?
    q_hypothesis    DOUBLE PRECISION NOT NULL DEFAULT 0.5,  -- was the reasoning correct?
    q_relevance     DOUBLE PRECISION NOT NULL DEFAULT 0.5,  -- was context appropriate?
    q_composite     DOUBLE PRECISION GENERATED ALWAYS AS (
                        (q_action * 0.5) + (q_hypothesis * 0.3) + (q_relevance * 0.2)
                    ) STORED,
    
    -- Spatial + temporal
    scope_path      LTREE NULL,
    embedding       VECTOR(dim) NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX experiences_q_composite_idx ON agent_experiences (q_composite DESC);
CREATE INDEX experiences_scope_gist ON agent_experiences USING GIST (scope_path);
CREATE INDEX experiences_agent_idx ON agent_experiences (agent_id);
CREATE INDEX experiences_run_idx ON agent_experiences (graph_run_id);
CREATE INDEX experiences_status_idx ON agent_experiences (status) WHERE status IN ('active', 'confirmed');
```

**Partitioning**: `agent_experiences` grows unboundedly (each graph run produces N records). Use monthly range partitioning on `created_at` to enable instant `DROP PARTITION` for old data instead of vacuum-intensive DELETE:
```sql
-- Convert to partitioned table during initial creation:
CREATE TABLE agent_experiences (...) PARTITION BY RANGE (created_at);
CREATE TABLE agent_experiences_2026_04 PARTITION OF agent_experiences
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');
-- pg_partman or Worker schedule auto-creates future partitions
```
Retention policy: configurable per-tenant, default 6 months. Expired partitions are detached and dropped.

**Lifecycle weights** (applied during QueryExperiences scoring):
```
confirmed = 1.2×    active = 1.0×    outdated = 0.5×    archived = 0.3×
```

**Epsilon-greedy exploration**: 10% of queries surface one experience below the Q threshold. This prevents premature convergence and allows recovery from incorrect initial assessments.
```
exploration_rate = 0.1  (configurable per-manifest)
if random() < exploration_rate:
    inject 1 experience with q_composite < min_q threshold
```

**New Brain RPCs**:
```protobuf
// Record an agent experience with outcome
rpc RecordExperience(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);

// Query similar past experiences, ranked by Q-value
// Request: {tenant_id, context_embedding, action_type?, min_q?: 0.6, limit: 5, exploration_rate?: 0.1}
// Response: {experiences: [{action_data, q_composite, context_summary, status}]}
rpc QueryExperiences(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);

// Update Q-values after outcome is known
// Request: {experience_id, q_action, q_hypothesis, q_relevance}
rpc UpdateExperienceQ(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
```

#### Fault Classification

Not all failures are equal. Before any Q-value update, the system classifies the failure cause:

| Fault Class | Meaning | Q-value Impact | Example |
|:------------|:--------|:---------------|:--------|
| `agent_fault` | The node's logic or LLM output caused the failure | Full penalty to the responsible node | LLM hallucination, wrong tool arguments, invalid output format |
| `infra_fault` | Infrastructure failure unrelated to agent logic | **No Q-value change** — experience discarded or marked `status='archived'` | Network timeout, OOM, database connection lost, rate limit hit |
| `upstream_fault` | An external system (BiDi host, 3rd-party API) failed | **No penalty to agent** — optional `q_relevance` note that this tool/host is unreliable | BiDi tool executor unreachable, external API 5xx |

Classification is performed by the graph compiler's error handler, which inspects the exception type (e.g., `TimeoutError` → `infra_fault`, `ValidationError` → `agent_fault`, `grpc.StatusCode.UNAVAILABLE` → `upstream_fault`). Only `agent_fault` triggers Q-value penalties.

#### Node Roles & Scoped Attribution

Each experience carries a `node_role` that determines how rewards and penalties are scoped:

| Role | Description | Q-value Rules |
|:-----|:-----------|:--------------|
| `worker` | Deterministic or LLM node that performs a bounded task (parser, embedder, enricher) | `q_action` updated **locally only** — success/failure of *this node's execution* |
| `planner` | LLM node that selects strategies, chooses paths, or generates plans | `q_hypothesis` updated when the *chosen path* succeeds or fails downstream |
| `terminal` | The final node that produces the user-facing output | `q_action` updated based on **pipeline outcome** (downstream business signals, user feedback) |
| `router` | Conditional routing function that selects graph branches | `q_hypothesis` updated when the *selected branch* leads to success or failure |

#### Reward Signals — Four Sources (OpenExp Pattern)

Q-values are updated from four complementary signal sources. Each source targets specific Q-dimensions and respects node roles:

| Source | What it measures | Which Q? | Scope | Latency |
|:-------|:----------------|:---------|:------|:--------|
| **Node execution** | Did this specific node complete without `agent_fault`? | `q_action` | **Local** — only the executing node | Real-time |
| **Session outcome** | Did the user continue the conversation / accept the output? | `q_relevance` | **Global** — all nodes in the graph run, with **positional discount** (terminal node gets full weight, earlier nodes get diminishing weight) | Real-time |
| **Explicit review** | Admin verdict in View dashboard: verified / rejected / corrected | `q_action` or `q_hypothesis` depending on verdict target | **Targeted** — the specific experience under review | Async |
| **Pipeline outcome** | External business event matched to the graph run | `q_action` for `terminal` node only; `q_hypothesis` for `planner` if plan was involved | **Attributed** — see Pipeline Outcome Resolver below | Minutes–Days |

**Positional discount** for session outcome (Global relevance):
```
discount_factor = 0.7 ^ (distance_from_terminal)

Example: 5-node linear pipeline, user abandons:
  Node 5 (terminal):  q_relevance -= delta * 1.0       (full weight)
  Node 4:             q_relevance -= delta * 0.7
  Node 3:             q_relevance -= delta * 0.49
  Node 2:             q_relevance -= delta * 0.343
  Node 1 (entry):     q_relevance -= delta * 0.24       (minimal impact)
```

#### Scoped Attribution (Graph-Aware Penalty Distribution)

When a compiled graph fails, the compiler uses `agent_traces` + `graph_run_id` to distribute penalties with surgical precision:

1. **Failed node** (`fault_class = 'agent_fault'`): Receives `q_action` penalty.
2. **Planner/Router** (if exists): If a `planner` or `router` node chose the path leading to the failed node, it receives `q_hypothesis` penalty.
3. **Preceding worker nodes**: Receive **no penalty** — their `q_action` reflects their own bounded execution, which succeeded.
4. **Infra/upstream faults**: The entire graph run is marked as `inconclusive` — no Q-value updates for any node.

#### Reward Constants

All deltas are named constants, **not hardcoded values**. Defaults are provisional — to be calibrated after Phase B pilot with real traffic data.

```python
# reward_constants.py — tunable, defaults TBD after Phase B pilot

# Node execution (Local scope)
REWARD_NODE_SUCCESS       = +0.05    # node completed without error
PENALTY_AGENT_FAULT       = -0.3     # node failed due to agent logic
# No constant for infra/upstream — Q unchanged

# Session outcome (Global scope, before positional discount)
REWARD_SESSION_CONTINUED  = +0.03    # user continued conversation
PENALTY_SESSION_ABANDONED = -0.05    # user abandoned or rejected
DISCOUNT_FACTOR           =  0.7     # per-hop decay from terminal

# Planner attribution
REWARD_PATH_SUCCESS       = +0.05    # chosen path led to success
PENALTY_PATH_FAILURE      = -0.15    # chosen path led to agent_fault

# Explicit review (View dashboard) — OVERRIDE semantics, not delta.
# Admin verdict is the highest-authority signal. It SETS the Q-value
# to a fixed level, overriding any accumulated automatic signals.
# This prevents reward hacking where auto-positive signals "outvote" a rejection.
REVIEW_VERIFIED_SET_Q     =  0.9     # admin confirmed → q forced to 0.9
REVIEW_REJECTED_SET_Q     =  0.1     # admin rejected  → q forced to 0.1

# Pipeline outcome (terminal node only)
REWARD_OUTCOME_POSITIVE   = +0.1     # external business signal confirms success
PENALTY_OUTCOME_NEGATIVE  = -0.1     # external signal indicates failure

LEARNING_RATE             =  0.1     # applied to all deltas
```

Update formula:
```
q_new = clamp(q_old + delta * LEARNING_RATE, 0.0, 1.0)
```
Initial Q-values: `0.5` (neutral). Range: `[0.0, 1.0]`.

#### Pipeline Outcome Resolver

External business events are attributed to the **terminal node** of the graph run (the node that produced the final output), not to all nodes that happen to share a `client_id`. The planner (if present) receives a secondary `q_hypothesis` update.

```
Gardener enrichment graph runs for product-42:
  [parser] → [llm_enricher] → [writer (terminal)]
  All 3 experiences share graph_run_id = "run-abc"
   ↓
... hours/days later ...
Commerce reports: product-42 match_score=0.95 (high quality)
   ↓
Resolver:
  1. Find experiences WHERE graph_run_id = "run-abc"
  2. Terminal node (writer): q_action += REWARD_OUTCOME_POSITIVE
  3. Planner node (if any):  q_hypothesis += REWARD_PATH_SUCCESS
  4. Worker nodes (parser, llm_enricher): NO CHANGE
```

Resolvers are pluggable — each project registers domain-specific outcome resolvers via manifest:
```yaml
pipeline:
  memory: true
  outcome_resolvers:
    - type: "commerce_match_quality"    # queries dealer_product.confidence
    - type: "user_continuation_rate"    # default, always active
```

**Integration with Graph Compiler**: A compiled LLM node can optionally consult past experiences before generating its prompt:
```yaml
nodes:
  - name: "planner"
    type: "llm"
    config:
      experience_lookup: true        # query agent_experiences before LLM call
      experience_min_q: 0.7          # only inject experiences above this threshold
      experience_limit: 3            # max experiences in context
```

### 3.3 Spatial Filtering (MemPalace Pattern → ltree)

ltree is already active on `knowledge_nodes.taxonomy_path` and `catalog_taxonomy.path`. Flat Memory formalizes this as a navigation system for ALL memory tables.

**Hierarchy mapping**:
```
Wing (project)  →  Room (topic/domain)  →  Drawer (specific record)

ltree path: "contextmed.medical_records.patient_analysis"
            "traverse.products.normalization"
            "pinkpony.news.cybersecurity"
```

**Spatial prefix filtering** replaces expensive vector search for scoping:
```sql
-- Instead of searching ALL 500K vectors:
SELECT * FROM knowledge_nodes WHERE embedding <=> query_vec ORDER BY 1 LIMIT 10;

-- First scope by spatial position, then vector-search within scope:
SELECT * FROM knowledge_nodes 
WHERE taxonomy_path <@ 'contextmed.medical_records'::ltree  -- ltree GIST: O(log n)
  AND embedding <=> query_vec < 0.3                          -- vector search within ~5K records
ORDER BY embedding <=> query_vec LIMIT 10;
```

**Hybrid search — RRF Fusion** (gBrain/SimpleMem pattern):
```
score = Σ(1 / (k + rank_i))    where k=60 (default)

For each query:
  1. Vector search (pgvector cosine)  → ranked list
  2. Keyword search (tsvector BM25)   → ranked list
  3. [optional] Multi-query expansion → additional ranked lists
  4. RRF fusion merges all ranked lists
  5. Dedup: best chunk per source, cosine > 0.85 collapse
```

Multi-query expansion (available at `deep` and `research` tiers): LLM generates 2–3 alternative phrasings of the query. Each phrasing produces its own ranked list, all merged via RRF.

**All new tables** (`blackboard_records`, `agent_experiences`) include `scope_path LTREE` + GIST index.

**Retrieval Depth Tiers** (Honcho reasoning tiers adapted):

| Tier | Retrieval | Token Budget | When |
|:-----|:---------|:------------|:-----|
| `shallow` | Facts only (top 10) | ~50 tokens | Simple factual queries, greetings |
| `standard` | Facts + recent episodes (5) | ~200 tokens | Default for `pipeline: memory: true` |
| `deep` | Facts + episodes + Q-ranked experiences + multi-query expansion | ~500 tokens | Complex analysis, planning |
| `research` | Full history scan + pattern analysis via Router callback LLM | ~1000+ tokens | Cross-session synthesis, medical analysis |

Tier is determined by:
1. **Manifest default**: `pipeline: memory_depth: standard` (project-level)
2. **Intent analyzer output**: Graph's first LLM node classifies query complexity → overrides manifest default
3. **Node-level override**: `config: search_depth: deep` (graph-level)

**Brain-level query planner**: Agent specifies scope and depth in search request:
```yaml
# In graph node config:
config:
  brain_scope: "contextmed.medical_records"   # narrows to Wing.Room
  search_depth: "deep"                        # shallow | standard | deep | research
```

### 3.4 Semantic Synthesis — "Sleep" Workflow (SimpleMem + Honcho + gBrain)

Worker runs a Temporal workflow that:
1. **Compresses** similar episodic events into abstracted facts (SimpleMem online synthesis)
2. **Resolves conflicts** between facts (Honcho dialectical reasoning)
3. **Updates Q-values** on experiences based on downstream outcomes
4. **Prunes** expired blackboard records (`ttl_until < now()`)
5. **Generates** peer models (theory of mind — see §3.5)
6. **Extracts entities** from recent episodes (gBrain dream cycle — entity sweep)
7. **Detects staleness** — flags facts not updated in 30+ days that have related recent episodes
8. **Resolves pipeline outcomes** — matches external business signals to tagged experiences

This extends the existing `retention.py` and planned LLM distillation from `adaptive_agent_memory.md`.

**Trigger modes** (Honcho continuous dreaming adapted):

| Mode | When | Use case |
|:-----|:-----|:---------|
| `schedule` | Nightly cron (default) | Low-traffic projects (PinkPony) |
| `threshold` | Episodic count > N since last synthesis (e.g., 50) | High-traffic projects (Commerce, Med) |
| `on_demand` | MCP tool `trigger_synthesis(tenant_id, user_id)` | Admin-initiated, debugging |

```yaml
# Manifest worker section for synthesis:
worker:
  workflows:
    - workflow_type: "memory_synthesis"
      task_queue: "brain-synthesis"
      trigger: "schedule"               # or "threshold"
      trigger_threshold: 50             # episodes since last run (for threshold mode)
      router_callbacks:
        - node_type: "llm"
          model: "anthropic/claude-haiku"
          prompt_ref: "memory_synthesize"
          max_calls: 1000
          required_scope: "router:execute_node"
  schedules:
    - id: "nightly-synthesis"
      workflow_type: "memory_synthesis"
      cron: "0 3 * * *"
      timezone: "UTC"
```

**Synthesis phases**:
```
Sleep Workflow (Worker)
  │
  ├── 1. Compress episodes → facts
  │      GetRecentEpisodes → LLM extract (Router callback) → UpsertFact
  │
  ├── 2. PII scan before storage
  │      All new/updated facts → Zero.ScanPII() → redact or reject
  │
  ├── 3. Resolve conflicts
  │      Find contradictory facts → LLM arbitrate → UpsertFact (winner)
  │      Loser marked status='contradicted' with pointer to winner
  │
  ├── 4. Update Q-values (batch)
  │      Implicit signals + View review verdicts + pipeline outcomes → compute reward → UpdateExperienceQ
  │
  ├── 5. Prune blackboard
  │      DELETE FROM blackboard_records WHERE ttl_until < now()
  │
  ├── 6. Generate peer models
  │      Analyze interaction patterns → UpsertFact(user/agent peer model)
  │
  ├── 7. Entity extraction (gBrain dream cycle)
  │      Scan recent episodes → LLM detect new entities (people, projects, concepts)
  │      → UpsertFact with source_id='synthesis', status='active'
  │
  ├── 8. Staleness detection
  │      Find facts where updated_at < now() - 30d AND related recent episodes exist
  │      → Mark status='outdated', surface in View dashboard
  │
  └── 9. Pipeline outcome resolution
        Match pending outcome signals to tagged experiences → reward
```

### 3.5 Peer Dynamics (Honcho Pattern)

Agents build "theory of mind" — models of users and other agents. These live in `user_facts` with a special `fact_key` namespace:

```
user_facts:
  (tenant, user_123, "preferred_language")    → "uk"            # user preference
  (tenant, user_123, "communication_style")   → "concise"       # user behavior model
  (tenant, agent:planner, "success_rate")     → 0.82            # agent self-model
  (tenant, agent:planner, "peer:verifier")    → "strict, often rejects first draft"  # agent-about-agent
```

No new tables needed — `user_facts` with `user_id = "agent:<agent_id>"` serves as agent self-memory, and `fact_key = "peer:<other_id>"` serves as peer model storage.

### 3.6 Context Seeds (TrustGraph Pattern)

A Context Seed is a portable, versioned knowledge package — structured data + vectors + retrieval policy bundled as a single artifact:

```yaml
# Context Seed definition (in manifest):
brain:
  seeds:
    - id: "medical_protocols_v3"
      version: 3
      source: "s3://brain-seeds/medical_protocols_v3.parquet"
      scope_path: "contextmed.protocols"
      retrieval_policy:
        default_top_k: 5
        rerank: true
        freshness_weight: 0.3
      auto_update: "weekly"
```

Seeds are imported into Brain's `knowledge_nodes` under the specified `scope_path`. Versioning enables rollback. This is a higher-level feature that builds on existing upsert infrastructure — **deferred to later phase**.

### 3.7 Worker Sandbox & Autonomous Security Scanning (Strix Pattern)

The ContextWorker executes autonomous pipelines (LLM distillation, Q-value updates, theory-of-mind generation) which introduces potential attack vectors via data poisoning (e.g., prompt injection embedded in episodic data).

To secure the worker environment, we integrate **Strix** — an autonomous AI-driven security testing agent — running within an isolated sandbox.

**Strix Sandbox Pipeline**:
1. During the Synthesis workflow, a dedicated `worker_sandbox` queue receives a mirror of newly generated knowledge nodes, peer models, and scheduled logic.
2. Strix operates autonomously against this logic, attempting prompt injections, privilege escalation (IDOR), and logic manipulation, providing concrete Proof-of-Concepts (PoCs) rather than static analysis warnings.
3. If Strix successfully exploits a vector:
   - The affected facts/experiences are immediately quarantined (`status = 'archived'`).
   - The compromised pathway is logged, and an alert is raised in the `ContextView` dashboard.

---

## 4. Integration with Graph Compiler

### 4.1 `pipeline: memory: true` — Concrete Implementation

When the `retrieval_augmented` template has `pipeline: memory: true`, the compiler auto-injects two nodes:

```
__start__ → [memory_load: platform/brain_memory_read] → intent_analyzer → ...sources... → synthesizer → [memory_save: platform/brain_memory_write] → __end__
```

**`memory_load`** (injected before first user-facing node):
1. `GetUserFacts(tenant_id, user_id)` → core facts (session-cached, TTL 5 min)
2. `GetRecentEpisodes(tenant_id, user_id, limit=5)` → recent context
3. `QueryExperiences(tenant_id, context_embedding, min_q=0.7, limit=3)` → relevant past successes
4. All injected into graph state under `state["memory"]`
5. Core facts formatted as `<core_memory>` block prepended to system prompt

**`memory_save`** (injected before `__end__`):
1. `AddEpisode(tenant_id, user_id, content=conversation_summary)` — always
2. `RecordExperience(tenant_id, agent_id, action, outcome)` — if graph succeeded
3. Fire-and-forget `auto_extract_memory()` — extracted facts piped through `Zero.ScanPII()` before storage

**Cost controls** (carried from Adaptive Agent Memory analysis):

| Parameter | Default | Purpose |
|:----------|:--------|:--------|
| `memory_auto_extract_model` | `anthropic/claude-haiku` | Cheapest model for extraction |
| `memory_auto_extract_min_messages` | 3 | Skip short exchanges |
| `memory_auto_extract_cooldown` | 60s | Per-user debounce |
| `memory_confidence_threshold` | 0.6 | Min confidence to store |
| `memory_max_core_facts` | 20 | Cap context window bloat (~500 tokens) |
| `memory_session_cache_ttl` | 300s | Facts cached per session, avoid repeated Brain calls |

### 4.2 Custom Graphs — Explicit Memory Nodes

For `template: custom`, agents explicitly add memory nodes:

```yaml
nodes:
  - name: "load_context"
    type: "platform"
    tool_binding: "brain_memory_read"
    config:
      scope_path: "contextmed.medical_records"    # spatial filter
      include_facts: true
      include_episodes: true
      include_experiences: true                   # Q-value ranked
      experience_min_q: 0.7
      state_output_key: "memory_context"

  - name: "analyze"
    type: "llm"
    config:
      state_input_mapping:
        user_query: "input"
        context: "memory_context"                 # memory injected into prompt

  - name: "save_result"
    type: "platform"
    tool_binding: "brain_blackboard_write"
    config:
      scope_path: "contextmed.analysis_results"
      ttl_seconds: 86400                          # 24h scratch data
      state_input_key: "analysis"
      state_output_key: "result_ref"              # UUID reference for downstream
```

### 4.3 Autonomous Graph — Memory-Aware Planning

Phase 7 Meta-Agent (autonomous graph generation) generates YAML that includes memory nodes. The agent has access to the `PlatformToolRegistry` catalog which lists `brain_memory_read`, `brain_blackboard_write`, `brain_experience_query` as available tools.

The Meta-Agent's system prompt includes:
```
Available memory operations:
- brain_memory_read: Load user facts, episodes, past experiences (Q-value ranked)
- brain_blackboard_write: Write intermediate results with scope_path + TTL
- brain_blackboard_read: Read by UUID reference
- brain_experience_query: Find historically successful approaches (Q-value > threshold)
- brain_experience_record: Record this execution's outcome for future learning
```

---

## 5. Execution Steps (Embedded ToDo)

### Phase A: Blackboard Infrastructure
*Depends on: Brain schema migrations*
- [x] **A.1** Create `blackboard_records` as **UNLOGGED** table + indexes (scope_path LTREE, TTL index). UNLOGGED eliminates WAL overhead for ephemeral scratch data
- [x] **A.2** Implement `WriteBlackboard` / `ReadBlackboard` gRPC RPCs. `ReadBlackboard` is strictly batched (`ids: [UUID, ...]`). Router maintains per-graph-run in-memory UUID cache to prevent N+1
- [x] **A.3** Add `blackboard_records` to RLS policies
- [ ] **A.4** Implement TTL expiration — **two-layer defense-in-depth**: (1) `pg_cron` job runs `DELETE FROM blackboard_records WHERE ttl_until < now()` every 60s — autonomous, zero dependency on Worker; (2) Worker synthesis workflow (Phase D.5) runs the same prune with metrics/logging. If Worker is down, pg_cron guarantees cleanup independently
- [ ] **A.5** Register `brain_blackboard_write` / `brain_blackboard_read` in PlatformToolRegistry
- [ ] **A.6** Tests for blackboard CRUD + RLS + TTL (including pg_cron fallback verification)

### Phase B: Experience Memory & Q-Values
*Depends on: Phase A*
- [ ] **B.1** Create `agent_experiences` as **monthly-partitioned** table (`PARTITION BY RANGE (created_at)`) + indexes. Retention: 6 months default, expired partitions dropped via `pg_partman` or Worker schedule
- [ ] **B.2** Implement `RecordExperience` / `QueryExperiences` / `UpdateExperienceQ` RPCs
- [ ] **B.3** Add to RLS policies (`tenant_tables` list in `_rls_policies()`)
- [ ] **B.4** Register `brain_experience_query` / `brain_experience_record` in PlatformToolRegistry
- [ ] **B.5** Implement fault classification in graph compiler error handler: `agent_fault` / `infra_fault` / `upstream_fault`. Only `agent_fault` triggers Q-value penalties
- [ ] **B.6** Implement scoped attribution: node_role-aware reward distribution (worker=local q_action, planner=q_hypothesis on path outcome, terminal=pipeline outcome, router=q_hypothesis on branch outcome)
- [ ] **B.7** Implement 4-source reward signal: (1) node execution (local), (2) session outcome (global with positional discount), (3) explicit user review (targeted), (4) pipeline outcome resolver (terminal node + planner attribution)
- [ ] **B.8** Implement positional discount for global session signals: `discount = 0.7^(distance_from_terminal)` — terminal node gets full weight, earlier nodes diminishing
- [ ] **B.9** Extract reward constants into tunable `reward_constants` config — all deltas named, none hardcoded. Calibrate after pilot
- [ ] **B.10** Implement memory lifecycle states: `active→confirmed→outdated→archived→contradicted→superseded→merged→deleted`. Status weights: confirmed=1.2×, active=1.0×, outdated=0.5×, archived=0.3×
- [ ] **B.11** Implement epsilon-greedy exploration: `exploration_rate=0.1` — 10% chance to surface below-threshold experiences
- [ ] **B.12** Tests for Q-value updates, fault classification, scoped attribution, positional discount, experience ranking, lifecycle transitions, exploration, spatial filtering

### Phase C: Compiler Memory Integration
*Depends on: Phase B + [Graph Compiler Phase 1](../router/high_graph_compiler.md)*
- [ ] **C.1** Implement `pipeline: memory: true` → auto-inject `memory_load`/`memory_save` nodes
- [ ] **C.2** `brain_memory_read` implements Retrieval Depth Tiers: `shallow` (facts only), `standard` (facts+episodes), `deep` (facts+episodes+experiences+multi-query), `research` (full history+LLM synthesis)
- [ ] **C.3** `brain_memory_write` records experience (with `client_id` if available) + fires auto-extract (fire-and-forget, never blocks response)
- [ ] **C.4** Auto-extracted facts piped through `Zero.ScanPII()` before storage — PII redacted or fact rejected. New facts created with `status='active'`
- [ ] **C.5** Cost controls: `memory_auto_extract_model` (Haiku), `min_messages` (3), `cooldown` (60s), `confidence_threshold` (0.6)
- [ ] **C.6** `experience_lookup: true` flag on LLM nodes — injects historical successes into prompt context with epsilon-greedy exploration
- [ ] **C.7** `pipeline: memory_depth: standard` manifest parameter → default retrieval tier
- [ ] **C.8** `pipeline: outcome_resolvers: [...]` manifest parameter → pluggable outcome matching
- [ ] **C.9** Tests: compiled graph with `memory: true` produces correct node injection, PII filtering, cost controls, retrieval tiers

### Phase D: Synthesis Workflow ("Sleep")
*Depends on: Phase B + [Graph Compiler §2.2 Worker Callback](../router/high_graph_compiler.md)*
- [ ] **D.1** Create `memory_synthesis` Temporal workflow in Worker with trigger modes (schedule, threshold, on_demand)
- [ ] **D.2** Episode compression activity (GetRecentEpisodes → LLM extract via Router callback → UpsertFact) with fact versioning (preserve old values as history)
- [ ] **D.3** Conflict resolution activity (contradictory facts → LLM arbitrate → winner stays `active`, loser → `contradicted`)
- [ ] **D.4** Q-value update activity (match experiences to outcomes → compute reward from all 5 sources)
- [ ] **D.5** Blackboard pruning activity (TTL expiration)
- [ ] **D.6** Peer model generation activity (analyze patterns → UpsertFact with `peer:` namespace)
- [ ] **D.7** Entity extraction activity (gBrain dream cycle — scan episodes → detect new entities → create facts with source_id='synthesis')
- [ ] **D.8** Staleness detection activity (flag facts with updated_at > 30d that have related recent episodes → mark `outdated`)
- [ ] **D.9** Pipeline outcome resolution activity (match pending external signals to tagged experiences → reward)
- [ ] **D.10** Register synthesis schedule + trigger mode in manifest `worker:` section
- [ ] **D.11** Tests for each synthesis activity + end-to-end workflow + trigger modes
- [ ] **D.12** Worker Sandbox (Strix): Deploy Strix container, configure autonomous vulnerability scanning against generated logic, quarantine vulnerable facts/experiences

### Phase E: Spatial Query Optimization
*Depends on: Phase A*
- [ ] **E.1** Formalize scope_path convention: `{project}.{domain}.{subdomain}`
- [ ] **E.2** Update Brain search to accept `scope_path` filter (ltree prefix match before vector search)
- [ ] **E.3** `brain_scope` config parameter on graph nodes → automatic spatial narrowing
- [ ] **E.4** Implement RRF Fusion scoring: `score = Σ(1/(60 + rank_i))` for hybrid vector+keyword search. Optional multi-query expansion at `deep`/`research` tiers
- [ ] **E.5** Intent-aware retrieval: LLM determines appropriate scope depth AND retrieval tier before search
- [ ] **E.6** Benchmark: spatial-first vs full vector search on 500K+ records. Measure per-tier latency and recall
- [ ] **E.7** **Ephemeral blackboard optimization**: Profile blackboard write/read volume. If short-TTL records (< 5 min) dominate I/O, evaluate Redis as hot-path cache for ephemeral graph state (key=UUID, TTL=native Redis EXPIRE). PostgreSQL remains source-of-truth for durable records (TTL > 5 min) and any record requiring spatial filtering (ltree), RLS, or embedding search. This is a **post-launch optimization** — Phase A starts with PostgreSQL-only

### Phase F: Context Seeds (Deferred)
- [ ] **F.1** Define seed manifest format (YAML)
- [ ] **F.2** Seed import pipeline (S3/R2 → Brain upsert with scope_path)
- [ ] **F.3** Versioned seed management (rollback, diff)
- [ ] **F.4** Auto-update mechanism via Worker schedule

### Phase G: Observability & Management (ContextView)
*Depends on: Phase B + Phase C*
- [ ] **G.1** User Facts Browser (`/admin/memory/facts/?tenant=default&user=user-123`) — table: fact_key, fact_value, confidence, source_id, updated_at. Actions: Edit, Delete, **Verify** (→ Q-value +0.3), **Reject** (→ Q-value -0.5), **Correct** (replace + confidence=1.0). Filter by source: manual / auto_extract / distillation / synthesis
- [ ] **G.2** Experience Browser (`/admin/memory/experiences/`) — table: agent_id, action_type, q_composite, context_summary, created_at. Actions: Review outcome, override Q-values. Sort by Q-value (surface worst performers)
- [ ] **G.3** Memory Stats Dashboard (`/admin/memory/stats/`) — per-tenant metrics: total episodes / facts / experiences, episodes per day (timeline), facts by source (pie: manual vs auto vs distilled), Q-value distribution (histogram), distillation history
- [ ] **G.4** MCP Server tools — `get_user_facts(user_id, tenant_id)`, `delete_user_fact(user_id, fact_key)`, `review_experience(experience_id, verdict)`, `get_memory_stats(tenant_id)`, `trigger_synthesis(tenant_id, user_id)` (on-demand distillation)
- [ ] **G.5** View review verdicts → Brain `UpdateExperienceQ` → closes the reward signal loop

### Phase H: Field-Level Encryption (Shield Integration)
*Depends on: Phase A + [Shield Phase 6](../shield/high_secrets_vault_and_encryption.md)*
- [ ] **H.1** Schema migration: add `action_data_encrypted`, `action_data_summary`, `encryption_kid` to `agent_experiences`. Add `content_encrypted`, `content_summary`, `encryption_kid` to `blackboard_records`. Add `fact_value_encrypted`, `encryption_kid` to `user_facts`
- [ ] **H.2** Brain write path: `RecordExperience` → `Zero.ScanPII()` → extract summary → `Shield.Encrypt()` → INSERT with encrypted blob + plaintext summary. Plaintext `action_data` column set to NULL
- [ ] **H.3** Brain write path: `WriteBlackboard` → same encrypt-before-insert pattern for `content` → `content_encrypted`
- [ ] **H.4** Brain write path: `UpdateUserFact` → same pattern for `fact_value` → `fact_value_encrypted`. `fact_key` stays plaintext for query/dedup
- [ ] **H.5** Brain read path: `QueryExperiences` / `QueryTrainingExperiences` → `Shield.Decrypt()` only if requesting token's tenant_id matches. Return decrypted `action_data` in gRPC response
- [ ] **H.6** Brain read path: `ReadBlackboard` → decrypt `content` on read
- [ ] **H.7** Redis cache layer: cache decrypted experiences with TTL=5min keyed by `(tenant_id, experience_id)` — avoid re-decrypting on rapid sequential reads
- [ ] **H.8** ContextView integration: Experience Browser / Facts Browser show summaries by default. "Show Details" button triggers decrypt-on-demand via Shield. Platform admin → "🔒 Encrypted"
- [ ] **H.9** Extend Shield's `RotateTenantKeyWorkflow` to re-encrypt Flat Memory tables (`agent_experiences`, `blackboard_records`, `user_facts`) alongside `agent_traces`
- [ ] **H.10** Data migration: one-time Temporal workflow encrypts all existing plaintext records with tenant's current key. Drop plaintext columns after migration verified
- [ ] **H.11** Tests: encrypt/decrypt round-trip, cross-tenant decrypt rejection, key rotation re-encryption, View summary vs detail access, cache TTL expiry

---

## 6. Security Model

### 6.1 Defense-in-Depth Layers

| Layer | Mechanism | Status | Threat Addressed |
|:------|:---------|:-------|:----------------|
| **Transport** | ContextToken in every gRPC call | ✅ Exists | Unauthenticated access |
| **Application** | `tenant_id` + `user_id` WHERE filters | ✅ Exists | Cross-tenant data leaks |
| **Database (RLS)** | `SET LOCAL app.current_tenant = '...'` before every query | ✅ Production | DBA / SQL injection bypass |
| **Field-Level Encryption** | Sensitive JSONB columns encrypted via `Shield.Encrypt()` before INSERT | 🔧 Phase H | DBA reads plaintext business data from JSONB columns |
| **PII protection** | Auto-extracted facts → `Zero.ScanPII()` before storage | 🔧 Phase C.4 | PII leaks into memory |
| **Fact poisoning** | All auto-extracted facts get `confidence < 1.0` + `source_id` tracking. Admin review in View | ✅ Via confidence + source_id | Adversarial prompt injection into facts |
| **Blackboard** | `scope_path` validates against token's allowed scopes | 🔧 New | Cross-graph data access |
| **Experiences** | Q-value writes only by the recording agent's tenant | 🔧 Via RLS | Q-value manipulation |
| **Synthesis** | Worker callbacks use attenuated tokens (router:execute_node) | 📋 From [Graph Compiler §2.2](../router/high_graph_compiler.md) | Worker privilege escalation |
| **Worker Sandbox** | Autonomous vulnerability scanning via Strix against generated logic and facts | 🔧 Phase D.12 | Logic poisoning in synthesis |

**RLS status**: Fully implemented. `_rls_policies()` generates correct SQL. `set_tenant_context()` sets `app.current_tenant` + `app.current_user` via `SET LOCAL`. `tenant_connection()` context manager applies this on every query. `brain_app` / `brain_admin` roles exist. New tables (`blackboard_records`, `agent_experiences`) need one line each in `tenant_tables` list.

### 6.2 Field-Level Encryption via Shield

**Problem**: Flat Memory stores **real business data** in JSONB columns:
- `agent_experiences.action_data` — full LLM prompt+response (product names, prices, medical records)
- `blackboard_records.content` — inter-agent shared state (may contain domain data)
- `user_facts.fact_value` — user preferences, agent self-models, peer assessments
- `episodic_events.content` — conversation fragments

Even with RLS, a DBA or anyone with `SELECT` access to PostgreSQL can read this plaintext. RLS protects against application-layer cross-tenant access, but not against direct database inspection.

**Solution**: Extend [Shield Phase 6 (Per-Tenant Trace Encryption)](../shield/high_secrets_vault_and_encryption.md) pattern to all Flat Memory tables.

```
Write path (Brain receives data via gRPC):

  Router/Worker → Brain gRPC → RecordExperience(action_data={...})
       │
       ├── 1. Zero.ScanPII(action_data)          -- redact PII first
       ├── 2. Extract summary (for View/search):
       │      context_summary = "Product match: Marmot → #42 (0.95)"
       ├── 3. Shield.Encrypt(json.dumps(action_data), tenant_id)
       │      → encrypted_blob (BYTEA) + encryption_kid
       ├── 4. INSERT INTO agent_experiences:
       │        action_data_encrypted = encrypted_blob
       │        action_data_summary = {action_type, model, tokens_used, timing_ms}
       │        encryption_kid = "traverse-v2"
       │        context_summary = "Product match: Marmot → #42 (0.95)"
       └── 5. action_data (plaintext JSONB) = NULL  -- never stored unencrypted

Read path (Experience query for distillation or agent prompt):

  Brain → Shield.Decrypt(encrypted_blob, kid)
       └── Only if requesting token has matching tenant_id
```

**Schema changes**:

```sql
-- agent_experiences: encrypt action_data
ALTER TABLE agent_experiences
    ADD COLUMN action_data_encrypted BYTEA,
    ADD COLUMN action_data_summary   JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN encryption_kid        TEXT;
-- action_data (plaintext) becomes NULL after migration, then dropped

-- blackboard_records: encrypt content  
ALTER TABLE blackboard_records
    ADD COLUMN content_encrypted BYTEA,
    ADD COLUMN content_summary   TEXT,
    ADD COLUMN encryption_kid    TEXT;

-- user_facts: encrypt fact_value
ALTER TABLE user_facts
    ADD COLUMN fact_value_encrypted BYTEA,
    ADD COLUMN encryption_kid       TEXT;
-- fact_key stays plaintext (needed for dedup/query)
-- fact_value (plaintext) → NULL after migration
```

**What stays plaintext** (needed for search/query/display):
- `context_summary` — human-readable, no sensitive data (e.g., "Product match: Marmot → #42")
- `action_data_summary` — structural metadata (`{action_type, model, tokens_used}`)
- `fact_key` — the key name (e.g., "preferred_language"), not the value
- `q_action`, `q_hypothesis`, `q_relevance` — numerical scores, no PII
- `scope_path`, `agent_id`, `graph_name` — structural metadata
- `embedding` vectors — lossy projections, not reversible to source text

**What gets encrypted** (contains real domain data):
- `action_data` → `action_data_encrypted` — full LLM I/O (products, medical records, etc.)
- `content` → `content_encrypted` — blackboard shared state
- `fact_value` → `fact_value_encrypted` — user/agent attribute values

**ContextView integration**: Same pattern as Shield Phase 6 §6.3:
- View dashboard shows `action_data_summary` by default (fast, no decryption)
- "Show Details" button triggers `Shield.Decrypt()` — only if user's token matches tenant
- Platform admin sees "🔒 Encrypted — only tenant admin can view"

### 6.3 Threat Model for Flat Memory

| # | Attacker | Access | What They Can Reach | Mitigation | Residual Risk |
|:--|:---------|:-------|:-------------------|:-----------|:-------------|
| FM-1 | **External hacker** | Network only | Nothing without valid ContextToken | gRPC + token verification | Low |
| FM-2 | **Malicious graph node** | Own LLM node execution | Own tenant's data only (RLS) | Token attenuation per-node, scope_path validation | Low |
| FM-3 | **DBA** | Full `SELECT` on Brain PostgreSQL | Encrypted blobs + plaintext summaries/metadata | Field-level encryption (Phase H). Cannot decrypt without Shield's Master Key | Low with FLE |
| FM-4 | **Rogue synthesis** | Worker process | Generate poisoned facts from adversarial episodes | Strix scanning (D.12), confidence < 1.0 for auto-generated facts, admin review in View | Medium |
| FM-5 | **Cross-tenant Q-value manipulation** | Graph execution for tenant A | Cannot write experiences for tenant B | RLS on `agent_experiences`, token tenant validation | Low |
| FM-6 | **Prompt injection via experience** | Crafted input that becomes high-Q experience | Injected text distilled into LoRA weights | Q-value threshold (0.9) + human confirmation + STaR rationale validation | Medium |
| FM-7 | **Memory poisoning via blackboard** | Write to blackboard with scope_path outside allowed scopes | Cross-graph data injection | scope_path validated against token's allowed_scopes at WriteBlackboard time | Low |
| FM-8 | **View admin credential theft** | ContextView login | Decrypt all tenant's encrypted fields via Shield | MFA for View admins, audit trail on every decrypt, session TTL | Medium |

### 6.4 Encryption Key Lifecycle

Flat Memory encryption uses the **same per-tenant key infrastructure** as Shield Phase 6 (agent_traces). No new key generation — Brain's tables share the tenant's encryption key:

```
Shield PgSecretStore:
  tenants/{tenant_id}/encryption_key_v{N}  →  per-tenant Fernet/Age key

Used by:
  ├── agent_traces.tool_calls_encrypted       (Shield Phase 6)
  ├── agent_experiences.action_data_encrypted  (Flat Memory Phase H)
  ├── blackboard_records.content_encrypted     (Flat Memory Phase H)
  └── user_facts.fact_value_encrypted          (Flat Memory Phase H)

Key rotation:
  RotateTenantKeyWorkflow (already defined in Shield Phase 6)
  → extended to re-encrypt Flat Memory tables alongside agent_traces
```

### 6.5 Performance Impact & Mitigations

| Operation | Impact | Mitigation |
|:----------|:-------|:-----------|
| **Write (encrypt before INSERT)** | +1-3ms per record (Fernet encrypt) | Negligible — Brain writes are already I/O-bound on PostgreSQL |
| **Read for agents (decrypt for prompt injection)** | +1-3ms per record | Cache decrypted experiences in Redis with TTL=5min (same as episodic cache). Shield.Decrypt called only on cache miss |
| **Read for training dataset** | +1-3ms × 5000 records = ~10s total | Acceptable — dataset synthesis is a nightly batch job, not latency-sensitive |
| **Vector search** | No impact — embeddings stay plaintext | Embedding is a lossy projection, not reversible to source |
| **ContextView browse** | No impact for summary view; +50-100ms for detail decrypt | Decrypt-on-demand, not bulk |

---

## 7. Migration from Adaptive Agent Memory Plan

This plan **supersedes** `high_adaptive_agent_memory.md`. All four phases are absorbed:

| Adaptive Memory Phase | Flat Memory Phase | What changed |
|:---------------------|:-----------------|:-------------|
| Phase 1: Core Memory Injection (Letta) | → Phase C.1–C.2 | Middleware → compiler-level auto-inject. Session caching preserved (TTL 5 min). Per-agent opt-in → `pipeline: memory: true/false` in manifest |
| Phase 2: LLM Distillation (Hindsight) | → Phase D.2 | Standalone Worker job → Temporal workflow activity with Router callback. Distillation prompt + confidence threshold preserved |
| Phase 3: Auto-Extract (Mem0) | → Phase C.3–C.5 | chat.py hook → `brain_memory_write` platform node. Fire-and-forget preserved. PII check via Zero added. All cost controls preserved: model (Haiku), min_messages (3), cooldown (60s), confidence (0.6) |
| Phase 4: Observability (View) | → Phase G | Expanded: Facts Browser + Experience Browser + Memory Stats + MCP tools + **review verdicts as reward signal** |

`high_adaptive_agent_memory.md` retains value as **implementation reference** — its Python code (Core Memory Formatter, Auto-Extract Module, Distillation Module) remains valid for implementing the corresponding Flat Memory phases.

The key upgrade: memory is no longer a **tool agents call** — it's a **medium agents inhabit**. Core Memory Injection moves from a middleware hack to a compiler-level feature.

---

## 8. Capacity Planning & DB Load Profile

To validate Brain PostgreSQL as a single point of truth without it becoming a throughput bottleneck (especially under Pass-by-Reference architecture), below is the structural capacity model for a minimal 1 CPU / 1 GB RAM VPS with NVMe storage.

### 8.1 Operation Cost Baseline
With `shared_buffers` at ~256 MB:
- **UNLOGGED `blackboard_records` INSERT**: ~0.05ms (no WAL)
- **Standard INSERT** (`episodes`, `experiences`): ~0.15ms
- **SELECT by UUID PK**: ~0.05ms
- **`pgvector` HNSW search** (1536-dim, 10K vectors): **3-7 ms**
- **Vector search with `ltree` scope restriction**: **2-5 ms**

**Bottleneck**: Vector search is the only operation with >1ms latency.

### 8.2 Scenario Profiles

| Scenario | DB Time (ms/run) | QPS / Peak Load | Real-World Concurrency Limit (1 CPU) |
|:---------|:-----------------|:----------------|:--------------------------------------|
| **Simple RAG (`pipeline: memory: true`)** <br/>*4 SELECTs, 1 Vector, 2 INSERTs.* | **~8 ms** | 1 vector search dominates. | **50–100 concurrent sessions**<br/>(Bot waits for LLM >99% of total 3s response time). |
| **Batch Enricher (20 products/batch)** <br/>*1 Vector, 40 INSERTs, 1 Episode.* | **~12 ms** | 43 DB ops, heavily constrained by 1 vector search. | **20–30 concurrent batches**<br/>(Can process 400-600 products/sec throughput globally). |
| **Autonomous DAG (10 sub-agents)** <br/>*11 Vectors, 20 UNLOGGED, 5 BATCH Reads.* | **~80 ms** | 11 vector searches dominate execution path. | **10–15 concurrent multi-agent meshes**<br/>(LLM inference time 10-20s masks DB latency). |

### 8.3 Scaling Limits & Walls
PostgreSQL on minimal hardware will effortlessly support the Flat Memory pattern for internal workflows, provided these boundaries are respected:
1. **The 50K Vector Envelope**: Once active `agent_experiences` exceed ~50,000, the HNSW index will evict from the 256 MB `shared_buffers`, degrading vector search to 15-30ms (NVMe limit).
2. **Mitigation**: `scope_path (ltree)` routing is critical Phase E optimization — it restricts the scanned vectors from 50K to 5K per tenant/domain, restoring sub-5ms performance.

---

## 9. Success Metrics

| Metric | Target | Source |
|:-------|:-------|:-------|
| Core memory injection latency | < 50ms per turn (with session caching) | Adaptive Memory Phase 1 |
| Auto-extract cost | < $0.001 per conversation turn | Adaptive Memory Phase 3 |
| Fact distillation accuracy | > 80% relevant facts (measured via View review) | Adaptive Memory Phase 2 |
| Episode storage reduction | > 70% episodes distilled after 30 days | Adaptive Memory Phase 2 |
| Q-value prediction accuracy | > 65% — experiences with q > 0.7 lead to successful outcomes | OpenExp |
| Spatial filtering speedup | > 10x vs full vector search on 500K+ records | MemPalace |
| Blackboard TTL compliance | 100% — no expired records persist > 1 hour past TTL | New |
| View review coverage | > 30% of auto-extracted facts reviewed within 7 days | Honcho |
| PII leak rate | 0 — no PII stored in user_facts without Zero.ScanPII pass | New |
| Lifecycle coverage | > 50% of auto-extracted facts reach `confirmed` within 14 days | OpenExp |
| Exploration discovery rate | > 5% of below-threshold experiences rehabilitated per month | OpenExp |
| Pipeline outcome resolution | > 80% of tagged experiences receive external outcome signal within 7 days | OpenExp |
| Entity auto-detection | > 70% of new entities in episodes detected during synthesis | gBrain |
| RRF recall improvement | > 15% recall improvement vs vector-only search at equal token budget | gBrain |

---

## 9. External Memory Type References

| Memory Type | Definition | Source Systems | Flat Memory Mapping |
|:-----------|:-----------|:--------------|:-------------------|
| **Episodic** | Session-based event records, timestamped | [SimpleMem](https://github.com/aiming-lab/SimpleMem) (dialogue stages), [Honcho](https://honcho.dev/) (messages), [gBrain](https://github.com/garrytan/gbrain) (timeline) | `episodic_events` table |
| **Semantic** | Distilled facts, entity attributes | SimpleMem (synthesized units), gBrain (compiled truth), [MemPalace](https://github.com/MemPalace/mempalace) (drawers) | `user_facts` table |
| **Procedural** | Action-outcome pairs with learned value | [OpenExp](https://github.com/anthroos/openexp) (Q-value experiences), Honcho (conclusions) | `agent_experiences` table |
| **Working/Blackboard** | Ephemeral shared state with TTL | [TrustGraph](https://github.com/trustgraph-ai/trustgraph) (context cores) | `blackboard_records` table |
| **Spatial** | Hierarchical navigation (Wing/Room) | MemPalace (palace structure), TrustGraph (ontology paths) | `scope_path LTREE` on all tables |
| **Peer/Social** | Models of other agents/users | Honcho (peer dynamics), gBrain (people pages), MemPalace (specialist agents) | `user_facts` with `peer:` namespace |
| **Compiled** | Best-current-understanding, periodically rewritten | gBrain (compiled truth above `---`) | `user_facts` (with lifecycle states) |
| **Context Seed** | Portable versioned knowledge package | TrustGraph (context cores) | Phase F: `brain.seeds` manifest |

### Research Papers & Source Links

- **SimpleMem**: [arXiv:2601.02553](https://arxiv.org/abs/2601.02553) — Semantic lossless compression, 43.24% F1 with 30× fewer tokens
- **OpenExp**: [arXiv:2603.07360](https://arxiv.org/abs/2603.07360) — Q-learning memory, outcome-based rewards, 5 reward paths
- **gBrain**: https://github.com/garrytan/gbrain — Compiled truth + timeline, dream cycle, entity-centric pages, RRF fusion
- **MemPalace**: https://github.com/MemPalace/mempalace — 96.6% LongMemEval (verbatim raw mode), wing/room spatial structure
- **Honcho**: https://honcho.dev/ | https://docs.honcho.dev/ — Peer dynamics, tiered reasoning depth, continuous dreaming, Neuromancer reasoning
- **TrustGraph**: https://github.com/trustgraph-ai/trustgraph — Graph-native infrastructure, context cores, ontology-structured retrieval
- **Strix**: https://github.com/usestrix/strix — Autonomous AI-driven security testing agent, worker sandbox vulnerability hunting


# ==========================================================================
# FILE: docs/plans/brain/high_sqlite_vec_backend_parity_export.md
# ==========================================================================

# SQLite-Vec Brain Backend Parity & Export
**Initiative**: `services/brain` local storage backend
**Priority**: High
**Status**: ✅ Implemented

## 1. Context & Goal
ContextUnity needs a local Brain backend backed by SQLite/`sqlite-vec` so `contextunity local up` can run without Postgres. The local backend must be useful for operator/developer workflows, but it must not become a privileged platform bypass or a second divergent Brain implementation.

Current local work introduced `services/brain/src/contextunity/brain/storage/sqlite_vec_store.py`, but it is already a 690-line monolith and is drifting toward a hand-copied Postgres implementation. The production Postgres backend is modular (`base.py`, `blackboard.py`, `traces.py`, `taxonomy.py`, `graph.py`, `search.py`, `episodes.py`, `helpers.py`), while SQLite currently combines schema, serialization, graph, vector search, blackboard, traces, taxonomy, episodes, and facts in one file.

**Critical discovered bug**: Brain handlers do **not** call the legacy SQLite methods `blackboard_write(tenant, key, value, user_id)` / `blackboard_read(tenant, key)`. `services/brain/src/contextunity/brain/service/handlers/blackboard.py` calls `self.storage.write_blackboard(tenant_id=..., scope_path=..., content=..., metadata=..., ttl_seconds=..., created_by=...)` and `self.storage.read_blackboard(ids=..., tenant_id=...)`. Therefore a key-value blackboard is not contract-compatible. Local Brain blackboard must implement the Postgres-shaped UUID record API with `scope_path`, `ttl_seconds`, `created_by`, JSON `content`, JSON `metadata`, and tenant-filtered batched reads.

**Goal**: make SQLite/`sqlite-vec` a contract-compatible local Brain backend with portable export/import into full Postgres platform setup.

**Rationale & Impact (MANDATORY)**:
- **Developer experience**: `contextunity local up` should work on a laptop without Docker/Postgres for basic Brain, Router, Worker, and View flows.
- **No throwaway data**: local experimentation must be exportable into the full platform instead of being trapped in `~/.contextunity/*.sqlite3`.
- **No backend drift**: Brain service handlers should depend on a shared storage contract, not on Postgres-specific or SQLite-specific accidental methods.
- **Security posture**: local mode may degrade infrastructure, but it must preserve tenant scoping, token/interceptor seams, provenance, and explicit unsupported-mode errors.
- **Maintainability**: no file in the new SQLite backend may exceed the 400-line rule; logic must be split by domain like Postgres.

## 2. Boundaries & Invariants

### Affected files/directories
- `services/brain/src/contextunity/brain/storage/sqlite_vec_store.py` — **deleted** (monolith removed, no compatibility wrapper).
- `services/brain/src/contextunity/brain/storage/sqlite/` — modular SQLite backend (12 domain modules).
- `services/brain/src/contextunity/brain/storage/contracts.py` — canonical `KnowledgeStoreProtocol` (17 methods).
- `services/brain/src/contextunity/brain/storage/portable/` — archive package (models, writer, reader, importer).
- `services/brain/src/contextunity/brain/storage/postgres/store/*.py` — adapted where needed for shared protocol.
- `services/brain/src/contextunity/brain/service/local.py` — wired to modular SQLite backend.
- `services/brain/tests/unit/test_storage_contract.py` — contract compliance tests.
- `services/brain/tests/unit/test_storage_parity.py` — shared parity tests.
- `services/brain/tests/unit/test_portable_archive.py` — archive export/import/idempotency tests.
- `packages/cli/src/contextunity/cli/main.py` — `brain-export` and `brain-validate` CLI commands.

### Hard invariants
- **No direct production `pb2.ContextUnit` construction in storage logic.** gRPC handlers and SDK must use Pydantic `ContextUnit`/payload models with provenance.
- **No RLS bypass in production path.** Postgres import must go through `PostgresKnowledgeStore` methods, not raw SQL inserts into production tables.
- **No privileged CLI shortcut.** Export/import commands must call official Brain SDK/gRPC or explicit Brain service methods; CLI must not open Postgres directly.
- **No tenantless writes.** Every stored/exported record must carry `tenant_id`; user-scoped data must carry `user_id` or explicit `null` if service-scoped.
- **No project/business defaults.** Platform code must not bake in Traverse/commerce/customer IDs. Use `default` only for local developer bootstrap if explicitly documented.
- **No silent degradation.** Unsupported local operations must return typed `UnsupportedLocalModeError`/`ConfigurationError`-style errors, not empty success.
- **No 400+ line files.** Split any new or existing touched module before completion.
- **No raw DB dump as canonical migration.** SQLite file copy is allowed only as debug backup; platform migration uses portable archive v1.

## 3. Target Architecture (Implemented)

```text
services/brain/src/contextunity/brain/storage/
  contracts.py          # KnowledgeStoreProtocol (17 methods)
  portable/             # Portable Archive v1 package
    __init__.py          # public API re-exports
    models.py            # Pydantic records (extra='forbid')
    writer.py            # BrainPortableArchiveWriter
    reader.py            # BrainPortableArchiveReader + validation
    importer.py          # import_portable_archive (idempotent)
  sqlite/
    __init__.py
    store.py             # composed facade implementing KnowledgeStoreProtocol
    connection.py        # connection lifecycle helpers
    schema.py            # DDL + schema_version management only
    codecs.py            # JSON/vector serialization helpers
    blackboard.py        # write/read/prune blackboard (UUID record API)
    traces.py            # log_trace/get_traces
    taxonomy.py          # upsert_taxonomy/get_all_taxonomy
    graph.py             # upsert_graph/graph_search
    search.py            # hybrid_search vector/text approximation
    episodes.py          # add/get/count/delete episodes
    facts.py             # upsert_fact/get_user_facts
```

`sqlite_vec_store.py` — **deleted**. All imports migrated to `from contextunity.brain.storage.sqlite import SqliteVecStorageBackend`. No backward-compatibility wrapper; this is a new contract.

## 4. Storage Contract

Create `KnowledgeStoreProtocol` in `storage/contracts.py`. Start with methods actually used by Brain handlers, not every internal Postgres helper.

Minimum required contract:

```python
from typing import Any, Protocol

class KnowledgeStoreProtocol(Protocol):
    async def ensure_schema(self, include_commerce: bool = False, vector_dim: int = 1536) -> None: ...

    async def write_blackboard(
        self,
        *,
        tenant_id: str,
        scope_path: str,
        content: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        ttl_seconds: int | None = None,
        created_by: str | None = None,
    ) -> dict[str, Any]: ...
    async def read_blackboard(self, *, ids: list[str], tenant_id: str) -> list[dict[str, Any]]: ...
    async def prune_expired_blackboard(self, *, tenant_id: str | None = None) -> int: ...

    async def log_trace(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_traces(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]: ...

    async def upsert_taxonomy(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_all_taxonomy(self, *, tenant_id: str, domain: str | None = None) -> list[dict[str, Any]]: ...

    async def upsert_graph(self, nodes: list[Any], edges: list[Any], *, tenant_id: str, user_id: str | None = None) -> Any: ...
    async def graph_search(self, *args: Any, **kwargs: Any) -> list[Any]: ...
    async def hybrid_search(self, *args: Any, **kwargs: Any) -> list[Any]: ...

    async def add_episode(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_recent_episodes(self, *args: Any, **kwargs: Any) -> list[Any]: ...
    async def count_episodes(self, *args: Any, **kwargs: Any) -> int: ...
    async def get_old_episodes(self, *args: Any, **kwargs: Any) -> list[Any]: ...
    async def delete_old_episodes(self, *args: Any, **kwargs: Any) -> int: ...

    async def upsert_fact(self, *args: Any, **kwargs: Any) -> Any: ...
    async def get_user_facts(self, *args: Any, **kwargs: Any) -> list[Any]: ...
```

Then tighten `Any` to existing domain models as each parity test lands. Do not invent a huge abstract base class first.

## 5. Portable Archive v1 (Implemented)

Canonical archive format in `storage/portable/` package. Import path:
```python
from contextunity.brain.storage.portable import (
    BrainPortableArchiveWriter,
    BrainPortableArchiveReader,
    import_portable_archive,
)
```

Directory format:

```text
brain-export-v1/
  manifest.json
  records.jsonl
  embeddings.jsonl
```

`manifest.json` required fields:

```json
{
  "format": "contextunity.brain.portable.v1",
  "source_backend": "sqlite-vec",
  "schema_version": 1,
  "vector_dim": 1536,
  "created_at": "2026-05-07T00:00:00Z",
  "record_counts": {},
  "tenants": ["default"]
}
```

`records.jsonl` record types:

```json
{"type":"blackboard","tenant_id":"...","id":"uuid","scope_path":"graph.step1","content":{},"metadata":{},"created_by":"agent-x","created_at":"...","ttl_until":null}
{"type":"trace","tenant_id":"...","trace_id":"uuid","agent_id":"gardener","session_id":null,"graph_name":"...","tool_calls":[],"token_usage":{},"timing_ms":null,"metadata":{},"created_at":"..."}
{"type":"taxonomy","tenant_id":"...","domain":"product","name":"Gear","path":"product.gear","keywords":["outdoor"],"metadata":{}}
{"type":"knowledge_node","tenant_id":"...","id":"...","content":"...","node_kind":"concept","metadata":{},"embedding_ref":"emb:node:abc123"}
{"type":"knowledge_edge","tenant_id":"...","source_id":"...","target_id":"...","relation":"...","weight":1.0,"metadata":{}}
{"type":"episode","tenant_id":"...","user_id":"...","episode_id":"...","content":"...","session_id":null,"metadata":{},"created_at":"...","embedding_ref":"emb:episode:xyz"}
{"type":"fact","tenant_id":"...","user_id":"...","fact_key":"favorite_color","fact_value":"blue","confidence":1.0,"source_id":null}
```

Rules (all enforced):
- Every line validates with Pydantic `ConfigDict(extra="forbid")`.
- Export is explicit tenant selection only.
- Import is idempotent: `INSERT OR REPLACE` for blackboard, traces, episodes; `ON CONFLICT DO UPDATE` for facts, taxonomy, graph nodes/edges.
- Import raises `StorageError` on any failure — no silent degradation.
- Embeddings are exported, validated (dim check), and imported for both episodes and graph nodes.
- Archive dimension validated against manifest before import.

## 6. Execution Steps (Completed)

### Phase 0 — Safety baseline ✅
- [x] Verified handler method names match Postgres contract.
- [x] Import smoke tests pass for `local.py`, `worker.local`.
- [x] Handler/storage usage scan completed — 17 required methods identified.

### Phase 1 — Define contract ✅
- [x] Created `contracts.py` with `KnowledgeStoreProtocol` (17 methods).
- [x] `test_storage_contract.py` — 45 tests verifying both backends expose required methods.

### Phase 2 — Split SQLite monolith ✅
- [x] Created `sqlite/` package with 12 modules: `store.py`, `connection.py`, `schema.py`, `codecs.py`, `blackboard.py`, `traces.py`, `taxonomy.py`, `graph.py`, `search.py`, `episodes.py`, `facts.py`.
- [x] `sqlite_vec_store.py` deleted — no backward-compatibility wrapper. Zero references remain.
- [x] All files under 400 lines (max: 250).
- [x] Canonical import: `from contextunity.brain.storage.sqlite import SqliteVecStorageBackend`.

### Phase 3 — Local parity behavior ✅
- [x] Blackboard parity: UUID record API, `scope_path`, `ttl_seconds`, `created_by`, tenant filtering, TTL exclusion.
- [x] Traces parity: tenant/session/agent filters.
- [x] Taxonomy parity: domain filtering, stable paths.
- [x] Graph parity: upsert nodes/edges, `graph_search(max_hops=N)` with iterative BFS.
- [x] Search parity: `sqlite-vec` vector search + FTS text fallback.
- [x] Episodes/facts parity: add/get/count/delete episodes, upsert/get facts.
- [x] `test_storage_parity.py` — 27 parity tests.

### Phase 4 — Export/import implementation ✅
- [x] Created `storage/portable/` package:
  - `models.py` — 7 record models + `PortableManifest` + `EmbeddingRecord` (all `extra="forbid"`).
  - `writer.py` — `BrainPortableArchiveWriter` with direct SQL export for all record types + embeddings.
  - `reader.py` — `BrainPortableArchiveReader` with validation, embedding ref consistency, dim checks.
  - `importer.py` — `import_portable_archive()` with:
    - Idempotent import for all record types (`INSERT OR REPLACE` for SQLite).
    - Embedding restore for episodes and graph nodes.
    - `tenant_map` remapping.
    - `dry_run=True` default (safe by default).
    - `StorageError` on any failure — no silent degradation.
- [x] `test_portable_archive.py` — 24 tests including idempotency for blackboard, traces, episodes.

### Phase 5 — Service and CLI integration ✅
- [x] `local.py` wired to `SqliteVecStorageBackend` from `storage.sqlite`.
- [x] CLI commands: `contextunity local brain-export`, `contextunity local brain-validate`.
- [x] CLI imports from `contextunity.brain.storage.portable`.

### Phase 6 — Verification gate ✅
- [x] 96/96 tests pass (45 contract + 27 parity + 24 archive).
- [x] 0 ruff errors.
- [x] All files under 300 lines.
- [x] Import smoke: `sqlite`, `portable`, `local`, `cli` — all OK.

## 7. Acceptance Criteria
- [x] `sqlite_vec_store.py` deleted — replaced by `storage/sqlite/` package (12 modules, max 250 lines).
- [x] SQLite and Postgres backends satisfy `KnowledgeStoreProtocol` (17 methods, 45 contract tests).
- [x] Local Brain supports all 7 domains at contract level: blackboard, traces, taxonomy, graph, search, episodes, facts.
- [x] Blackboard passes handler-shaped tests: `write_blackboard` → `read_blackboard`, tenant mismatch returns empty, TTL exclusion/prune works.
- [x] `max_hops` in local graph search is not silently ignored (iterative BFS).
- [x] Portable archive v1 exports all record types including embeddings, dry-run validates before import.
- [x] Import is fully idempotent — double-import produces no duplicates (tested for blackboard, traces, episodes).
- [x] Import raises `StorageError` on any error — no silent partial success.
- [x] Postgres import path uses official store methods, not raw SQL.
- [x] 96/96 tests pass, 0 ruff errors.

## 8. Design Decisions
> [!NOTE]
> This plan intentionally avoids making SQLite a perfect production Postgres clone. The target is **contract-level local compatibility plus portable export/import**, not database-level feature parity.

Key decisions made during implementation:
1. `storage/contracts.py` + `storage/sqlite/` package — approved.
2. `sqlite_vec_store.py` deleted without backward-compat wrapper — no consumers remained.
3. `storage/portable/` package (not flat files) — clean separation of writer/reader/importer.
4. Import uses `INSERT OR REPLACE` directly for SQLite (bypasses store API for idempotency); Postgres fallback uses official store methods.
5. Episode export uses direct SQL query, not `get_old_episodes()` — the latter's `<` timestamp comparison loses records created at the current second.


# ==========================================================================
# FILE: docs/plans/commerce/high_brain_direct_call_migration.md
# ==========================================================================

# Commerce → Brain Direct Call Migration

**Initiative**: `extensions/commerce/`, `services/router/`, `services/worker/`
**Priority**: High
**Status**: 📋 Planning
**Date**: 2026-05-11
**Phase**: Post Phase 3

## 1. Context & Goal

Commerce extension currently calls `BrainClient` **directly** from the Django process — bypassing Router pipelines and Worker batch infrastructure. This is legacy from early Commerce development when Brain was tightly coupled to the harvester.

The platform already has the proper infrastructure:
- **Router graph pipelines** (Gardener, Enricher, Writer) for AI-orchestrated operations
- **Worker** (Temporal) for batch offloading heavy data operations
- **BiDi stream** for federated tool execution

All direct `BrainClient` usage in extensions violates the architectural boundary: **extensions call Router/Worker only; BrainClient stays platform-internal**.

See: `packages/core/src/contextunity/core/sdk/clients/brain/base.py` — `_get_metadata()` documents this as legacy that needs Phase 3 migration.

### Rationale & Impact

- **Security**: Direct calls bypass Router's token forwarding and Shield firewall. Commerce creates its own service tokens via `get_brain_service_token("commerce")` — a pattern that doesn't scale to multi-tenant isolation.
- **Observability**: Direct calls skip Router traces (Langfuse, BrainAutoTracer). Brain operations from Commerce are invisible to the platform observability stack.
- **Coupling**: Commerce has a hard dependency on Brain gRPC protos and `BrainClient` internals. Any Brain API change breaks Commerce directly instead of being absorbed by Router.
- **Consistency**: The same upsert/search operations are available through Router platform tools (`brain_search`, `brain_ingest`). Having two paths means two sets of bugs.

## 2. Boundaries & Invariants

### Must Preserve
- Product sync functionality (upsert on save/create)
- Taxonomy search/match for harvester normalization
- Matcher activities that query Brain for similarity
- Batch sync management commands

### Will Change
- Commerce → Brain direct calls become Commerce → Router/Worker calls
- `commerce/core/clients.py` stops re-exporting `BrainClient`
- `commerce/harvester/services/brain_client.py` (BrainTaxonomyClient) replaced with Router platform tool calls
- `commerce/tasks/brain_sync.py` migrates to Worker Temporal workflow

### Anti-Pattern Being Eliminated

```python
# LEGACY — extension calls Brain directly
from contextunity.core.sdk import BrainClient
from contextunity.core.tokens import get_brain_service_token

token = get_brain_service_token("commerce")
async with BrainClient(token=token) as client:
    await client.upsert(...)  # Bypasses Router, no observability
```

```python
# TARGET — extension calls Router/Worker
from contextunity.core.sdk import RouterClient
# or via Worker Temporal workflow for batch operations
```

## 3. Current Direct Call-Sites

| File | Operation | Frequency | Migration Target |
|------|-----------|-----------|------------------|
| `tasks/brain_sync.py` | `client.upsert()` — sync Product/DealerProduct | Per-save signal + batch | Worker Temporal workflow |
| `harvester/services/brain_client.py` | `BrainTaxonomyClient.search_taxonomy()` — vector/exact match | Per-product during normalization | Router `brain_search` platform tool via BiDi |
| `harvester/utils/normalizer.py` | Uses `BrainTaxonomyClient` | During harvester runs | Same as above |
| `modules/matcher/activities.py` | `client.search()` — similarity for matching | Temporal activity | Router platform tool or keep as Worker-internal |
| `core/management/commands/taxonomy.py` | `client.upsert()` — taxonomy bootstrapping | One-off CLI command | Worker Temporal workflow |
| `harvester/management/commands/taxonomy_sync.py` | `BrainClient` for taxonomy sync | One-off CLI command | Worker Temporal workflow |
| `core/clients.py` | Re-exports `BrainClient` | Import hub | Remove `BrainClient` re-export |

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Worker Batch Workflows (brain_sync, taxonomy)

- [ ] **1.1** Create `worker/workflows/commerce_brain_sync.py` — Temporal workflow that accepts product IDs, calls Brain via Router platform tool
- [ ] **1.2** Migrate `tasks/brain_sync.py` to dispatch to Worker workflow instead of direct Brain call
- [ ] **1.3** Migrate `taxonomy.py` and `taxonomy_sync.py` management commands to dispatch to Worker
- [ ] **1.4** Verify signal-triggered per-product sync still works through Worker dispatch

**Why**: These are batch/background operations. Worker already handles Commerce batch jobs (harvester schedules). Brain sync is the same pattern.

### Phase 2: Harvester Taxonomy Search via Router

- [ ] **2.1** Ensure Router has a `brain_search` platform tool that supports taxonomy domain filtering
- [ ] **2.2** Replace `BrainTaxonomyClient` in `harvester/services/brain_client.py` with Router call via BiDi or RouterClient
- [ ] **2.3** Update `normalizer.py` to use the new taxonomy search path
- [ ] **2.4** Performance test: ensure Router hop doesn't degrade harvester throughput for bulk normalization runs

**Why**: Taxonomy search is the most latency-sensitive path. Needs validation that the extra Router hop is acceptable, or batch the requests.

### Phase 3: Matcher Activities

- [ ] **3.1** Evaluate: matcher activities run inside Temporal (Worker). Should they call Brain directly (Worker is a platform service) or go through Router?
- [ ] **3.2** If Worker-internal Brain calls are acceptable (Worker IS a platform service), document this as the exception pattern
- [ ] **3.3** If not, route through Router platform tools

**Why**: Worker is a platform service — it legitimately holds service tokens. The question is whether matcher should use Router's orchestration or Worker's direct Brain access.

### Phase 4: Cleanup

- [ ] **4.1** Remove `BrainClient` re-export from `commerce/core/clients.py`
- [ ] **4.2** Delete `commerce/harvester/services/brain_client.py` (BrainTaxonomyClient)
- [ ] **4.3** Update Commerce `modules/__init__.py` docstring — remove `BrainClient` from listed gRPC clients
- [ ] **4.4** Run Commerce test suite — fix any remaining direct Brain references

### Phase 5: Verification & Documentation

- [ ] **5.1** `grep -rn "BrainClient" extensions/commerce/` returns zero results (excluding tests that mock it)
- [ ] **5.2** End-to-end: product save → signal → Worker → Router/Brain upsert → verified in Brain
- [ ] **5.3** End-to-end: harvester run → taxonomy search via Router → normalization succeeds
- [ ] **5.4** Update Commerce AGENTS.md with the new boundary rule
- [ ] **5.5** MemPalace sync for changed files

## 5. User Review Required

> [!IMPORTANT]
> **Key decisions needed:**
> 1. **Matcher activities** (Phase 3): Worker is a platform service. Should its Temporal activities call Brain directly, or route through Router? Direct is simpler and lower-latency for internal batch jobs.
> 2. **Taxonomy search latency** (Phase 2.4): Harvester normalizes thousands of products. The extra Router hop may need batching or a dedicated fast-path platform tool.
> 3. **Signal-triggered sync**: Currently `post_save` → sync task. Should this become `post_save` → Worker dispatch (async), or is the current sync pattern acceptable with just the Brain call replaced?


# ==========================================================================
# FILE: docs/plans/commerce/high_migrate_content_tools_to_llm_nodes.md
# ==========================================================================

# Migrate Content Platform Tools → LLM Nodes
**Initiative**: Commerce / Router Architecture
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

### What
6 content platform tools (`router_classify`, `router_generate_content`, `router_review_content`, `router_filter_content`, `router_plan_content`, `router_match_semantic`) currently embed LLM calls inside tool executors. They bypass the standard node architecture by calling `model_registry.create_llm()` and `llm.generate()` directly.

### Why
This violates the Cortex separation of concerns:
- **Nodes** = LLM invocations (planner, verifier, visualizer). Compiler manages model resolution, tracing, PII, token accounting.
- **Tools** = data operations (SQL exec, federated RPC, Brain search). Pure I/O, no LLM.

Content tools are hybrids — registered as tools but secretly calling LLMs. This causes:
1. **No PII protection** — `secure_node` wrapper only intercepts node executors, not tool internals.
2. **No token tracking** — LLM calls inside tools bypass `_token_usage` accumulation.
3. **No tracing** — LangChain callback manager not wired, calls invisible in Langfuse.
4. **Duplicate model resolution** — `require_model_key()` + `model_registry.create_llm()` duplicates what `make_llm_node` already does.
5. **Manifest confusion** — `type: tool` with `tool_binding: router_generate_content` hides that an LLM call happens.

### Target
Replace each `type: tool` + `tool_binding: router_*` manifest entry with `type: llm` + `prompt_ref` pointing to the relevant prompt. The LLM node executor already supports `state_input_key`, `state_output_key`, `output_format` — matching the content tools' current config.

## 2. Boundaries & Invariants

### Files Affected

#### Delete (content tool infrastructure)
- [ ] `services/router/src/.../platform_tools/helpers/content.py` — `require_model_key()`, `run_text_generation()`
- [ ] `services/router/src/.../platform_tools/content.py` — all 6 executor functions + 6 config schemas + `register_router_content_tools()`

#### Modify (registration)
- [ ] `services/router/src/.../platform_tools/__init__.py` — remove `register_router_content_tools` import and call (L168-170)

#### Migrate (manifests)
- [ ] `services/router/src/.../compiler/templates/enricher.yaml` — `enrich` node: `type: tool` → `type: llm`; `review` node: `type: tool` → `type: llm`
- [ ] `services/router/src/.../compiler/templates/gardener.yaml` — `classify` node: `type: tool` → `type: llm`
- [ ] `services/router/src/.../compiler/templates/news_pipeline.yaml` — `filter`, `plan`, `generate` nodes: `type: tool` → `type: llm`

#### Create (prompts — if not already externalized)
- [ ] Ensure each manifest node has a `prompt_ref` pointing to a prompt module, or inline `system_prompt` in node config. Currently the tools read `system_prompt` from state — this must move to the node's `prompt_ref`.

### Invariants
- `federated:*` tool bindings remain unchanged — these are real data tools.
- LLM node executor (`make_llm_node`) must not be modified — it already supports all needed features.
- `PlatformToolRegistry` must not break — just fewer tools registered.
- Commerce graph behavior must be identical post-migration (same prompts, same models, same I/O keys).

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Audit & Prompt Extraction
- [ ] **Identify prompt sources**: For each content tool, trace where `system_prompt` comes from at runtime (state? hardcoded? project config?). Map prompt → graph node.
- [ ] **Create prompt modules** if needed: Each `type: llm` node requires either `prompt_ref: "module::VAR"` or inline `system_prompt` in config.

### Phase 2: Manifest Migration
- [ ] **enricher.yaml** — Convert `enrich` and `review` nodes:
  ```yaml
  # Before:
  - name: enrich
    type: tool
    tool_binding: router_generate_content
    config:
      tool_config:
        input_key: product_context
        output_key: enriched_content

  # After:
  - name: enrich
    type: llm
    prompt_ref: "contextunity.commerce.prompts.enricher::ENRICH_PROMPT"
    config:
      state_input_key: product_context
      state_output_key: enriched_content
      output_format: json
      temperature: 0.7
  ```
- [ ] **gardener.yaml** — Convert `classify` node similarly.
- [ ] **news_pipeline.yaml** — Convert `filter`, `plan`, `generate` nodes.

### Phase 3: Cleanup
- [ ] **Delete** `platform_tools/helpers/content.py` (entire file).
- [ ] **Delete** `platform_tools/content.py` (entire file).
- [ ] **Remove registration** from `platform_tools/__init__.py`:
  - Delete `from .content import register_router_content_tools` (L168)
  - Delete `register_router_content_tools(registry)` call (L170)
- [ ] **Remove from `__all__`** exports if present.

### Phase 4: Verification
- [ ] Run `uv run ruff check` across `services/router/` — no import errors.
- [ ] Run `uv run pytest tests/unit/cortex/` — no regressions.
- [ ] Run commerce graph tests (if any) — enricher, gardener, news_pipeline execute correctly.
- [ ] Verify Langfuse traces: LLM calls from migrated nodes now appear as proper trace spans with token usage.

### Phase 5: Documentation
- [ ] Update `AGENTS.md` if content tools are referenced.
- [ ] Add note to `.agents/lessons.md`: "Content tools migrated to LLM nodes — platform tools must never embed LLM calls."

## 4. Function-Level Refactoring Map

| Function / Class | File | Action | Reason |
|---|---|---|---|
| `require_model_key()` | `helpers/content.py:14` | **DELETE** | Model resolution handled by `make_llm_node` via manifest `model` field |
| `run_text_generation()` | `helpers/content.py:25` | **DELETE** | LLM invocation handled by `make_llm_node` |
| `ClassifyConfig` | `content.py:46` | **DELETE** | Replaced by `make_llm_node` config: `state_input_key`, `temperature`, etc. |
| `GenerateContentConfig` | `content.py:60` | **DELETE** | Same — standard LLM node config |
| `ReviewContentConfig` | `content.py:76` | **DELETE** | Same |
| `FilterContentConfig` | `content.py:89` | **DELETE** | Same |
| `PlanContentConfig` | `content.py:105` | **DELETE** | Same |
| `MatchSemanticConfig` | `content.py:118` | **DELETE** | Same |
| `_router_classify_executor()` | `content.py:134` | **DELETE** | Prompt composition moves to prompt module |
| `_router_generate_content_executor()` | `content.py:163` | **DELETE** | Same |
| `_router_review_content_executor()` | `content.py:195` | **DELETE** | Same |
| `_router_filter_content_executor()` | `content.py:231` | **DELETE** | Same |
| `_router_plan_content_executor()` | `content.py:265` | **DELETE** | Same |
| `_router_match_semantic_executor()` | `content.py:301` | **DELETE** | Same |
| `register_router_content_tools()` | `content.py:342` | **DELETE** | No tools to register |
| `register_router_content_tools` import | `__init__.py:168-170` | **DELETE** | Remove import + call |

## 5. User Review Required

> [!IMPORTANT]
> This migration:
> 1. **Deletes 2 files entirely** — `content.py` and `helpers/content.py` (450+ lines).
> 2. **Changes 3 manifest templates** — enricher, gardener, news_pipeline.
> 3. **Requires prompt extraction** — `system_prompt` currently comes from runtime state. Need to decide: inline in manifest config, or create prompt modules per commerce graph?
> 4. `router_match_semantic` is registered but has **no manifest user** — safe to delete without migration.
>
> **Requires explicit approval before execution.**


# ==========================================================================
# FILE: docs/plans/core/high_cli_local_autoreload.md
# ==========================================================================

# CLI Local AutoReload
**Initiative**: packages/cli
**Priority**: High
**Status**: ✅ Completed

## 1. Context & Goal
Додати режим `--reload` до `contextunity up`, який автоматично перезапускає gRPC сервіси при зміні Python файлів у вихідному коді. Це пришвидшить розробку: замість ручного рестарту після кожної зміни — сервіс сам підхоплює зміни.

**Rationale & Impact**:
- Dev experience: зміни в `router/brain` підхоплюються автоматично
- Коли змінюється `packages/core` — перезапускаються **всі** сервіси (бо вони залежать від core)
- shield, zero, spatial, workshop — не входять в local supervisor, не моніторимо
- CLI називається `contextunity` (не `cu`)

## 2. Boundaries & Invariants
- **CLI package only**: зміни тільки в `packages/cli/`
- **Backward compatible**: `contextunity up` без `--reload` працює як раніше
- **Service modules watched**:
  - `services/brain/src/`
  - `services/router/src/`
  - `services/view/src/` (Django)
  - `services/worker/src/`
- **Core package triggers full restart**: `packages/core/src/` → restart all
- **Excluded**: shield, zero, spatial, workshop, commerce, rag

## 3. Execution Steps

### Phase 1: File Watcher Utility ✅
- [x] Створити `packages/cli/src/contextunity/cli/_watcher.py`
- [x] Використати `watchfiles` бібліотеку
- [x] Експортувати простий `watch(paths, callback)` API
- [x] Додати debounce (500ms) для запобігання multiple restarts при batch saves

### Phase 2: Modify LocalSupervisor ✅
- [x] Додати параметр `reload: bool = False` до `LocalSupervisor.__init__()`
- [x] Додати метод `_run_with_reload()`:
  - Запустити gRPC сервіси як **subprocess** (не в тому ж процесі)
  - Запустити file watcher
  - При зміні → kill subprocess → restart
- [x] Розрізняти зміни:
  - `packages/core/` → restart all (router, brain, view, worker)
  - `services/brain/` → restart brain only
  - `services/router/` → restart router only
  - `services/view/` → restart view only
  - `services/worker/` → restart worker only

### Phase 3: CLI Integration ✅
- [x] Додати `--reload` прапорець до `up()` команди в `main.py`
- [x] Передати `reload=True` до `LocalSupervisor`
- [x] Оновити help text: "Auto-reload on code changes (dev mode)"
- [x] Додати `-h` аліас для `--help` в Typer (вже є за замовчуванням)

### Phase 4: Testing
- [x] Перевірити `contextunity up --reload` запускає всі сервіси
- [x] Змінити файл у `services/router/` — переконатись що router рестартує
- [x] Змінити файл у `packages/core/` — переконатись що всі рестартують
- [x] Змінити файл у `services/shield/` — переконатись що нічого не рестартує

### Phase 5: Documentation
- [x] Оновити `packages/cli/README.md` з новою опцією
- [x] Додати секцію до `AGENTS.md` про dev workflow

### Phase 6: Config UX + External Services Hardening ✅
- [x] `config init` prompts for overwrite (`Y/n`) per file + `--yes` non-interactive mode
- [x] Added external `shield`/`zero` config sections (`enabled` + `url`) for local runtime injection
- [x] Startup/status now print external service reachability probes
- [x] Crash diagnostics show reason hints (port in use / last log line) in TUI
- [x] Secret-safe CLI/TUI output: endpoint credential redaction + masked security values by default

## 4. Files Changed

### Created
- `packages/cli/src/contextunity/cli/_watcher.py` — File watcher utility

### Modified
- `packages/cli/src/contextunity/cli/local_supervisor.py` — Added reload mode
- `packages/cli/src/contextunity/cli/main.py` — Added `--reload` flag
- `packages/cli/pyproject.toml` — Added `watchfiles` dependency

## 5. Usage

```bash
# Standard mode (no reload)
contextunity up

# Dev mode with auto-reload
contextunity up --reload
contextunity up -r  # short form

# Help
contextunity up --help
contextunity up -h  # alias
```

## 6. Notes

- gRPC сервіси запускаються як subprocess в reload mode
- Django View завжди запускається як subprocess
- При зміні `packages/core/` — всі сервіси рестартують
- При зміні конкретного сервісу — рестартує тільки він

# ==========================================================================
# FILE: docs/plans/_extensions/commerce/high_manifest_integration.md
# ==========================================================================

# Commerce Manifest Integration — Declarative Graph Migration

**Initiative**: extensions/commerce → manifest-driven integration
**Priority**: High
**Status**: 🟢 Phases 1–3 Complete (Phase 4 Worker deferred)

**Master Plan:** [Unified Graph Architecture](../../router/high_unified_graph_architecture.md) — Coordination roadmap

(See [Graph Compiler](../../router/done/high_graph_compiler.md) §2.2 for the Worker↔Router callback architecture.)

**Related Plans:**
- [Router: Unified Graph Compiler](../../router/done/high_graph_compiler.md) — Unified manifest-driven graph compiler with `router_*` platform tools (✅ all phases complete)
- [News Engine: Manifest Integration](../news/done/high_manifest_integration.md) — Analogous migration for news_engine (✅ Option B — extension removed)
- [Unified Project Manifest](../../_platform/done/unified_project_manifest.md) — Canonical project connection contract
- [Manifest-Driven Federated Execution](../../_platform/done/high_manifest_federated_execution.md) — BiDi execution model

## 1. Context & Goal

Commerce extension currently contains `router_graph/` — imperative LangGraph Python code (gardener, enricher, writer, matcher) with **40+ direct imports from `contextunity.router.*`**. This makes `contextunity-ext-commerce` dependent on the full Router service package (~40MB with LangGraph/LangChain).

**Goal**: Migrate commerce to manifest-driven integration with Router via `contextunity.project.yaml`. Commerce must have zero dependency on `contextunity-router` as a pip package.

**Rationale**:
- Consumer projects install `contextunity-ext-commerce` — they only need Django PIM, not the entire Router
- Router already has `compiler/builder.py` (manifest graph compiler) that compiles graphs from YAML nodes/edges/config
- Manifest `contextunity.project.yaml` is the canonical project connection contract (per `unified_project_manifest` plan)
- BiDi federated execution is already implemented (tools execute on the project side via gRPC stream)

**End state**: Commerce is a Django package with zero Router dependencies. It integrates into the ecosystem through the manifest.

## 2. Boundaries & Invariants

### Files affected
- `extensions/commerce/pyproject.toml` — remove `contextunity-router`, `langgraph`, `langchain`
- `extensions/commerce/src/contextunity/commerce/router_graph/` — refactor or remove
- Consumer project `contextunity.project.yaml` — switch to `template: custom`
- `services/router/src/contextunity/router/cortex/graphs/compiler/builder.py` — production-ready enhancements (see [Router: Unified Graph Compiler](../../router/high_graph_compiler.md))

### Must NOT break
- `compiler/builder.py` — changes are additive only
- BiDi tool execution — already works, preserve the contract
- Django PIM — admin, harvester, MCP tools remain unchanged
- Router core — zero domain-specific imports

### Key invariant
Commerce `router_graph/` currently contains 3 types of code:
1. **Domain logic** (normalizer, deterministic pass, prompt preparation) — STAYS in commerce as federated tool handlers
2. **Router internals** (model_registry, config_resolution, stream_executors) — MOVES to manifest + Router generic nodes
3. **BiDi clients** (GardenerBiDi, EnricherBiDi) — already abstracted, but import `stream_executors` directly. Will transition to SDK-based execution.

## 3. Current Graph Analysis

### Gardener (`fetch_and_prepare → normalize → write_results`)
| Node | What it does | Router imports | Manifest equivalent |
|:-----|:------------|:--------------|:-------------------|
| `fetch_and_prepare` | BiDi: export taxonomy + products | `stream_executors` | `type: federated`, `tool_binding: export_products` |
| `normalize` | Deterministic pass + LLM call | `model_registry`, `config_resolution`, `OpenAIBatchClient` | `type: platform`, `tool_binding: router_classify_product` (LLM) + `type: federated`, `tool_binding: run_deterministic_pass` (domain logic) |
| `write_results` | BiDi: update_normalized_products | `stream_executors` | `type: federated`, `tool_binding: update_normalized` |

**Challenge**: The `normalize` node is complex. It contains:
- Deterministic pass (color/size resolution) — domain logic → federated tool
- LLM pass (classification) — Router capability → `router_classify_product` platform tool
- Batch API flow (submit/status/import) — see §6 (Worker)

### Enricher (`prepare → enrich → review`)
| Node | Router imports | Manifest mapping |
|:-----|:--------------|:----------------|
| prepare | `stream_executors` | `type: federated` |
| enrich | `model_registry`, `config_resolution`, `language_tool` | `type: platform`, `tool_binding: router_enrich_product` |
| review | `model_registry` | `type: platform`, `tool_binding: router_enrich_product` (review pass) |

### Writer (`generate_uk → generate_en → postprocess`)
| Node | Router imports | Manifest mapping |
|:-----|:--------------|:----------------|
| generate | `model_registry`, `config_resolution` | `type: platform`, `tool_binding: router_generate_description` |
| postprocess | `language_tool` | `type: platform`, `tool_binding: language_tool` (already registered) |

### Matcher (`fetch_brands → iterate_brands → aggregate_results`)

The matcher is the most complex graph — it uses **RLM** (Recursive Language Models) for deep product matching against 50k+ item catalogues. RLM wraps a base LLM with a Python REPL, storing products as variables instead of prompt text.

| Node | What it does | Router imports | Manifest equivalent |
|:-----|:------------|:--------------|:-------------------|
| fetch_brands | BiDi: export matchable brands | `stream_executors` | `type: federated`, `tool_binding: export_matcher_brands` |
| iterate_brands | Per-brand: fetch products + exact/normalized stages + RLM | `model_registry`, `stream_executors`, `RLMBulkMatcher` | `type: federated`, `tool_binding: run_brand_matching_loop` (orchestrator) |
| aggregate_results | BiDi: report stats | `stream_executors` | `type: federated`, `tool_binding: report_final_stats` |

**RLM Migration (Phase 5d):**
- `router_rlm_process` platform tool (Router-side) wraps `model_registry.create_llm("rlm/...")` — task-agnostic, zero commerce imports
- `rlm_bulk_matcher.yaml` template (Router-side) orchestrates the federated + platform node flow
- Commerce keeps domain logic: BiDi client, deterministic stages (EAN/SKU/Gardener matching), matching prompts, response parsing
- The brand-by-brand loop becomes a federated tool handler (`run_brand_matching_loop`)
- See [Graph Compiler Phase 5d](../../router/done/high_graph_compiler.md) for the detailed 3-stage migration plan

## 4. Dependency: Router Platform Tools (Phase 5) + Multi-Graph (Phase 8)

All Router-side dependencies are complete:
1. [Router: Unified Graph Compiler Phase 5b](../../router/done/high_graph_compiler.md) — `router_*` platform tools + YAML templates (gardener, enricher) ✅
2. [Router: Unified Graph Compiler Phase 5d](../../router/done/high_graph_compiler.md) — `router_rlm_process` platform tool + `rlm_bulk_matcher.yaml` template ✅
3. [Router: Unified Graph Compiler Phase 8](../../router/done/high_graph_compiler.md) — Multi-graph manifest (`router.graph` map, v1alpha6) ✅

Required Router-side capabilities — all delivered:
- Real LLM call via `model_registry.create_llm()` ✔️
- `prompt_ref` resolution ✔️
- `response_format` support (structured JSON output) ✔️
- Federated tool execution via `make_federated_node()` (BiDi stream) ✔️
- `router_*` platform tool adapter (Phase 5) ✔️
- Built-in templates: `gardener.yaml`, `enricher.yaml`, `rlm_bulk_matcher.yaml` ✔️
- Multi-graph manifest with per-graph federated tool scoping (Phase 8) ✔️

### Phase 1: Multi-Graph Manifest Migration ✅
- [x] **1.1** Update consumer project `contextunity.project.yaml` to use `router.graph` as a map of graph entries (multi-graph format).
- [x] **1.2** Gardener graph: `template: "yaml:gardener"` with overrides + scoped federated tools.
- [x] **1.3** Enricher graph: `template: "yaml:enricher"` with overrides + scoped federated tools.
- [x] **1.4** Writer graph: `template: "yaml:enricher"` with `task: description_generation` config + enricher's federated tools.
- [x] **1.5** Matcher graph: `template: "yaml:rlm_bulk_matcher"` with scoped federated tools (see Phase 5d in Graph Compiler).
- [x] **1.6** RAG chat graph: `template: "yaml:retrieval_augmented"` with catalog search federated tool.
- [x] **1.7** Validation: all 5 graphs compile — `test_manifest_all_graphs_resolve_to_templates()` confirms each template resolves via `load_template()`.

### Phase 2: Commerce Federated Tool Handlers
- [x] **2.1** Extract BiDi clients into federated tool handler functions (`run_deterministic_pass`, `export_product_for_enrichment`, `update_enriched_product`, `export_products_for_normalization`, `update_normalized_products`).
- [x] **2.2** Register handlers via `@federated_tool` decorator in `mcp/tools/gardener.py` + `mcp/tools/enrichment.py`.
- [x] **2.3** Deterministic pass logic (`run_deterministic_pass`) extracted as federated handler calling `pim.normalization`.
- [x] **2.4** RLM matcher: `run_brand_matching_loop` handler registered, calls `router_rlm_process` for LLM execution.
- [ ] **2.5** Validation for each graph: federated tools execute correctly via BiDi.

### Phase 3: Cleanup commerce package
- [x] **3.1** Remove `router_graph/` from commerce (graphs are now YAML templates in Router)
- [x] **3.2** Remove `contextunity-router`, `langgraph`, `langchain` from `pyproject.toml` dependencies
- [x] **3.3** Domain helpers (`run_deterministic_pass`) remain in `mcp/tools/gardener.py` as federated handlers.
- [x] **3.4** Validated: `contextunity-router`, `langgraph`, `langchain` absent from `pyproject.toml` dependencies.

### Phase 4: Worker integration
- [ ] **4.1** Manifest registers workflows in Worker instead of local Huey
- [ ] **4.2** Commerce Worker workflows (gardener schedule, enrichment schedule) — via manifest `worker:` section
- [ ] **4.3** Remove `contextunity-worker` from commerce hard dependencies (becomes manifest-driven).

### Phase 5: RLM bulk templates (future)
*Moved from [Graph Compiler 5d.16–5d.17](../../router/high_graph_compiler.md)*
- [ ] **5.1** Taxonomy classification template: `bulk_classifier.yaml` using `router_rlm_process` + `RLMContextHandler.prepare_taxonomy_classification_prompt()`. Bulk-classify products into taxonomy via RLM REPL session (50k+ items).
- [ ] **5.2** Entity deduplication template: `entity_dedup.yaml` using `router_rlm_process` with custom dedup prompts. Find near-duplicate brands/products/technologies across large catalogs.

## 6. Worker Integration — Durable LLM Workflows & Sandbox

Commerce uses Worker for two distinct purposes:
1. **Durable workflows** (`worker_start_workflow`) — batch normalization, scheduled enrichment. These workflows call back Router for LLM execution (see [Graph Compiler §2.2](../../router/high_graph_compiler.md)).
2. **Sandbox code execution** (`worker_execute_code`) — data transforms that need isolation.

### 6.1 Batch Normalization Flow

Batch API (OpenAI Batch) is currently inline in gardener's `normalize` node. In the manifest model, it becomes a durable Worker workflow:

```
Consumer requests: "normalize 500 products"
     │
     ▼
Router graph:
     [fetch_products: federated] → export500 products via BiDi
     │
     [batch_normalize: platform / worker_start_workflow]
     │   workflow_type: gardener_batch
     │
  ┌──┴──────────────────────────────────────────────┐
  │  Temporal Workflow: gardener_batch (Worker)       │
  │                                                   │
  │  1. submit OpenAI batch job                       │
  │     (Worker has batch API key via its own config)  │
  │  2. poll until completed (activity with retry)    │
  │  3. for each result:                              │
  │     ┌──────────────────────────────────────────┐  │
  │     │ gRPC: Router.ExecuteNode(                │  │
  │     │   type: llm,                             │  │  ← Router callback
  │     │   model: openai/gpt-5-mini,              │  │     for classification
  │     │   prompt_ref: gardener_classify,          │  │     and verification
  │     │   state: {product, batch_result}          │  │
  │     │ ) → classification                       │  │
  │     └──────────────────────────────────────────┘  │
  │     checkpoint(product.id, classification)         │
  │                                                   │
  │  return {items: [...classified products]}         │
  └──┬──────────────────────────────────────────────┘
     │
     [write_results: federated] → update via BiDi
```

### 6.2 Full Manifest Example (Multi-Graph)

```yaml
apiVersion: "contextunity/v1alpha6"
kind: "ContextUnityProject"
project:
  id: "my_commerce"
  tenant: "my_tenant"

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }
  worker: { enabled: true }

router:
  default_graph: "retrieval_augmented"

  graph:
    # ── Product Normalization ──
    gardener:
      template: "yaml:gardener"
      overrides:
        defaults:
          model: vertex/gemini-2.5-flash
      federated_tools:
        export_products_for_normalization:
          handler: "commerce.gardener.export_products"
        run_deterministic_pass:
          handler: "commerce.gardener.deterministic_normalize"
        update_normalized_products:
          handler: "commerce.gardener.update_products"

    # ── Product Enrichment ──
    enricher:
      template: "yaml:enricher"
      overrides:
        defaults:
          model: openai/gpt-4o
        nodes:
          review:
            model: anthropic/claude-sonnet-4
      federated_tools:
        export_product_for_enrichment:
          handler: "commerce.enricher.export_context"
        update_enriched_product:
          handler: "commerce.enricher.update_product"

    # ── RLM Bulk Matcher ──
    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      overrides:
        defaults:
          model: rlm/gpt-5-mini
        nodes:
          iterate_brands:
            config:
              max_timeout: 300
      federated_tools:
        export_matcher_brands:
          handler: "commerce.matcher.export_matcher_brands"
        run_brand_matching_loop:
          handler: "commerce.matcher.brand_matching_loop"
        report_final_stats:
          handler: "commerce.matcher.report_stats"

    # ── RAG Chat ──
    retrieval_augmented:
      template: "yaml:retrieval_augmented"
      federated_tools:
        search_catalog:
          handler: "commerce.search.catalog_search"

  worker:
    mode: "durable-orchestrator"
    workflows:
      - workflow_type: "gardener_batch"
        task_queue: "commerce-gardener"
        trigger: "manual"
        router_callbacks:
          - node_type: "llm"
            model: "openai/gpt-5-mini"
            model_secret_ref: "CU_ROUTER_GARDENER_KEY"
            prompt_ref: "gardener_classify"
            response_format: "json"
            max_calls: 5000
            required_scope: "router:execute_node"

    schedules:
      - id: "gardener-batch-poll"
        workflow_type: "gardener_batch_poll"
        cron: "*/15 * * * *"
        timezone: "Europe/Kyiv"

    execution_policy:
      retries: 3
      timeouts:
        run: 3600
        task: 300
```

### 6.3 Three Execution Modes for Commerce

| Mode | When | Manifest mapping | LLM calls |
|:-----|:-----|:----------------|:----------|
| **Sync graph** | ≤50 products, real-time | `type: llm` in graph nodes | Router direct |
| **Batch workflow** | >50 products, background | `worker_start_workflow` → Temporal | Worker → Router callback |
| **Code sandbox** | Custom data transforms | `worker_execute_code` | None (pure compute) |

The choice between sync and batch is made by the consumer project **before** invoking the graph. Small sets go through the sync graph directly; large sets are routed to the Worker workflow. The Router's role is identical in both cases — it provides LLM execution, whether called directly (sync) or via callback (batch).

## 7. Alignment with Canonical Contract

| Canonical concept | Implementation |
|:---|:---|
| `archetype: commerce-overlay` | ✅ Consumer project connects via manifest with commerce + router sections |
| `router.graph.mode: template` | ✅ Using `template: custom` with declarative nodes/edges |
| `router.tools[*].execution: federated` | ✅ Commerce tools (taxonomy, products) execute via BiDi |
| `worker.mode: durable-orchestrator` | ✅ Batch API becomes Worker workflow |
| `commerce.overlay_mode` | ✅ Commerce describes overlays, not Python imports |
| SDK `register_and_start()` + `tool_handler` | ✅ Consumer project registers and provides tool_handler callback |
| Zero-Knowledge Execution | ✅ Router never holds consumer DSN/secrets |

## 8. User Review Required

> [!NOTE]
> **All Router dependencies resolved.** Graph Compiler Phases 5b, 5d, and 8 are complete. All templates (`gardener.yaml`, `enricher.yaml`, `rlm_bulk_matcher.yaml`) and multi-graph manifest (v1alpha6) are production-ready. See [Graph Compiler](../../router/done/high_graph_compiler.md).

> [!IMPORTANT]
> **Multi-Graph Manifest**: Commerce uses `router.graph` (map) instead of the old singular `router.graph`. Each graph (gardener, enricher, matcher, chat) has its own template, model overrides, and scoped federated tools.

> [!IMPORTANT]
> **RLM Matcher**: The matcher uses `router_rlm_process` platform tool via `rlm_bulk_matcher.yaml` template. Commerce keeps all domain logic (BiDi, staging, prompts, parsing). Only the LLM execution moves to the platform layer.

> [!IMPORTANT]
> **Batch API → Worker**. Instead of inline batch mode in graph nodes, batch operations become Worker workflows per the `durable-orchestrator` pattern.

> [!WARNING]
> **Gardener deterministic pass**. Currently `run_deterministic_pass()` executes as part of a graph node. In the manifest model, this becomes a federated tool — Commerce executes deterministic pass locally, returns results via BiDi, Router then supplements with LLM.


# ==========================================================================
# FILE: docs/plans/_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md
# ==========================================================================

# Wiki taxonomy + PIM cross-links (drop Wagtail CMS; Lexical editor; optional wagtailimages + S3)

**Initiative:** ContextCommerce — `extensions/commerce/` (`wiki`, `pim`, `catalogue`)

**Priority:** High

**Status:** Planning

## 1. Context & Goal

- **What:** Keep **Brand**, **TechnologyType**, and **Technology** as canonical Django models in **`contextunity.commerce.wiki`**. **Cross-connect** with **`contextunity.commerce.pim`** where operational workflows need links; **wiki keeps its own pages** via plain Django views/templates (or API) — **not** Wagtail `Page` or snippets. **Remove Wagtail as the CMS** (no page tree, no snippet registry for taxonomy). For **images**, optionally **reuse `wagtailimages.Image`** as the **shared blob store** for both **PIM product imagery** and **wiki surfaces** (logos, inline images), with files **offloaded to S3** via Django storage.

- **Rich text & “nice UI” (chosen stack):** Use **[Lexical](https://lexical.dev/)** as the **editor framework** only (UI: blocks, toolbar, plugins, serialization). The **Lexical** marketing site includes playground demos (e.g. “AI agent editor”) that use **their own** sample stack — **we do not adopt that**. **All** generative/edit assist actions must go through **ContextUnity router tools** exposed per **project manifest** (`contextunity.project.yaml`): the same **tool contracts** the rest of the platform uses, not a separate LLM backend inside commerce or Lexical. Persist editor state as **serialized JSON** (e.g. `JSONField`); serve editing via a **small React** bundle on staff/wiki edit routes — **no** Wagtail `Page` editor or StreamField required.

- **Rationale & impact (mandatory):** Splitting **content navigation** (wiki’s own routes) from **Wagtail’s page/snippet model** avoids CMS lock-in for taxonomy. **`wagtailimages` remains attractive** because it gives a **single `Image` model**, admin pickers, focal points, and **rendition generation** — if product and wiki both `ForeignKey` to `wagtailimages.Image`, you avoid inventing two asset pipelines. Pointing storage at **S3** (via `django-storages` and Django **`STORAGES`**) matches production hosting and large catalogs. **Lexical** is UI-only for rich text; **AI-assisted** actions are **optional product features** implemented as **Lexical commands/plugins** that call **router** endpoints wrapping **manifest-declared tools** (same governance and discoverability as the rest of ContextUnity), **not** Lexical’s demo backends or ad hoc models in commerce. Tradeoff on media: minimal Wagtail (`wagtailcore` + `wagtailimages`; often `wagtailadmin` for the image library) only if that strategy wins; **editor** concerns stay in **Lexical + Django**; **tooling** stays **router + manifest**.

- **Non-goals:** Dropping Oscar; full shopfront redesign; replacing PIM’s role — only clarify boundaries, links, media strategy, and editor stack.

## 2. Boundaries & Invariants

- **Canonical taxonomy location:** **`wiki`** models remain the source of truth for Brand / TechnologyType / Technology bound to the catalogue (avoid duplicating rows).

- **PIM ↔ wiki:** Explicit **cross-links** (FK direction documented in AGENTS.md).

- **Wagtail CMS removal:** No **Wagtail `Page` subclasses** for wiki “sites,” no **`register_snippet`** for brand/tech — those become plain Django.

- **Lexical (editor):**
  - **Persistence:** Store **Lexical editor state** (JSON) in the model — typically **`JSONField`** on wiki article / tech description / PIM long-text entities; version/migrate format explicitly when Lexical schema nodes change.
  - **Rendering:** Read path resolves JSON → HTML (or blocks) for public templates via a **defined serializer** (same stack as edit, or server-side pass where needed).
  - **AI affordances:** Toolbar buttons / Lexical commands invoke **ContextUnity router** only — implementations call **tools registered via the project manifest** (`contextunity.project.yaml`), not built-in Lexical playground backends, not bespoke commerce LLM servers. Django may expose a **thin authenticated proxy** to the router (session, secrets) if the browser cannot call the router directly; **behavior** is still “router tool” semantics. Commerce ships **integration hooks** (how the editor triggers calls, payload shape); **which** tools exist and what they do is **manifest + router** owned.

- **Media (two acceptable patterns):**
  - **Recommended if you want renditions + one library:** Keep **`wagtailimages.Image`**; configure **`STORAGES`** (or Wagtail’s storage hooks, per Wagtail version) so **default/rendition files go to S3**. PIM product images and wiki brand logos both FK (or M2M) to **`wagtailimages.Image`** where appropriate.
  - **Alternative:** Strip Wagtail entirely — **`ImageField` + S3** (or a tiny commerce `MediaAsset` model) and handle thumbnails yourself; no `wagtailimages`.

- **Contracts:** Code that assumed **snippets/pages** changes; code that referenced **`Image`** may stay if you keep `wagtailimages`. Editor consumers use **Lexical JSON contract** for fields that adopt it.

- **Where work lives:** **`extensions/commerce/`** (Lexical UI + proxy glue). **Tool definitions and routing** live in **project manifest + router**; per-deploy projects wire **which** manifest tools the wiki editor may call.

- **Documentation:** Single master plan here until `done/`.

## 3. Execution steps (embedded ToDo)

- [ ] **Phase 1: Inventory** — Map Wagtail usage: pages, snippets, `Image` FKs, admin. Decide **media strategy** (wagtailimages+S3 vs plain `ImageField`+S3). Identify which models get **Lexical-backed** bodies vs plain `CharField`/short text. *Why:* scopes deletion vs retention and editor scope.

- [ ] **Phase 2: Plain Django models in `wiki`** — Replace snippet/Page taxonomy with **`models.Model`**; add wiki routes for listing/detail. Add **`JSONField`** (or equivalent) for Lexical payloads where long-form content applies. *Why:* wiki data model without Wagtail CMS.

- [ ] **Phase 3: Lexical editing shell** — Add a **frontend package** (e.g. Vite/webpack) bundling **Lexical** + required **@lexical/react** plugins: toolbar, lists/links, Notion-like blocks as needed; embed on **staff/wiki edit** routes. Implement **save/load** to and from `JSONField`. Follow [Lexical docs](https://lexical.dev/docs/intro) for editor state only — **do not** embed Lexical playground **AI** stacks (WASM/sample APIs). *Why:* replaces Wagtail editor UX without `Page` models.

- [ ] **Phase 4: Lexical → manifest router tools** — Add **custom Lexical commands** / toolbar actions whose **sole** backend path invokes **ContextUnity router** using **tools declared in `contextunity.project.yaml`** (expand, summarize, extract — whatever the project exposes). Implement **thin Django view or BFF** if the browser must not hold router credentials. **No** parallel AI service in commerce. Feature-flag per tool if needed. *Why:* one governance model — same tools as agents and MCP, not Lexical’s demo backend.

- [ ] **Phase 5: S3 + images** — Configure **django-storages** and **`STORAGES`** so uploads/renditions go to **S3**. If retaining **`wagtailimages`**, wire shared **`Image`** FKs; migrate existing binaries. Integrate **image pick** into Lexical (custom node or inline embed) or side-by-side with Wagtail chooser if slim Wagtail kept. *Why:* one media pipeline.

- [ ] **Phase 6: PIM cross-links** — Implement FKs / bridges between `pim` and `wiki`; PIM long text fields use **Lexical** where Phase 1 scoped them. *Why:* aligned surfaces.

- [ ] **Phase 7: Strip Wagtail CMS** — Remove page/snippet CMS surfaces; keep only **minimal Wagtail** required for **wagtailimages** if strategy A. *Why:* no CMS tree.

- [ ] **Phase 8: Dependents & tests** — Harvester, search, MCP, tasks, pytest; snapshot tests for **Lexical JSON → render** where critical. *Why:* same release train.

- [ ] **Phase 9: Verification & closeout** — Staging: S3 uploads, Lexical save round-trip, AGENTS.md (wiki + Lexical + optional wagtailimages). Move plan to `done/` when merged.

## 4. User review required

> [!IMPORTANT]
> Confirm: (1) **PIM ↔ wiki link shape**, (2) **media strategy** — **A** `wagtailimages` + S3 vs **B** plain files + S3 — and **S3 layout**, (3) **which screens** get Lexical first (wiki-only vs wiki + PIM), and (4) **which manifest router tools** the wiki/PIM editor may call (names/payloads), and whether a **Django→router proxy** is required for auth. AI **must not** rely on Lexical’s playground backends. Adjust before implementation.


# ==========================================================================
# FILE: docs/plans/_extensions/commerce/lexicon-content-generation.md
# ==========================================================================

# Lexicon: AI Content Generation for Products

**Status:** Implemented (Phase 1)
**Service:** ContextRouter (Commerce subgraph)
**Priority:** Medium

## What

Lexicon is a LangGraph subgraph within the Commerce graph family that generates AI-powered content for products:
- SEO-optimized titles
- Marketing descriptions (150-300 words)
- Key feature lists
- SEO keywords
- Quality validation gates

## Architecture

```
cu/router/cortex/graphs/commerce/lexicon/
├── __init__.py       # Exports: create_lexicon_subgraph, compile_lexicon_graph
├── graph.py          # LangGraph subgraph: analyze → generate → validate → write_results
├── state.py          # LexiconState (TypedDict), ContentRequest, GeneratedContent, ValidationResult
└── nodes.py          # Node implementations with contextcore.exceptions
```

### Flow
```
analyze_products → generate_content → validate_content → write_results → END
```

1. **analyze** — Fetches products from Commerce Django ORM (Oscar catalogue), builds `ContentRequest` objects
2. **generate** — Calls LLM with product data, parses structured JSON response into `GeneratedContent`
3. **validate** — Quality gates: title ≤ 80 chars, description ≥ 100 chars, features ≥ 2
4. **write_results** — Writes validated content back to Commerce PIM via `enrich` API endpoint

### Integration Points

**Commerce graph** (`commerce/graph.py`):
```python
workflow.add_node("lexicon", create_lexicon_subgraph())
# Triggered when intent="generate_content"
```

**PIM Chat** (`commerce/chat/nodes.py`):
```python
async def invoke_lexicon_node(state):
    graph = build_commerce_graph()
    result = await graph.ainvoke({"intent": "generate_content"})
```

**Runner** (`runners/commerce.py`):
```python
async def run_lexicon_extraction(tenant_id, text, domain):
    graph = compile_lexicon_graph()
    result = await graph.ainvoke(input_state)
```

### Exception Handling
- `ProviderError` (contextcore) — Brain connection/fetch failures
- `ModelError` (contextcore) — LLM generation failures (all products failed)
- Standard `except Exception` with error accumulation for partial failures

### State
```python
class LexiconState(TypedDict):
    tenant_id: str
    brain_url: str
    language: str             # uk, en, ru
    product_ids: List[int]
    requests: List[ContentRequest]
    generated: List[GeneratedContent]
    validation: List[ValidationResult]
    products_updated: int
    errors: List[str]
```

## Future Phases

- **Phase 2:** Multi-language support + translation node (uk → en, ru)
- **Phase 3:** Batch processing via Temporal workflow (`GenerateProductContentWorkflow`)
- **Phase 4:** A/B testing for prompt variants
- **Phase 5:** Image-aware descriptions (product photos as context)

## Out of Scope
- Image generation (separate feature)
- Price optimization (Commerce domain)
- Human review UI (ContextView / Gardener territory)


# ==========================================================================
# FILE: docs/plans/_extensions/commerce/price_list_manager.md
# ==========================================================================

# Price List Manager (contextunity.commerce PIM)

## 1. Description & Goal
A functional module within contextunity.commerce to manage raw price lists received from suppliers via email (IMAP) or manual upload. It stores the raw file, identifies its type (Preorder, Sale, Restock), and ties it to the Supplier.

### Model `Supplier`
The core (parent) entity for all price lists. This is the source from which we obtain information.
- `name` (CharField): Name of the supplier.
- `code` (SlugField): Readable identifier of the supplier.
- `contact_email` (EmailField): Contact email of the supplier (optional).
- `is_active` (BooleanField): Whether this supplier is currently active.

### Model `PriceListType`
Directory of price list types. This allows flexible expansion of types (e.g., adding new ones via admin).
- `name` (CharField): Name of the type ("Preorder", "Price", "Sale", "Stock", etc.)
- `code` (SlugField): Unique code for system use (e.g., `preorder`, `sale`)
- `is_active` (BooleanField): Whether the type is currently active.

### Model `PriceList`
The main entity to store information about the uploaded price list:
- `title` (CharField): Title of the price list
- `supplier` (ForeignKey to `Supplier` model): Link to the parent supplier (who this price list is from)
- `type` (ForeignKey `PriceListType`): Type of the price list (from the directory above)
- `season_year` (CharField): Season and year (e.g., "SS2026", "Autumn-Winter 2026", or split into 2 fields `season` and `year`)
- `file` (FileField): Uploaded file (supports `.csv`, `.xls`, `.xlsx`, `.xml`)
- `source` (CharField, choices): Upload source (`MANUAL`, `IMAP`)
- `status` (CharField, choices): Current processing status (`NEW`, `PROCESSING`, `COMPLETED`, `FAILED`)
- `created_at` / `updated_at` (DateTimeField): Audit

### Model `IMAPRule` (or `IMAPConfig`)
Since the email connection configuration (email, password/token, server) is set globally via environment variables (e.g., Google Workspace integration), this model will store only the *rules* for processing emails:
- `folder` (CharField): Folder to scan (default `INBOX`)
- `search_criteria` (CharField / JSONField): Rules for email search (e.g., "sender: vendor@brand.com", "subject contains: price")
- `supplier` (ForeignKey to `Supplier` model): Which supplier to link the found file to
- `default_type` (ForeignKey `PriceListType`): Which type to set for found files by default
- `is_active` (BooleanField): Enables/disables auto-sync.

---

## 2. UI / Price Upload Page

The page will be divided into a "Header" (with controls and search) and "Content" (table or grid).

### Header (Filters & Search)
- **"Supplier" Dropdown:** Select2 (or similar AJAX select) with rapid supplier selection.
- **Quick text search:** `search input` field for instant search by price list `title`.
- **Type Filter:** Dropdown list from the `PriceListType` model.
- **"Upload Price" Button:** Opens a modal window for manual upload.

### "Upload Manually" Modal or Form
- File upload field (Drag-and-Drop).
- "Price List Title" text field (can auto-generate from filename).
- "Supplier" selection (required).
- "Price List Type" selection (required).
- "Season / Year" field (required).

### Uploaded Prices Table (Data View)
Table columns:
1. **Title and File** (clickable to download the original file)
2. **Supplier**
3. **Type** and **Season/Year**
4. **Source** (Badge: Uploaded Manually or Automatically via Email)
5. **Upload Date**
6. **Actions** (Delete, Start applying price/parsing)

---

## 3. Background Processing (IMAP Auto-Download)

To automatically download prices, background tasks must be implemented (using `Huey` or `Temporal`):

1. **Periodic Task (e.g., hourly):**
   - The workflow iterates over all active `IMAPConfig`s.
   - Connects to the corresponding email via IMAP protocol.
   - Searches for **unread** emails that match `search_criteria`.
2. **Email Processing:**
   - Reads attached files in the email. If the file matches formats (`xls`, `xlsx`, `csv`), the task downloads it to a temporary directory.
3. **Creating `PriceList`:**
   - Creates a record in the `PriceList` database.
   - `source` is set to `IMAP`.
   - `title` is generated from the email subject or attached filename.
   - The file is automatically attached to the model.
4. **Completion:**
   - The email is marked as "Read" (to avoid re-downloading), or assigned a special tag.

---

## 4. Next Steps

1. **Phase 1: Model Creation.** (Adding tables to the database, creating Django admin panels for `Supplier`, `IMAPConfig`, and `PriceListType`).
2. **Phase 2: Interface (Frontend/Backend View).** (Routing, page creation, HTML templates, manual upload form, integration of Select widgets for search).
3. **Phase 3: `imaplib` Integration.** Writing a service that fetches emails and uploads them into newly created `PriceList`s. Connecting to Huey / Celery / Temporal cron schedule.
4. *(For the future) Phase 4: Universal parsers to process products by SKU from this price list.*


# ==========================================================================
# FILE: docs/plans/_extensions/commerce/product_creation_graph.md
# ==========================================================================

# Product Creation Graph & Matcher Pipeline (ContextCommerce x ContextRouter)

## 1. AI Matcher Pipeline Modifications

### 1.1 New Matching Logic
- Semantic Basis Introduced: The `product_type` field (extracted by LLM) is now compared using **trigram similarity** rather than exact matching against Oscar categories/types.
- Fields `brand` and `model` remain strictly exact string matching.
- **Normalized Columns**: Parsed data from the normalizer process are integrated as sortable columns at the end of the `Pending` and `Matched` data grids.

### 1.2 Required Normalization & Contextual Normalizer Behavior
- **During Matching ("Match Products" button)**: The normalizer works as it currently does—breaking the string into structured parts and relying on semantic search (which should have already located the item).
- **In `Pending` and `Matched` Tabs (Dual-Input Normalization)**: When the normalizer is triggered here, it simultaneously passes BOTH product versions (the Oscar canonical product and the Supplier's raw product) to the LLM in a single request. The LLM is instructed to evaluate and select the "best" reference version (title/description). This eliminates the need to normalize both separately and do manual comparisons. 
  - *Goal*: Simply fill the normalized columns with a "golden/reference" title. 
  - *Note*: This auto-run should already be hooked up at the tail end of the Horoshop import process.
- For all *new* products entering the Oscar catalog during matching, running the normalization process is a strict system requirement, ensuring complete canonical data before linking is attempted.

### 1.3 Unmatched Tab Updates
- Normalization (by brand) is explicitly executed as the very first step of the pipeline when working via the Unmatched tab.
- Added a UI help element: A **question mark `[?]` icon** in the header displaying a modal popup that explains the pipeline stages: Normalization ➡️ Trigram Matching ➡️ Exact Match ➡️ LLM Inference.
- Manual normalization triggering buttons are moved to the end of the interface rows.

### 1.4 Gardener Prompt Update (The "Extra" Field)
The `Normalizer` prompt is updated to include an `"extra"` field. LLMs are strictly instructed that any descriptive words, specifications, or characteristics found in the supplier's product title that cannot be definitively classified into the specific target schema (e.g. unknown size standards, random numbers, special edition labels) MUST be dumped into this `"extra"` field. This prevents any data loss from the original title.

---

## 2. Product Creation Modal UI (The Enricher)

Within the `Unmatched` tab, operators can select multiple unlinked items and trigger the **Product Creation Modal**, initiating the mass-creation of canonical catalog items (Oscar products).

**Important Expansion:** This exact same 3-column AI Enricher modal MUST replace the current custom Product Creation window located at the explicit `pim/products/` page. 
- The UI MUST be identical and unified across the entire system. 
- Whether creating from a raw supplier import line (`Unmatched`) or initiating from scratch via `pim/products`, the operator journey goes through this exact modal.
- Text generation by LLM (descriptions, tags, etc.) must inherently support bilingual generation (Ukrainian and English) out of the box, with a UI toggle to preview both.

### Modal Layout (90% Viewport Width)
The modal stacks multiple selected items in a local state memory, allowing the operator to navigate between products without losing data. It supports the creation of Parent/Child structures (e.g. selecting multiple sizes of the same model groups them). The UI is split into 3 vertical columns.

### 2.1 Left Column: Media & Variations
- **Google Image Search Widget**: Automatically initiates an asynchronous web search (`SerpApi` / Google Custom Search) based on the supplier's product name and brand.
- **Image Gallery Preview**: Operators can view image results directly inside the modal and select relevant photos.
- **Staging List**: Selected images drop into a staging list at the bottom of the column. This supports immediate auto-saving/uploading to S3/R2 storage, generating SEO-optimized paths automatically.
- **Naming Inputs**: Each staged image has an input field to append a specific suffix (e.g., "Top View", "Side View"), which concatenates to the final filename.
- **Variations Block**: Automatic or manual creation of `child` variations based on the uploaded images or selected sizes from the data pool.

### 2.2 Middle Column: LLM Normalizer & Perplexity Enricher
- **"Auto-Fill (LLM)" Core Button**: Located at the top right, it triggers the `Normalizer` node. The raw supplier title is parsed and distributed into a structured, editable table beneath the button.
  - *In-Place Updates*: Resolving data through the normalizer immediately updates the rows/UI without requiring a full page reload.
  - *Autocomplete Fields*: The `Type`, `Model`, and `Extra` fields feature a lightweight dropdown/autocomplete suggesting previously used/past values (to ensure consistency without heavy table lookups). 
- **Enrichment Transition**: After reviewing the parsed table, the operator initiates the **Enricher**.
- **Perplexity Description Generator**: Uses the `perplexity/sonar` model (credentials injected securely via ContextShield/BrainClient) to generate high-quality, technically accurate product descriptions in two languages (UK/EN).
- **SEO Metadata Preview**: Below the generated description, small input fields display the automatically generated SEO tags (H1, Meta Title, Meta Description, Slug) for final review.

### 2.3 Right Column: Features & NER Technologies
- **LLM Characteristics**: Generates attributes automatically mapped to existing `Oscar ProductClasses` within ContextCommerce, or offers a manual input to define new ones directly in the grid.
- **NER Technologies (ContextRouter Flow)**:
  - The text is passed to an LLM to extract patented brands or material technologies (e.g. `GORE-TEX`, `Vibram`, `YKK`, `Cordura`).
  - An RPC call via BiDi (FastMCP) checks if these technologies exist in the ContextCommerce (Wagtail) database.
  - If a technology is missing, a **Technology Creator (Sub-LLM)** is triggered: It generates a bilingual snippet/article describing the technology, searches for its logo, and automatically provisions it in the database.
- **Tech Tiles**: A visual grid/list at the bottom of the column displays icons and names of all linked technologies.

---

## 3. ContextRouter Graph: `commerce_product_enricher`

The graph follows strict ContextUnity architectural contracts: Isolated nodes using `Pydantic` states, BiDi tool invocation via FastMCP, and gRPC RPC tokenization.

### 3.1 State Definition (`state.py`)

```python
from typing import TypedDict, List, Dict, Any

class ProductEnricherState(TypedDict):
    tenant_id: str
    dealer_products: List[Dict[str, Any]]
    
    # Auth & Configs injected by Shield
    perplexity_api_key: str
    commerce_bidi_token: str
    
    # Internal Node Payloads
    normalized_data: List[Dict[str, Any]]
    google_search_urls: Dict[int, List[str]] # dealer_product_id -> URL list
    descriptions: Dict[int, Dict[str, str]] # localized UK/EN mappings
    seo_metadata: Dict[int, Dict[str, str]]
    
    # Technologies NER State
    extracted_technologies_names: List[str]
    missing_technologies: List[str]
    created_technologies_ids: List[int]
    
    # Output ready for Commerce Push
    mapped_attributes: Dict[int, List[Dict[str, Any]]]

    # Trace Metrics
    trace_id: str
    step_traces: List[Dict[str, Any]]
    total_tokens: int
    errors: List[str]
```

### 3.2 Nodes & Logic (`nodes.py` & `graph.py`)

1. **`init_credentials`**: Fetches tenant-specific credentials (Perplexity keys, Write tokens, SerpApi keys) via ContextShield to strictly isolate execution.
2. **`normalize_raw`**: Executes Gardener's Prompt logic parsing the supplier title into structured data and the mandatory `"extra"` (Extra) string. Unclassified info is safely stored.
3. **`search_images`**: Executes a Google Image Search via SerpApi/Google Custom Search to retrieve a list of potential image URLs.
4. **`generate_description`**: Triggers the Perplexity LLM. Crafts marketing texts, technical specs and localized SEO meta.
5. **`ner_technologies`**: Standard NER extraction. Identifies entities like patented systems or fabrics from the text.
6. **`verify_technologies_bidi`**: Executes Commerce BiDi tool `verify_technologies` to compare extracted entity sets against the Wagtail DB, isolating the missing ones.
7. **`create_missing_technology_articles` (Conditional Edge)**: For missing elements, runs split LLM generation (Article Generation + Icon Prompt) and immediately pushes them to the CMS via BiDi `create_wagtail_technology`.
8. **`map_attributes`**: Connects raw textual features with explicit `ProductClass` attributes in Oscar.

### 3.3 Strict Prompts / Protocols (Examples)

**`ner_technologies.txt`**
```text
Execute NER (Named Entity Recognition) extraction. Discover all patented technologies, fabric trademarks or systems mentioned in the text (e.g. "GORE-TEX", "YKK", "Vibram", "Primaloft", "Cordura").
Ignore generic terms like "nylon" or "cotton".
Return ONLY an array of strings in JSON format.
[
    "GORE-TEX",
    "Primaloft Silver"
]
```

**`technology_creator.txt`**
```text
Create a brief encyclopedic description for the technology {technology_name}.
Result must strictly match the scheme:
- title_uk, title_en
- content_uk (html paragraphs)
- content_en (html paragraphs)
- query_for_image (string keyword to search the vector/logo)
```


# ==========================================================================
# FILE: docs/plans/extensions/high_commerce_analytics_engine.md
# ==========================================================================

# Commerce Archival & Backup Infrastructure
**Initiative**: Commerce / Operations
**Priority**: High
**Status**: 🚧 In Progress

## 1. Context & Goal

Commerce PIM collects continuous stock and price changes from 15+ suppliers. History tables store **change-only deltas** (compact), but will grow indefinitely. We need:

1. **Parquet archival** — move old history to S3 (R2) as compressed Parquet, keep hot window in PostgreSQL
2. **Backup strategy** — automated `pg_dump` → S3 with retention + recovery CLI
3. **Data migration** — old `harvester_db` reference data → Traverse Django DB

**Rationale**: Operational necessity. Without archival, history tables grow unbounded. Without backups, data loss is one disk failure away.

### Current data state (verified 2026-04-25)
```
OLD DB (192.168.77.161:5432 / harvester_db) — 4 schemas, ~2.7 GB:
  harvester schema (main data):
    product:               56,055 rows (96 MB)
    dealer_stock_hist:    250,184 rows (536 MB)  ← from 2025-11-28
    dealer_stock_current:  56,002 rows (50 MB)
    product_price_hist:   470,183 rows (94 MB)   ← from 2025-11-28
    product_price_current:167,045 rows (176 MB)
    import_payload:         2,354 rows (1,465 MB) ← raw file payloads
    import_raw:               126 rows
    brand:                    855 rows
    dealer:                    15 rows
    dealer_price_column:       89 rows
    supplier_credential:        1 row

  site_traverse schema (Horoshop sync):
    product:         9,249 rows (172 MB)
    offer_raw:      18,498 rows (63 MB)

  canonical schema (KG + matching):
    canonical_item:  92,724 rows (38 MB)
    kg_node:         64,507 rows (53 MB)
    kg_edge:         57,005 rows (22 MB)
    product_mapping: 55,868 rows (32 MB)

  public schema (legacy duplicates, small)

  Date range: 2025-11-28 → 2026-04-24 (5 months)
  Existing backups: ~540 MB/day compressed (.sql.gz)

TRAVERSE DB (192.168.77.161:5432 / traverse):
  harvester_dealer_product:           46,617 rows (76 MB)
  harvester_dealer:                       15 rows
  harvester_brand:                       286 rows
  All history tables:                      0 rows ← pipeline not yet run via Django
```

**Key finding**: Both databases are on the **same server** (`192.168.77.161`). All stock/price history is in the old `harvester_db` (in the `harvester` schema, not `public`). The Django Traverse DB has products but no history data yet.

## 2. Boundaries & Invariants

### History tables = change deltas only
```python
if old_qty is None or abs(old_qty - new_qty) > 0.0001:
    changed_items.append(item)  # Only write to hist on actual change
```
Growth is proportional to actual changes, not fetch frequency.

### FX rates = per-supplier
FX rate comes from the **supplier's price list**, not a centralized source (NBU). When a transformer processes multi-currency prices, the rate is embedded in the price record's `raw_payload`:
```json
{"amount": 1500.00, "currency": "EUR", "fx_rate": 41.5, "fx_source": "supplier_pricelist"}
```
No separate `fx_rate` table needed. The old `fx_rate` table has 0 rows — unused.

### Credential storage ✅ Done
- `Dealer.credential_value` → JSONField + Fernet encryption
- Migration `0018_dealer_credential_jsonfield.py`

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Parquet Archive Infrastructure
- [ ] **1.1 Add DuckDB + PyArrow dependencies** to Traverse project (`pyproject.toml`)
- [ ] **1.2 Create `manage.py archive_history` command**
  - Export `stock_hist` / `price_hist` records older than N days to Parquet
  - Partition: `s3://traverse-archive/stock_hist/year=YYYY/month=MM/dealer=CODE.parquet`
  - Upload to S3 (R2)
  - Delete archived rows from PostgreSQL
  - Verify row counts before/after
- [ ] **1.3 Create `manage.py analytics query` command**
  - Unified query: reads from PostgreSQL (hot) + S3/Parquet (archive) transparently
  - DuckDB for Parquet reads, Django ORM for hot data
  - CLI: `manage.py analytics query --dealer shambala --metric stock --from 2025-01 --to 2025-06`
- [ ] **1.4 Configure S3 (R2) bucket** — `traverse-archive` bucket + credentials

### Phase 2: Backup Strategy
- [ ] **2.1 Create `manage.py db_backup` command**
  - `pg_dump --format=custom` → local + S3
  - Includes both `traverse` and `harvester_db` databases
  - Timestamped: `traverse_2026-04-25_0300.dump`
- [ ] **2.2 Create `manage.py db_restore` command**
  - Restore from local path or S3 URL
  - Selective table support (`--tables harvester_dealer_product`)
  - Pre-restore verification (confirm target DB, show row counts)
- [ ] **2.3 Retention policy**
  - Local: 7 daily
  - S3: 30 daily + 12 monthly
  - Auto-cleanup via management command or cron
- [ ] **2.4 Post-backup verification**
  - Row count sanity check after backup completes
  - Optional: checksum comparison
  - Log results + optional notification

### Phase 3: Old DB Reference Data Migration
- [ ] **3.1 Migrate `price_type` (10 rows)** → `harvester_price_type`
- [ ] **3.2 Migrate `dealer` references** — verify 15 dealers match between old and new
- [ ] **3.3 Migrate `import_raw` (7 rows) + `import_payload` (2 rows)** → archive to Parquet (too few to matter, but preserve for completeness)
- [ ] **3.4 Verify old `harvester_db` can be decommissioned** — ensure all useful data is in Traverse Django DB

## 4. User Review Required

> [!IMPORTANT]
> **S3 bucket**: Do you already have an R2/S3 bucket for Traverse archives? If not, what naming convention and region?

> [!IMPORTANT]
> **Retention policy**: 7 daily local + 30 daily S3 + 12 monthly S3 — does this match your expectations?

> [!IMPORTANT]
> **Archive window**: How many days of hot data to keep in PostgreSQL? Proposed: 90 days. After that → Parquet on S3.


# ==========================================================================
# FILE: docs/plans/extensions/high_harvester_connector_architecture.md
# ==========================================================================

# Harvester & Connector Architectural Separation
**Initiative**: Extensions / Commerce / Core
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

The Traverse refactoring exposed a fundamental architectural confusion: **who owns what** between the platform (Commerce) and projects (Traverse).

### Current State (The Mess)
```
extensions/commerce/harvester/
├── fetchers/         # 6 fetcher types (HTTP, IMAP, BasicAuth, etc.) — PROJECT-AGNOSTIC
├── transformers/     # Generic format-based (xlsx, yml) — PROJECT-AGNOSTIC
├── base.py           # BaseFetcher, BaseTransformer ABCs
├── registry.py       # Registry (class-level, decorator-based)
├── config.py         # SupplierConfig loading from TOML
├── models/           # DealerProduct, Dealer, ImportRaw, etc. — PIM-SPECIFIC
├── normalizer.py     # Gardener/NER — PIM-SPECIFIC
├── management/       # harvest command — mixes orchestration + DB writes
└── transform_utils.py # Helpers (safe_float, parse_stock_qty) — GENERIC

cu-projects/traverse/
├── suppliers/        # 15 project-specific transformers — PROJECT-SPECIFIC
└── connectors/horoshop/  # API client + 11 sync modules — PROJECT-SPECIFIC
```

**Problems:**
1. **Fetchers are project-agnostic infrastructure** (download a file via HTTP/IMAP/auth) but live inside Commerce's `harvester/`. Other services (Router, Worker) can't reuse them without depending on Commerce.
2. **BaseConnector is too abstract** — it says `sync(operation)` but Horoshop has 8 distinct sync types (categories, brands, products, references, templates, technologies, attributes, tech-to-product links). The current ABC doesn't accommodate async operations or mixed sync/async patterns.
3. **Horoshop has its own SyncResult dataclass** that duplicates Commerce's Pydantic SyncResult, but with different semantics (errors is `list[str]` vs `int`).
4. **The harvest management command** mixes orchestration logic, legacy adapter code, and raw SQL upserts — 500 lines of mixed concerns.
5. **transform_utils** is used by both Commerce (normalizer) and project suppliers — it's correctly generic, but lives alongside PIM-specific models.

### What We Want
A clear 3-layer separation:

```
Layer 1: Data Acquisition (project-agnostic, reusable by any service)
    → BaseFetcher, HttpFetcher, ImapFetcher, BasicAuthFetcher, etc.
    → Could live in core or a thin "ingest" package

Layer 2: Commerce PIM (extension-specific)
    → BaseTransformer, Registry, DealerProduct models
    → BaseConnector, SyncResult, ConnectorRegistry
    → transform_utils, normalizer, gardener

Layer 3: Project Logic (project-specific)
    → Traverse suppliers (15 transformers)
    → Traverse Horoshop connector
```

### Rationale
- **Fetchers in Core/Router** → any graph node can "download file via basic auth" without depending on Commerce
- **Solid BaseConnector** → Horoshop (and future Shopify/WooCommerce) have a real contract to implement
- **Project suppliers** stay in Traverse → they're business logic, not platform

## 2. Boundaries & Invariants

- **No breaking changes** to existing supplier transformers — they already use `contextunity.commerce.harvester.*` imports
- **BaseConnector must accommodate async** — Horoshop uses async for categories/brands, sync for products
- **SyncResult must be unified** — one model, not two
- **Fetchers must remain zero-Django** — they don't need Django ORM, they download files
- **transform_utils stay in Commerce** — they operate on product/price domain concepts

## 3. Proposed Changes

### Phase 1: Harden BaseConnector (Commerce)

Right now `BaseConnector` has 3 abstract methods that don't match real-world usage. Horoshop has 8 sync operations, some async, some sync, with different parameters.

**Proposed BaseConnector v2:**

```python
class BaseConnector(ABC):
    connector_name: str = ""

    @abstractmethod
    def get_sync_operations(self) -> list[str]:
        """Available sync operations (e.g. ['categories', 'products'])."""

    def sync(self, operation: str, **kwargs) -> SyncResult:
        """Dispatch a sync operation by name. Default: calls sync_{operation}()."""
        method = getattr(self, f"sync_{operation}", None)
        if method is None:
            raise NotImplementedError(f"No sync_{operation}() on {self.__class__.__name__}")
        return method(**kwargs)

    def sync_all(self, operations: list[str] | None = None, **kwargs) -> dict[str, SyncResult]:
        """Run all (or specified) sync operations in order."""
        ops = operations or self.get_sync_operations()
        return {op: self.sync(op, **kwargs) for op in ops}

    async def async_sync(self, operation: str, **kwargs) -> SyncResult:
        """Async dispatch. Default: calls async_sync_{operation}() or wraps sync()."""
        method = getattr(self, f"async_sync_{operation}", None)
        if method:
            return await method(**kwargs)
        import asyncio
        return await asyncio.to_thread(self.sync, operation, **kwargs)
```

**SyncResult v2** — merge Horoshop's `errors: list[str]` with Commerce's `errors: int`:

```python
class SyncResult(BaseModel):
    entity: str
    created: int = 0
    updated: int = 0
    skipped: int = 0
    error_count: int = 0
    error_messages: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)

    @computed_field
    @property
    def success(self) -> bool:
        return self.error_count == 0
```

#### Files to modify
- [MODIFY] [base.py](file:///home/oleksii/Projects/contextunity/extensions/commerce/src/contextunity/commerce/connectors/base.py) — BaseConnector v2 + SyncResult v2
- [MODIFY] [registry.py](file:///home/oleksii/Projects/contextunity/extensions/commerce/src/contextunity/commerce/connectors/registry.py) — update docstrings

#### Traverse adapter
- [MODIFY] [connector.py](file:///home/oleksii/Projects/cu-projects/traverse/src/traverse/connectors/horoshop/connector.py) — extend BaseConnector, implement get_sync_operations(), sync_{op}() methods
- [DELETE] [utils.py](file:///home/oleksii/Projects/cu-projects/traverse/src/traverse/connectors/horoshop/utils.py) — SyncResult → use Commerce's, keep slug helpers

### Phase 2: Fetcher Extraction to Core (Deferred — Design Only)

> [!IMPORTANT]
> This phase documents the **target architecture** but doesn't execute it yet. The fetchers work fine in Commerce today. Extraction to Core/Router should happen when a second consumer (e.g., Router graph node for file ingestion) actually needs them.

**Target location**: `packages/core/src/contextunity/core/ingest/`

```
core/ingest/
├── __init__.py
├── base.py           # BaseFetcher ABC (from commerce/harvester/base.py)
├── http.py           # HttpFetcher
├── basic_auth.py     # BasicAuthFetcher
├── api_key.py        # ApiKeyFetcher
├── form_login.py     # FormLoginFetcher
├── cookie_session.py # CookieSessionFetcher
├── imap.py           # ImapFetcher
└── registry.py       # FetcherRegistry (class-level)
```

Commerce would then re-export: `from contextunity.core.ingest import BaseFetcher, HttpFetcher, ...`

**Why defer**: No second consumer yet. Moving code creates import churn without immediate value. When Router needs "download file via basic auth" for a graph tool, we execute this phase.

### Phase 3: Clean up Commerce Harvester Internals

Once Phase 1 is done and the connector boundary is solid:

- [x] **harvest management command** — logged as tech debt in `.agents/backlog.md`
- [x] **normalizer.py** — stays as-is (it's PIM-specific, talks to Gardener/NER)
- [x] **transform_utils.py** — stays as-is (generic helpers, used by both platform and project transformers)

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Harden BaseConnector & Integrate Horoshop

- [x] **1.1** Update `BaseConnector` with dispatch pattern (`sync_{operation}()`) and async support
- [x] **1.2** Update `SyncResult` to merge error semantics (`error_count` + `error_messages`) + added `SyncResultBuilder`
- [x] **1.3** Update `ConnectorRegistry` docstrings + `__init__.py` exports
- [x] **1.4** Update Commerce connector tests — 22 tests (was 13), all pass
- [x] **1.5** Make `HoroshopConnector` extend `BaseConnector`
  - Mapped 8 operations → `sync_categories`, `sync_brands`, `sync_technologies`, `sync_references`, `sync_templates`, `sync_products`, `sync_product_attributes`, `sync_product_technologies`
  - Replaced local `SyncResult` dataclass with Commerce's Pydantic model via `SyncResultBuilder`
  - Kept slug helpers in `utils.py` (removed SyncResult from it)
- [x] **1.6** TraverseConfig.ready() connector registration — works as-is, no changes needed
- [x] **1.7** Verified: `connector.sync("categories")` dispatches to `sync_categories()` correctly
- [x] **1.8** Verified: `connector.get_sync_operations()` returns all 8 operations
- [x] **1.9** Deleted old `src/connectors/` directory (full parity confirmed in `traverse/connectors/`)

### Phase 2: Document Fetcher Extraction (No Code)
- [x] **2.1** Logged as tech debt in `.agents/backlog.md` with trigger condition (when Router needs file_download tool)
- [x] **2.2** Harvest command cleanup logged as tech debt in `.agents/backlog.md`

### Phase 3: Harvest Command Cleanup (Future)
- [x] **3.1** Logged as tech debt in `.agents/backlog.md`

## 5. Resolved Questions

1. **async_sync() on BaseConnector** — kept on BaseConnector directly. Separate mixin adds complexity without benefit since the fallback (`asyncio.to_thread`) is always available.
2. **Event loop pattern** — HoroshopConnector uses `asyncio.get_event_loop().run_until_complete()` for categories/brands sync methods. Async-first pattern with thread fallback for sync callers is handled by the base class `async_sync()`.
3. **Old `src/connectors/`** — deleted. Full feature parity confirmed in `traverse/connectors/horoshop/`.

**Status**: ✅ Phase 1 Complete | Phase 2-3 deferred (backlog)


# ==========================================================================
# FILE: docs/plans/extensions/med_commerce_demand_intelligence.md
# ==========================================================================

# Commerce Demand Intelligence — AI Analytics Engine
**Initiative**: Commerce / AI
**Priority**: Medium
**Status**: 📋 Planning (Deferred)

## 1. Context & Goal

Once archival infrastructure is in place and historical data is flowing through the Commerce harvester pipeline, this plan implements AI-powered analytics:

- **Demand forecasting** — predict stock-out 2 weeks ahead for seasonal outdoor gear
- **Price trend detection** — competitor pricing intelligence across suppliers
- **Supply chain optimization** — lead time estimation from restock patterns
- **AI-powered recommendations** — which products to reorder, when, at what price

### Prerequisites
- ✅ Credential infrastructure (JSONField + Fernet)
- ⬜ Archival infrastructure (Parquet + S3) — see `high_commerce_analytics_engine.md`
- ⬜ Active harvesting via new Django pipeline (stock_hist / price_hist must have data)

**Rationale**: High-value AI integration. The data pipeline must exist first — this plan consumes the output of archival infrastructure.

## 2. Demand Intelligence Models

### 2.1 Stock Velocity
Rate of stock depletion per product/brand → reorder alerts.
- Input: `stock_hist` change events → reconstruct daily stock levels
- Output: depletion rate (units/day), estimated stock-out date
- Trigger: daily cron job

### 2.2 Price Elasticity
Correlate price changes with stock velocity → optimal pricing.
- Input: `price_hist` + `stock_hist` joined by product
- Output: price sensitivity coefficient per category/brand
- Use: inform Horoshop pricing decisions

### 2.3 Seasonal Patterns
Year-over-year demand curves → pre-season inventory planning.
- Input: 12+ months of stock velocity data
- Output: seasonal demand profile per category (e.g., sleeping bags peak in June)
- Use: pre-season ordering recommendations

### 2.4 Supplier Reliability
Restock frequency and lead time → supplier scoring.
- Input: stock_hist recovery patterns (0→N transitions)
- Output: avg lead time, reliability score per dealer

## 3. Technical Architecture

### Router Integration
```python
# LangGraph tool for demand prediction
router_commerce_forecast — queries Parquet archives + hot DB
```

### Dashboard
Commerce admin widgets:
- Stock alert panel (products approaching stock-out)
- Price trend heatmap
- Seasonal prediction charts

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Stock Velocity Calculator
- [ ] **1.1** Create `manage.py analytics velocity` command
- [ ] **1.2** Daily cron job for depletion rate computation
- [ ] **1.3** Alert threshold configuration per dealer/category

### Phase 2: Price Trend Detector
- [ ] **2.1** Price movement detection (>10% change within 7 days)
- [ ] **2.2** Cross-supplier comparison dashboard

### Phase 3: Seasonal Pattern Engine
- [ ] **3.1** Year-over-year demand curve fitting
- [ ] **3.2** Pre-season inventory recommendations

### Phase 4: Router AI Tool
- [ ] **4.1** `router_commerce_forecast` platform tool
- [ ] **4.2** Natural language query interface for demand data

### Phase 5: Commerce Admin Widgets
- [ ] **5.1** Stock alert panel
- [ ] **5.2** Price trend visualization
- [ ] **5.3** Seasonal prediction charts

## 5. Blocked Until
- Archival infrastructure plan is complete
- At least 3 months of harvesting data flowing through the new pipeline


# ==========================================================================
# FILE: docs/plans/_extensions/news/news_engine.md
# ==========================================================================

Create a packake in `_extensions/news_engine` that will provide a news engine on demand.

Core functionality:
- telegram bot integration for news publication
- easy to use API for news publication
- can be plugged into project easily
- prompts, personas and news field can be configured in project yaml


# ==========================================================================
# FILE: docs/plans/_extensions/rag/high_agnostic_upload_pipeline.md
# ==========================================================================

# RAG Agnostic Upload & Ingestion Pipeline
**Initiative**: `extensions/rag`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
- **What are we building or modifying?**: An agnostic file upload pipeline. End-users upload context (books, videos, documents) via the `extensions/rag` API, which gets parsed by `ContextRouter` and persisted to `ContextBrain`.
- **Rationale & Impact (MANDATORY)**: `ContextBrain` is pure storage. Ingestion (chunking, format detection, LLM extraction) is an orchestration task that natively belongs in `ContextRouter` as a set of platform tools (universal parser). Because `ContextUnity RAG Extension` serves strictly as the HTTP gateway, it should not be burdened with document splitting or semantic operations. This keeps boundaries clean and highly scalable.

## 2. Boundaries & Invariants
- **Agnostic RAG Gateway**: `ContextUnity RAG Extension` MUST NOT import anything from `contextunity.brain.ingestion.*`. It has zero responsibility for splitting a PDF into semantic chunks.
- **Workflow Delegate**: `ContextUnity RAG Extension` relies on `ContextWorker` (Temporal) or `ContextRouter` to asynchronously process uploaded files. It must not block the main FastAPI HTTP thread.
- **Shared Network Storage**: Uploaded files will be temporarily written to the `APP_DATA/assets/ingestion/source/<type>/` directory to match `ContextBrain`'s expected ingress layout.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: RAG Upload API** Implement `POST /api/v1/context/upload` in `contextunity.rag/api/routers/context.py`. Validate file types and schemas (e.g. enforcing that `type="video"` requires `video_id` metadata), and securely drop files into the shared asset volume.
- [ ] **Phase 2: RAG API ↔ Orchestration Integration** Use `WorkerClient` to dispatch an asynchronously executing ingestion job whenever a new batch of files is uploaded. Alternatively, trigger a `ContextRouter` graph that wraps the task.
- [ ] **Phase 3: Universal Parser in Router** Repackage the legacy `ContextBrain` ingestion plugins (splitting text, extracting taxonomies) into `contextunity.router` as `platform_tools` (universal parsers). The new pipeline is: UI uploads file > triggers Router graph > Router runs platform parsers + LLM tasks > Router executes `BrainClient.upsert()`.
- [ ] **Phase 4: Manifest Integrations** Add `worker: { enabled: true }` back to `contextunity.project.yaml` in any project utilizing the RAG Extension for file uploads, configuring the corresponding Temporal workflow bindings.

## 4. User Review Required
> [!IMPORTANT]
> This represents a final architectural shift: **Ingestion is an orchestration problem**. The parsing, semantic chunking, and LLM summary routines will be refactored out of `ContextBrain` and implemented as universal parsing `platform_tools` in `ContextRouter`. `ContextUnity RAG Extension` will solely handle the raw file upload and immediately delegate execution.


# ==========================================================================
# FILE: docs/plans/extensions/rag/high_agui_security_hardening.md
# ==========================================================================

# Implementation Plan: AG-UI Object-Level Authorization Bypass (vuln-0003)

This plan addresses `vuln-0003` (Object-Level Authorization Bypass in `/agui` Allows Cross-User Session Message Injection), ensuring that the `agui_endpoint` strictly verifies session ownership or tightly scopes auto-created sessions to the authenticated caller.

## Goal Description

ContextView extension `rag` exposes a `POST /agui` endpoint that receives an arbitrary `threadId` parameter. The endpoint trusts this identifier, maps it directly to Rome's `session_id`, and subsequently persists agent stream chunks to the database via `session_store.save_message`. 

If a user guesses an active `threadId` belonging to another user, they can inject assistant responses into the victim's session because this specific write-path doesn't perform a `verify_session_ownership()` check.

## Proposed Changes

### Components

#### [MODIFY] `extensions/rag/src/contextunity/rag/api/main.py`

- In the `agui_endpoint` handler, right after extracting the `session_id` and pulling the context (`ctx = get_app_context()`), add code to lookup the session.
- Import `verify_session_ownership` from `contextunity.rag.core.auth` if not already imported within the closure.
- If the session already exists, call `verify_session_ownership(session_id, current_user, ctx=ctx)`. This will cleanly enforce object ownership and reject the request with `PERMISSION_001` if it's a cross-session spoof.
- If the session does *not* exist and is not `"default"`, call `ctx.session_store.update_session(session_id, {"user_id": current_user.user_id, "title": "New Chat"})` *before* the streaming task emits its first result. This safely claims the session early. It prevents the implicit fallback where `session_store.save_message` randomly auto-creates an unbound (headless) session with an empty `user_id`.

#### [Optional Notes]
These changes naturally protect the SQLite, Postgres, and any future session store by fixing it at the router level, which is consistent with the other HTTP routes.

## Verification Plan
1. Local sanity check running test clients (if possible locally) logging in as two distinct users.
2. Verify one user cannot submit `threadId` matching the other's session.
3. Validate that a randomly provided `threadId` in `/agui` successfully generates a valid mapped session under the active user's `user_id`.


# ==========================================================================
# FILE: docs/plans/_extensions/rag/high_dynamic_content_types.md
# ==========================================================================

# Dynamic Content Types API & UI
**Initiative**: `extensions/rag`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
- **What are we building or modifying?**: Eliminating hardcoded knowledge domains (e.g., `video`, `book`, `web`) from the UI and API, substituting them with a dynamic `content_configs` architectural strategy.
- **Rationale & Impact (MANDATORY)**: Because ContextUnity RAG Extension is an agnostic frontend gateway, it should not dictate or know about specific ontologies. Hardcoded fields (like `max_books`) violate platform boundaries. We are building a universal configuration bridge where the UI can dynamically draw limit sliders for any `knowledge_domain` defined in the Consumer project's `contextunity.project.yaml` manifest.

## 2. Boundaries & Invariants
- **API Boundary**: The `/agui` and `/settings` endpoints must rely strictly on standard Pydantic models with `extra="forbid"`.
- **UI Boundary**: Nuxt 3 components must iterate gracefully through arrays of settings, avoiding hard failures if a new unknown telemetry type is provided by the backend.
- **Security**: Configurations must be loaded and saved under strict ContextToken identity checks.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Dynamic Backend Models (`core/models.py`)** Update incoming and outgoing request models to swap explicit keys (`max_books`) with a list-based `content_configs` Pydantic model structure (e.g. `domain: str, max_results: int`).
- [ ] **Phase 2: Settings API Restoration (`api/routers/users.py`)** Ensure `GET /settings` falls back to the `knowledge_domains` registered in the bootstrapper's active manifest if the user has no persisted JSON settings yet.
- [ ] **Phase 3: Router Streaming Payload** Update the `/agui` proxy payload logic so that any `content_configs` provided by the UI are intelligently passed downstream into the ContextRouter `stream_agent`'s config namespace.
- [ ] **Phase 4: Nuxt 3 Types Refactor (`ui/schemas/api.ts`)** Standardize Zod validation and TypeScript interfaces to strictly expect an array of dynamic configuration objects rather than sparse records.
- [ ] **Phase 5: Vue Component Rewrite (`ui/components/`)** Refactor the Settings dialog to use `v-for` directives over the `content_configs` array, dynamically rendering sliders and limit inputs.

## 4. User Review Required
> [!IMPORTANT]
> This eliminates legacy client-specific business logic entirely. By ensuring ContextUnity RAG Extension relies 100% on dynamic mapping, projects can introduce new `knowledge_domains` (like `medical_records` or `audits`) exclusively via their `contextunity.project.yaml` manifest, and the UI will automatically adapt without code changes to the Gateway.


# ==========================================================================
# FILE: docs/plans/_infra/high_garage_s3_cluster.md
# ==========================================================================

# Garage S3 Cluster — Self-Hosted Object Storage
**Initiative**: Infrastructure / `docs/plans/_infra/`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

### What
Deploy a self-hosted [Garage](https://garagehq.deuxfleurs.fr/) S3-compatible distributed object storage cluster as part of the ContextUnity infrastructure layer. Garage is a lightweight, open-source S3 implementation designed for self-hosting.

### Why
- **Data sovereignty**: All platform data stays on-premises. Critical for regulated workloads and tenant isolation.
- **Zero vendor dependency**: Eliminates reliance on external S3 providers for core infrastructure (backups, media, exports).
- **Cost**: Runs on existing infrastructure with zero per-request or egress fees.
- **Unified storage layer**: Single S3-compatible endpoint for all platform services — database backups, media assets, vector exports, knowledge snapshots, model artifacts.

### Consumers

| Service | Purpose | Est. Size |
|---------|---------|-----------|
| Brain | Knowledge graph snapshots, vector store exports | ~2-5 GB |
| Platform DB backups | Automated pg_dump with 7/4/12 retention | ~5-10 GB |
| Project media | Product images, document uploads, reports | ~5-10 GB |
| Worker | Temporal workflow artifacts, intermediate results | ~1 GB |

**Total estimated**: ~15-30 GB active, growing ~2 GB/month.

## 2. Boundaries & Invariants

- **Follows existing infra patterns**: Provisioned via Pulumi, configured via Ansible, runs natively under systemd. No Docker.
- **S3 API compatibility**: All consumers use standard `boto3` — Garage must be a drop-in replacement (change endpoint URL only).
- **Internal network only**: S3 API is exposed only on the internal network. No public endpoints.
- **Replication**: 3 nodes with `replication_factor = 3` across separate zones for data durability.

## 3. Architecture

### Cluster Topology

```
┌─────────────────────────────────────────────────┐
│  Infrastructure                                  │
│                                                  │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐│
│  │ garage-1     │ │ garage-2     │ │ garage-3     ││
│  │ zone=z1      │ │ zone=z2      │ │ zone=z3      ││
│  │              │ │              │ │              ││
│  │ :3900 S3 API │ │ :3900 S3 API │ │ :3900 S3 API ││
│  │ :3901 RPC    │ │ :3901 RPC    │ │ :3901 RPC    ││
│  │ :3903 Admin  │ │ :3903 Admin  │ │ :3903 Admin  ││
│  └─────────────┘ └─────────────┘ └─────────────┘│
│                                                  │
│  Consumers → s3.cu.local:3900 (any node / DNS RR)│
└─────────────────────────────────────────────────┘
```

### Resource Budget (per node)

| Resource | Value |
|----------|-------|
| vCPU | 1 |
| RAM | 1 GB |
| Disk | 50 GB |
| **Total (3 nodes)** | **3 vCPU, 3 GB RAM, 150 GB disk (~50 GB usable @ replication=3)** |

### Garage Configuration

```toml
# /etc/garage.toml (per node)
metadata_dir = "/var/lib/garage/meta"
data_dir = "/var/lib/garage/data"
db_engine = "lmdb"

replication_factor = 3

rpc_bind_addr = "[::]:3901"
rpc_public_addr = "<node_ip>:3901"
rpc_secret = "<shared-32-byte-hex>"

[s3_api]
s3_region = "garage"
api_bind_addr = "[::]:3900"
root_domain = ".s3.garage.cu.local"

[s3_web]
bind_addr = "[::]:3902"
root_domain = ".web.garage.cu.local"
index = "index.html"

[admin]
api_bind_addr = "[::]:3903"
admin_token = "<generated>"
metrics_token = "<generated>"
```

### Ports

| Port | Protocol | Purpose |
|------|----------|---------|
| 3900 | HTTP | S3 API (consumer-facing) |
| 3901 | TCP | Inter-node RPC (cluster mesh) |
| 3902 | HTTP | S3 web endpoint (optional) |
| 3903 | HTTP | Admin API + Prometheus metrics |

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Provision Nodes

- [ ] **Add 3 Garage nodes to Pulumi config** — 1 core, 1 GB RAM, 50 GB disk each, role `data`, service `garage`
- [ ] **Run provisioning** to create nodes
- [ ] **Verify SSH connectivity** to all 3 nodes

### Phase 2: Create Ansible Role `garage`

Location: `infrastructure/ansible/roles/garage/`

- [ ] **`tasks/main.yml`** — Core installation:
  - Download Garage binary (latest stable, amd64)
  - Create `garage` system user
  - Create directories: `/var/lib/garage/{meta,data}`
  - Deploy `garage.toml` from template
  - Deploy `garage.service` systemd unit
  - Enable and start service
- [ ] **`templates/garage.toml.j2`** — Templated config with per-node `rpc_public_addr`
- [ ] **`templates/garage.service.j2`** — systemd unit (Type=simple, User=garage)
- [ ] **`handlers/main.yml`** — restart/reload handlers
- [ ] **`defaults/main.yml`** — `garage_version`, default ports, `db_engine`

Secrets (`rpc_secret`, `admin_token`, `metrics_token`) stored in Ansible vault.

### Phase 3: Bootstrap Cluster

- [ ] **Create playbook** `playbooks/garage.yml` targeting garage hosts
- [ ] **Deploy to all 3 nodes**
- [ ] **Connect nodes** via `garage node connect` (from any node to the other two)
- [ ] **Verify cluster**: `garage status` shows all 3 nodes
- [ ] **Define layout** — assign each node to a separate zone, set capacity:
  ```bash
  garage layout assign <id> -z z1 -c 50GB -t node-1
  garage layout assign <id> -z z2 -c 50GB -t node-2
  garage layout assign <id> -z z3 -c 50GB -t node-3
  garage layout apply --version 1
  ```

### Phase 4: Create Buckets & Service Keys

- [ ] **Create service API key**: `garage key create cu-platform-svc`
- [ ] **Create initial buckets**:
  ```bash
  garage bucket create platform-backups
  garage bucket create platform-media
  garage bucket create brain-snapshots
  ```
- [ ] **Grant read/write to service key** on all buckets
- [ ] **Store key ID + secret** in Ansible vault for consumer distribution

### Phase 5: Consumer Integration

- [ ] **Define shared env variables** for all consumers:
  ```
  S3_ENDPOINT_URL=http://s3.cu.local:3900
  S3_ACCESS_KEY_ID=<garage-key-id>
  S3_SECRET_ACCESS_KEY=<garage-key-secret>
  S3_REGION=garage
  ```
- [ ] **Update platform Ansible env templates** to inject S3 credentials
- [ ] **Verify boto3 compatibility** — Garage requires path-style addressing:
  ```python
  from botocore.config import Config
  s3_config = Config(s3={"addressing_style": "path"})
  ```
- [ ] **Run end-to-end test**: upload + download + delete via boto3

### Phase 6: DNS & Monitoring

- [ ] **Configure internal DNS** — `s3.cu.local` → round-robin across all 3 node IPs (or pick a single entry node)
- [ ] **Add Prometheus scrape** — `:3903/metrics` with `metrics_token` auth
- [ ] **Verify replication** — upload file, confirm replicas via `garage stats`

### Phase 7: Documentation

- [ ] Update `infrastructure/README.md` with Garage architecture section
- [ ] Add operational runbook: node failure recovery, capacity expansion, key rotation
- [ ] Update consumer deployment docs to reference S3 env variables

## 5. User Review Required

> [!IMPORTANT]
> **Disk sizing**: 50 GB per node (150 GB raw, ~50 GB usable after 3× replication). Current estimated usage is ~30 GB. Sufficient for now with room to grow. Nodes can be resized later if needed.

> [!WARNING]
> **Single-site replication**: If all 3 nodes run on the same physical infrastructure, replication protects against node/data corruption but NOT host-level failures. For disaster recovery, consider a hybrid approach — Garage as primary, with periodic offsite sync (rclone to an external S3 provider) for critical buckets like `platform-backups`.

> [!NOTE]
> **Migration is non-disruptive**: Consumers switch by changing the S3 endpoint URL. The boto3 API contract is identical. Both external and self-hosted endpoints can run in parallel during migration.


# ==========================================================================
# FILE: docs/plans/_platform/high_gdpr_compliance_hardening.md
# ==========================================================================

# GDPR Compliance Hardening
**Initiative**: `services/zero`, `services/shield`, `packages/core`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
- **Goal**: Implement project-specific persistent encryption for PII data masking (replacing ephemeral AES-256 session keys) to ensure GDPR compliance with stable, non-ephemeral keys.
- **Rationale & Impact**: Currently, `contextunity.zero` utilizes ephemeral RAM-only AES-256 keys that rotate out, making long-term PII storage impossible. By transitioning to a non-ephemeral, project-specific key architecture:
  1. Projects can securely use `contextunity.zero` to encrypt PII when writing data to their own databases.
  2. The encrypted payload can be reliably decrypted later during read operations or LLM calls.
  3. ContextZero will seamlessly use this project key instead of an ephemeral one when communicating with LLMs on behalf of a specific project.

## 2. Boundaries & Invariants
- **Shield (Enterprise Mode)**: Shield must manage and distribute the persistent PII keys to projects at startup or via RPC.
- **Router (Open Source Mode)**: Router must store and manage the PII encryption keys identically to how it handles LLM Model Keys (e.g., Local config or Redis).
- **Core Abstraction**: The `EncryptionBackend` in Zero (`masking/encryption.py`) must be refactored to support dynamically injecting contextual project keys.
- **Zero Trust Model**: The raw keys must NEVER leak out of Zero or Shield; they remain secure enclaves.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Define Secret/Key Model**
  - Implement the loading and retrieval of the project's PII key originating either from `ContextShield` (Enterprise) or `ContextRouter` (Open source).
- [ ] **Phase 2: Refactor Zero Encryption Backends** (`services/zero/src/contextunity/zero/masking/encryption.py`)
  - Create a new `ContextualProjectKeyBackend` that implements key retrieval logic from the secure context, falling back to existing behavior when not present or in dev mode.
- [ ] **Phase 3: Refactor Zero Mapping Store** (`services/zero/src/contextunity/zero/masking/store.py`)
  - Restructure `MappingStore` to utilize the contextual project key for long-term consistency vs. the strict ephemeral `DestroySession` constraint.
- [ ] **Phase 4: Integrate LLM Call Interception** (`services/zero/src/contextunity/zero/proxy.py`)
  - Ensure the Zero service automatically utilizes the persistent project key when unmasking PII payloads returned by the LLM.
- [ ] **Phase 5: Update Tests & Documentation**
  - Add integration tests proving the capability to encrypt on day 1 and decrypt on day 2. Update `AGENTS.md` and Astro docs.
- [ ] **Phase 6: Key Rotation Strategy & Re-encryption Worker**
  - The platform will encrypt data using sub-keys generated from the main `CU_PII_ENCRYPTION_KEY`.
  - Implement a `contextunity.worker` (Huey/Temporal) triggered automatically by a **key rotation** event or a **revocation** event. The worker asynchronously re-encrypts all existing DB records using the newly generated key.

## 4. User Review Required
> [!IMPORTANT]
> **Open Questions for Architecture Approval**
> 1. **Key Rotation Strategy**: *[RESOLVED]* The platform scales encryption via generated keys based on the explicit project key. Both rotation and revoke actions will trigger the re-encryption worker.
> 2. **DB Re-encryption**: *[RESOLVED]* A background worker task (via `contextunity.worker`) will be automatically triggered immediately upon a key rotation.
> 3. **Key Identity**: *[RESOLVED]* An explicit new parameter `CU_PII_ENCRYPTION_KEY` will be used to enforce separation of concerns.
> 4. **Rotation Configuration**: *[OPEN]* Who is responsible for triggering the rotation? Will Shield Enterprise handle automated scheduling, while OpenSource lacks automated rotation?
> 5. **Key Loss & Recovery Strategy**: *[OPEN]* If the main `CU_PII_ENCRYPTION_KEY` is explicitly changed or lost, should we require an explicit recovery command (e.g., `contextshield project-rotate-pii --old-key <key>`) to execute the database re-encryption?
> 6. **KMS Integration Option**: *[OPEN]* Should we consolidate this functionality to support KMS transparently? We could use the exact same principles planned for Shield (`signing/kms.py` / Vault), linking this PII encryption requirement directly to the broader Shield Secrets/Encryption plan.


# ==========================================================================
# FILE: docs/plans/_platform/high_platform_security_and_licensing.md
# ==========================================================================

# Platform Security, Licensing & Commercial Protection

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: HIGH
> **Scope**: Cross-cutting — Shield, Core, Router, Zero, Workshop
> **Blast Radius**: High (affects all closed-source services + CI/CD)
> **Depends on**: `shield/high_secrets_vault_and_encryption.md` (Ed25519 keys), `token-enforcement-plan.md` (ContextToken)

---

## 0. Executive Summary

Three pillars of commercial protection for ContextUnity B2B licensing:

1. **AOT Compilation** — Nuitka/Cython compilation of closed-source modules (Shield, Zero, Workshop)
   into native binaries (`.so`/`.pyd`), eliminating source-code readability
2. **Ed25519 License Signing** — Cryptographic license enforcement using existing ContextCore/Shield
   Ed25519 infrastructure; license files signed with private key, verified with compiled-in public key
3. **Technical Security Audit** — Pentest & Red Team strategy for a $1,500–$3,000 AppSec engagement

---

## 1. AOT Compilation (Closed-Source Binary Protection)

### 1.1 What Gets Compiled

| Module | Reason | Open-Source? |
|--------|--------|-------------|
| **ContextShield** | Security engine, policy, token signing | ❌ Closed |
| **ContextZero** | PII masking, privacy proxy | ❌ Closed |
| **ContextWorkshop** | Pipeline compiler, MCP, DevOps | ❌ Closed |
| **ContextRouter** (cortex/) | Agent orchestration graphs | ❌ Closed |
| **ContextCore** | Types, SDK, protocols | ✅ Open (shared kernel) |
| **ContextBrain** | RAG, memory, gRPC service | ✅ Open |
| **ContextWorker** | Temporal orchestration | ✅ Open |

### 1.2 Compilation Strategy: Nuitka

**Why Nuitka over Cython:**
- Nuitka compiles entire Python packages → `.so` without manual annotation
- Cython requires `.pyx` conversion, `cdef` annotations, loses Pydantic compat
- Nuitka supports `gRPC`, `Pydantic`, `asyncio` out of the box
- Output: C-compiled shared libraries, stripping Python bytecode

```bash
# Example: compile contextshield package to binary module
python -m nuitka \
  --module src/contextshield \
  --include-package=contextshield \
  --no-pyi-file \
  --remove-output \
  --output-dir=dist/
```

**Result:** `contextshield.cpython-313-x86_64-linux-gnu.so` — drop-in replacement for the source package.

### 1.3 CI/CD Pipeline Integration

```yaml
# .github/workflows/build-binary.yml
name: Build Binary Packages

on:
  release:
    types: [published]

jobs:
  compile:
    strategy:
      matrix:
        module: [contextshield, contextzero, contextworkshop]
        os: [ubuntu-24.04]
        python: ["3.13"]

    steps:
      - uses: actions/checkout@v4

      - name: Install Nuitka
        run: pip install nuitka ordered-set

      - name: Compile ${{ matrix.module }}
        run: |
          python -m nuitka \
            --module services/${{ matrix.module }}/src/${{ matrix.module }} \
            --include-package=${{ matrix.module }} \
            --no-pyi-file \
            --output-dir=dist/${{ matrix.module }}/

      - name: Build Docker image with compiled binaries
        run: |
          docker build \
            -f infrastructure/docker/Dockerfile.${{ matrix.module }}.binary \
            -t ghcr.io/contextunity/${{ matrix.module }}:${{ github.ref_name }}-binary \
            .
```

### 1.4 Docker Image Structure (Binary Distribution)

```dockerfile
# infrastructure/docker/Dockerfile.contextshield.binary
FROM python:3.13-slim

# Install runtime dependencies only (no source)
COPY requirements.runtime.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.runtime.txt

# Copy COMPILED binary modules (not source)
COPY dist/cu/shield/*.so /opt/cu/shield/
COPY dist/cu/zero/*.so /opt/cu/zero/

# Copy open-source packages (source is fine)
COPY services/cu/core/src/contextcore /opt/cu/core/
COPY services/cu/brain/src/contextbrain /opt/cu/brain/

# License verification runs on import
ENV PYTHONPATH=/opt
ENTRYPOINT ["python", "-m", "contextshield"]
```

### 1.5 Files to Create

| File | Description |
|------|-------------|
| `infrastructure/docker/Dockerfile.contextshield.binary` | Binary Shield image |
| `infrastructure/docker/Dockerfile.contextzero.binary` | Binary Zero image |
| `infrastructure/docker/Dockerfile.contextworkshop.binary` | Binary Workshop image |
| `infrastructure/nuitka/compile.sh` | Compilation script (all modules) |
| `infrastructure/nuitka/requirements.runtime.txt` | Runtime-only deps (no dev) |
| `.github/workflows/build-binary.yml` | CI/CD for binary builds |

---

## 2. Ed25519 License Signing System

### 2.1 Architecture

```
YOU (Private Key Holder)                    CLIENT (Docker Image)
────────────────────────                    ─────────────────────
1. Generate Ed25519 keypair
   Private key → USB / KMS
   Public key  → compiled into binary

2. Sign license JSON:                       4. On service startup:
   {                                           contextshield.license.verify()
     "client": "Agency_X",                       │
     "tenant_id": "agency-x",                    ├─ Read /etc/cu/license.json
     "expires": "2026-12-31",                    ├─ Read embedded public key
     "tenant_limit": 5,                          ├─ Verify Ed25519 signature
     "services": ["router", "brain",             ├─ Check expiry date
                   "shield", "zero"],             ├─ Check tenant_limit
     "issued_at": "2026-02-18",                  ├─ Check allowed services
     "serial": "CU-2026-0001"                    │
   }                                             ├─ ✅ PASS → boot normally
                                                  └─ ❌ FAIL → exit(1)
3. Deliver:
   - Docker Compose file
   - license.json (signed)
   - license.json.sig (Ed25519 signature)
```

### 2.2 License Model

```python
# cu/shield/licensing/models.py
from pydantic import BaseModel, Field
from datetime import date

class LicensePayload(BaseModel):
    """License file schema (JSON, signed with Ed25519)."""

    client: str = Field(description="Client company name")
    tenant_id: str = Field(description="Tenant identifier in ContextUnity")
    serial: str = Field(description="License serial number (CU-YYYY-NNNN)")
    issued_at: date = Field(description="Issue date")
    expires: date = Field(description="Expiration date")
    tenant_limit: int = Field(default=1, description="Max tenants allowed")
    services: list[str] = Field(
        default_factory=lambda: ["router", "brain"],
        description="Allowed services: router, brain, shield, zero, worker, workshop",
    )
    features: dict[str, bool] = Field(
        default_factory=dict,
        description="Feature flags: pii_masking, voice_mode, analytics, etc.",
    )
```

### 2.3 License Verification (Compiled into Binary)

```python
# cu/shield/licensing/verifier.py
"""License verifier — compiled into .so via Nuitka.

The PUBLIC_KEY is hardcoded here. The private key NEVER touches this file.
After Nuitka compilation, extracting or modifying the public key
requires reverse-engineering C-compiled machine code.
"""
import sys
import json
import logging
from datetime import date
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

logger = logging.getLogger(__name__)

# Public key embedded at build time (replaced by CI/CD or build script)
_PUBLIC_KEY_PEM = b"""-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEA... (Ed25519 public key — injected during build)
-----END PUBLIC KEY-----"""

_LICENSE_DIR = Path("/etc/contextunity/")
_LICENSE_FILE = _LICENSE_DIR / "license.json"
_SIGNATURE_FILE = _LICENSE_DIR / "license.json.sig"


def verify_license() -> dict:
    """Verify license on service startup. Returns license payload or exit(1)."""

    if not _LICENSE_FILE.exists():
        logger.critical("LICENSE MISSING: %s not found. Exiting.", _LICENSE_FILE)
        sys.exit(1)

    if not _SIGNATURE_FILE.exists():
        logger.critical("SIGNATURE MISSING: %s not found. Exiting.", _SIGNATURE_FILE)
        sys.exit(1)

    # Load license data
    license_bytes = _LICENSE_FILE.read_bytes()
    signature = _SIGNATURE_FILE.read_bytes()

    # Verify Ed25519 signature
    try:
        public_key: Ed25519PublicKey = load_pem_public_key(_PUBLIC_KEY_PEM)
        public_key.verify(signature, license_bytes)
    except Exception:
        logger.critical("LICENSE INVALID: cryptographic signature verification failed. Exiting.")
        sys.exit(1)

    # Parse and validate
    license_data = json.loads(license_bytes)

    # Check expiration
    expires = date.fromisoformat(license_data["expires"])
    if date.today() > expires:
        logger.critical("LICENSE EXPIRED on %s. Contact support. Exiting.", expires)
        sys.exit(1)

    logger.info(
        "License verified: client=%s serial=%s expires=%s services=%s",
        license_data["client"],
        license_data["serial"],
        license_data["expires"],
        license_data["services"],
    )
    return license_data
```

### 2.4 License CLI Tool (Private — Your Machine Only)

```python
# scripts/license_tool.py (NEVER shipped to clients)
"""License generation tool — runs on YOUR machine only.

Usage:
    python scripts/license_tool.py generate \
        --client "Agency X" \
        --tenant-id "agency-x" \
        --expires 2026-12-31 \
        --tenant-limit 5 \
        --services router,brain,shield,zero \
        --private-key /path/to/ed25519_private.pem \
        --output ./licenses/agency-x/

    python scripts/license_tool.py verify \
        --license ./licenses/agency-x/license.json \
        --public-key ./keys/ed25519_public.pem
"""
```

### 2.5 Integration Points

```python
# In each closed-source service startup:

# cu/shield/__main__.py
from contextunity.shield.licensing.verifier import verify_license

def main():
    license_data = verify_license()  # exit(1) if invalid

    # Check this service is licensed
    if "shield" not in license_data.get("services", []):
        logger.critical("ContextShield not included in license. Exiting.")
        sys.exit(1)

    # Normal startup...
    serve()
```

### 2.6 Files to Create

| File | Location | Description |
|------|----------|-------------|
| `licensing/__init__.py` | contextshield | Exports |
| `licensing/models.py` | contextshield | LicensePayload Pydantic model |
| `licensing/verifier.py` | contextshield | License verification (compiled) |
| `licensing/constants.py` | contextshield | Feature flag constants |
| `scripts/license_tool.py` | repo root (NEVER shipped) | License generation CLI |
| `tests/test_licensing.py` | contextshield | Verification tests |

---

## 3. Technical Security Audit (Pentest Strategy)

### 3.1 Scope for AppSec Engagement ($1,500–$3,000)

**Target**: Hire a senior AppSec engineer (Python/gRPC experience) for a focused technical pentest.

### 3.2 Attack Vectors to Test

| # | Attack Vector | Target Service | ТЗ (Terms of Reference) |
|---|--------------|---------------|------------------------|
| 1 | **Prompt Injection → Code Execution** | Router → Worker | "Craft a prompt that bypasses ContextShield guard and executes arbitrary shell commands in the Worker sandbox" |
| 2 | **Memory Dump (RAM)** | Zero | "During an active `destroy_session()`, dump RAM and search for ephemeral AES-256 keys or plaintext PII" |
| 3 | **Token Forgery** | Shield | "Forge a valid ContextToken without the private key. Attempt replay attacks with expired tokens" |
| 4 | **gRPC Interception** | All services | "Intercept gRPC traffic between Router↔Brain. Attempt MITM with self-signed certs" |
| 5 | **Tenant Isolation Bypass** | Brain, Shield | "As tenant A, attempt to access tenant B's knowledge nodes, secrets, or agent traces" |
| 6 | **License Bypass** | Shield (binary) | "Given the compiled .so binary, attempt to bypass license verification or extract the public key" |
| 7 | **PII Leakage** | Zero, Router | "Send data through the PII masking pipeline and verify no PII appears in logs, traces, or error messages" |

### 3.3 Deliverables from Pentest

1. **Pentest Report** (Executive Summary) — PDF, suitable for CTO-level sharing
2. **Vulnerability List** — Severity-rated (Critical/High/Medium/Low/Info)
3. **Remediation Recommendations** — Specific code-level fixes
4. **Retest Confirmation** — After fixes, verify vulnerabilities are closed

### 3.4 Pre-Pentest Preparation

- [ ] Set up isolated test cluster (separate from production)
- [ ] Create test tenant with sample data (no real PII)
- [ ] Provide auditor with:
  - Architecture diagram (service mesh topology)
  - gRPC proto files (public interface)
  - Test credentials and access
  - Docker Compose for local environment setup
- [ ] Sign NDA with auditor

### 3.5 Post-Pentest Actions

- [ ] Fix all Critical and High vulnerabilities
- [ ] Document fixes in `docs/security/pentest-remediation.md`
- [ ] Re-run pentest on fixed issues
- [ ] Store final report in secure location (NOT in git)
- [ ] Create "Security" page for marketing (summary, not full report)

---

## 4. Implementation Roadmap

### Phase 1: License Infrastructure (3–4 days)

- [ ] 1.1 Create `LicensePayload` Pydantic model in Shield
- [ ] 1.2 Implement `verify_license()` in Shield
- [ ] 1.3 Create `scripts/license_tool.py` (generation CLI)
- [ ] 1.4 Generate Ed25519 keypair (store private on USB/KMS)
- [ ] 1.5 Wire license verification into Shield startup
- [ ] 1.6 Wire license verification into Zero startup
- [ ] 1.7 Wire license verification into Workshop startup
- [ ] 1.8 Tests: valid license, expired, forged, missing, wrong services
- Depends on: `shield/high_secrets_vault_and_encryption.md` § Ed25519

### Phase 2: AOT Compilation Pipeline (2–3 days)

- [ ] 2.1 Install Nuitka, test compilation of contextshield
- [ ] 2.2 Resolve Nuitka compatibility issues (Pydantic, gRPC, asyncio)
- [ ] 2.3 Create `infrastructure/nuitka/compile.sh`
- [ ] 2.4 Create binary Dockerfiles
- [ ] 2.5 Create GitHub Actions workflow for binary builds
- [ ] 2.6 Verify: compiled binary passes all existing tests
- [ ] 2.7 Verify: license check works in compiled binary
- Depends on: Phase 1

### Phase 3: Security Audit Preparation (1–2 days)

- [ ] 3.1 Prepare isolated test cluster
- [ ] 3.2 Write attack-vector TORs (Terms of Reference)
- [ ] 3.3 Find AppSec engineer (HackerOne, Upwork)
- [ ] 3.4 NDA + engagement
- Depends on: Phase 2, deployed cluster

### Phase 4: Pentest Execution & Remediation (1–2 weeks)

- [ ] 4.1 Pentest execution (auditor)
- [ ] 4.2 Receive report
- [ ] 4.3 Fix vulnerabilities
- [ ] 4.4 Retest
- [ ] 4.5 Archive final report
- Depends on: Phase 3

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Nuitka fails on complex Pydantic models | Medium | High | Test early; fallback to Cython for specific modules |
| gRPC stubs incompatible with Nuitka | Low | Critical | Compiled modules import protobuf stubs from non-compiled contextcore |
| License bypass via Python import hook | Low | Medium | Compiled code doesn't expose standard import paths |
| Pentest reveals critical vulnerability | High | Critical | Budget time for fixes before first B2B sale |
| Master key for license signing gets lost | Low | Critical | Backup on encrypted USB + cloud KMS escrow |

## Not in Scope

- ❌ SaaS license server (phone-home validation) — too much infra for current stage
- ❌ Hardware dongles — outdated for cloud-native deployment
- ❌ Obfuscation without compilation — easily reversed, false sense of security
- ❌ SOC2 / ISO27001 formal compliance — $30k+, paper exercise, not needed yet


# ==========================================================================
# FILE: docs/plans/_platform/high_postgres_production_hardening.md
# ==========================================================================

# PostgreSQL Production Hardening & Disaster Recovery

> **Status:** PLANNED
> **Priority:** HIGH (before production traffic)
> **Target:** `cu-data` container (8 vCPU, 8GB RAM)

## 1. Performance Tuning (8GB RAM Profile)

Optimize `postgresql.conf` for the specific workload (heavy reads, vector search, moderate writes).

### Memory Settings
- **`shared_buffers`**: `2GB` (25% of RAM). Dedicated memory for caching data blocks.
- **`effective_cache_size`**: `6GB` (75% of RAM). Hint to query planner about OS file cache availability.
- **`work_mem`**: `64MB`. Memory per operation (sort/hash). Higher prevents disk spilling for complex vector queries.
- **`maintenance_work_mem`**: `512MB`. Speeds up index creation (critical for `hnsw` build) and vacuuming.

### Checkpoint & WAL
- **`wal_level`**: `replica` (Required for PITR/Archiving).
- **`max_wal_size`**: `4GB`. Larger WAL prevents frequent checkpoints during bulk ingestion (Harvester).
- **`min_wal_size`**: `1GB`.
- **`checkpoint_timeout`**: `15min`. Reduce I/O spikes by spreading out disk writes.

### Parallel Queries
- **`max_parallel_workers_per_gather`**: `4`. Leverage 8 vCPU for faster vector scans.
- **`max_worker_processes`**: `8`.

## 2. Disaster Recovery: WAL Archiving (PITR)

Implement **Point-in-Time Recovery** to restore the database to *any second* in the past. This protects against accidental deletions (human error) or corruption.

### Tool Selection: `pgbackrest`
Industry standard. Efficient, reliable, supports S3/MinIO/Local.

### Architecture
```mermaid
graph LR
    PG[Postgres Primary] -->|Stream WAL continuously| Repo[Backup Repository]
    Repo -->|Daily Full Backup| S3[Cloud/NAS Storage]

    subgraph "Recovery"
        S3 -->|Restore Backup| NewPG[New Instance]
        Repo -->|Replay WALs| NewPG
    end
```

### Implementation Steps
1.  **Install `pgbackrest`** on `cu-data`.
2.  **Configure S3/MinIO Bucket** (e.g., Cloudflare R2 - cheaper, AWS S3 compatible).
3.  **Configure `pgbackrest.conf`**:
    ```ini
    [global]
    repo1-type=s3
    repo1-path=/pgbackrest
    repo1-s3-endpoint=...
    repo1-s3-bucket=contextunity-backups
    repo1-s3-key=...
    repo1-s3-region=auto
    repo1-retention-full=14 # Keep 2 weeks of full backups

    [contextunity_stanza]
    pg1-path=/var/lib/postgresql/16/main
    ```
4.  **Enable Archiving in Postgres**:
    ```ini
    archive_mode = on
    archive_command = 'pgbackrest --stanza=contextunity_stanza archive-push %p'
    ```
5.  **Schedule Backups (Cron)**:
    - **Full Backup:** Weekly (Sunday 03:00)
    - **Differential Backup:** Daily (03:00)
    - **Internal Backup:** Every 6 hours (?)

## 3. Logical Backups (`pg_dump`)

Defense-in-depth. WAL is binary and version-specific. Logical dumps are SQL scripts — portable across major versions and architectures.

### Strategy
1.  **Daily Cron Job:** Run `pg_dumpall --clean --if-exists | gzip > /backups/dump_$(date).sql.gz`.
2.  **Rotation:** Keep last 7 days locally.
3.  **Offsite:** Upload to a *different* S3 bucket than pgbackrest (isolate failure domains).

## 4. Monitoring & Alerting

Know before it fails.

### Metrics (via `postgres_exporter`)
- **WAL production rate:** Alert on sudden spikes (bulk delete loop?).
- **Replication Lag:** (If we add replica later).
- **Disk Usage:** Critical alert at 80%.
- **Connection Count:** Alert if approaching `max_connections`.
- **Deadlocks:** Alert on > 0 per minute.

### Health Checks
- `pg_isready` check every 10s.
- **Backup Freshness Check:** Alert if last successful `pgbackrest` backup > 25 hours ago.

## 5. Execution Plan

1.  **Phase 1 (Day 1):** Apply `postgresql.conf` tuning via Ansible.
2.  **Phase 2 (Day 2):** Set up `pg_dump` cron job + generic S3 upload script.
3.  **Phase 3 (Week 2):** Deploy `pgbackrest` and configure WAL archiving to R2. Verify RESTORE procedure (drills).


# ==========================================================================
# FILE: docs/plans/_platform/high_service_mesh_tailscale.md
# ==========================================================================

# ContextUnity Service Mesh & Discovery Architecture

> Created: 2026-02-16
> Updated: 2026-04-02
> Status: Active Architecture
> Location: `plans/_platform/`

## Problem

Initially, each ContextUnity service discovered others through **hardcoded env vars**:

```
# cu-router .env
CU_BRAIN_GRPC_URL=192.168.77.123:50051
CU_SHIELD_GRPC_HOST=192.168.77.122:50054
CU_ZERO_GRPC_HOST=192.168.77.127:50053  ← forgotten env → PII is broken
```

**Consequences of the old approach:**
- When adding a service → update env for all dependents → restart
- Forgot an env var → service silently degrades (e.g. PII masking)
- IP changed → manual edits in inventory + redeploy
- No health checks — a service can crash, and dependents won't know

## Current Topology & Resolution

ContextUnity relies on 7+ LXC containers hosting 8+ services. To solve the discovery problem without adding heavy overhead (like Consul, Linkerd, or Envoy), the platform adopted a **Hybrid Redis + Tailscale** mesh.

### 1. Tailscale & MagicDNS (Network Layer)

**Zero-config mesh VPN with auto-DNS.**

- Each LXC gets a Tailscale identity → `cu-brain.tailnet-xxxx.ts.net`
- MagicDNS provides automatic DNS for all machines in the tailnet.
- ACLs provide network-level security (e.g., `cu-router` can see `cu-brain`, but not `cu-data`).
- WireGuard encryption encrypts all cross-node gRPC traffic out of the box, fulfilling requirements without the complexity of managing an internal CA infrastructure exclusively for service-to-service links.

**Benefit**: Zero infra overhead, encryption by default, multi-site ready.

### 2. Redis-based Service Registry (Application Layer)

While Tailscale provides the network routing and DNS, Redis (already present for Temporal and task queues on `cu-infra`) serves as the active service directory.

```python
# Services announce their presence on startup:
redis.hset("cu:services:grpc", "brain", "cu-brain:50051")
redis.hset("cu:services:http", "view", "cu-view:8300")
```

The core SDK (`contextunity.core.sdk.service_locator`) dynamically queries Redis on cache misses to route RPC calls to the correct internal Tailscale hostname or fallback IP.

**Benefit**: Leverages existing infrastructure, eliminates massive config files, and works natively with the Python SDKs. 

---

## Architecture Summary

| Aspect | Solution |
|--------|----------|
| Transport Encryption | Tailscale (WireGuard) + optional gRPC TLS |
| Name Resolution | Tailscale MagicDNS (`cu-service_name`) |
| Service Catalog & Porting | Redis Hash (`cu:services:*`) |
| Access Control (Network) | Tailscale ACLs |
| Access Control (App) | ContextUnit Protocol (Tokens) & contextunity.shield |

## Deprecated Alternatives

- ❌ **Consul (HashiCorp)**: Industry standard, but "Java-like" operational complexity for a small, dense 8-service LXC cluster makes it overkill.
- ❌ **Envoy/Linkerd Sidecars**: Extreme overkill for LXC containers; designed for Kubernetes churn.
- ❌ **DNS-SD (CoreDNS)**: Good fallback, but requires manual configuration of zone files via Ansible, contrary to the dynamic nature we want.

## Next Steps

1. Completely eliminate `CU_BRAIN_GRPC_URL`, `CU_SHIELD_GRPC_HOST`, etc. from Ansible `.env.j2` templates.
2. Standardize all `contextunity.core` SDK outbound calls to resolve hosts purely via the Redis locator backed by Tailscale DNS names.


# ==========================================================================
# FILE: docs/plans/_platform/high_static_analysis_security_quality_cleanup.md
# ==========================================================================

# Static Analysis Security & Quality Cleanup

**Initiative**: Platform-wide static-analysis hardening across Commerce, Router, and RAG UI
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

A pi-lens broad code review reported several recurring issue families across the monorepo. Most raw findings are noisy because the scan includes vendor/minified/generated files, but five categories represent real platform risk or maintainability debt:

1. SQL injection warnings in Commerce harvester/matcher code.
2. Path traversal warnings in Commerce file/config/image/import paths.
3. Bare `except:` usage in Commerce.
4. Duplicate code in Router and Commerce.
5. High complexity in the RAG UI.

**Rationale & Impact:**

- SQL/path findings affect security boundaries around imported supplier data, matcher queries, image handling, and local file operations. Even when current call sites are trusted, these paths are high-risk because Commerce processes externally supplied feeds and operator-provided config.
- Bare `except:` hides operational failures and can swallow `KeyboardInterrupt`/`SystemExit`, causing unsafe background command behavior and impossible debugging.
- Router/Commerce duplication increases bug-fix drift in service execution, LLM/provider wrappers, matcher templates, and PIM JavaScript/template logic.
- RAG UI complexity increases regression risk in auth/session/chat state, makes reviews slow, and creates hidden coupling between composables, stores, and server middleware.

The goal is not to blindly fix every scanner line. The goal is to create a curated, test-driven cleanup track that separates true positives from false positives, fixes security-critical issues first, and leaves vendor/generated noise out of quality gates.

## 2. Boundaries & Invariants

### In Scope

- `extensions/commerce/src/contextunity/commerce/harvester/**`
- `extensions/commerce/src/contextunity/commerce/mcp/tools/matching/**`
- `extensions/commerce/src/contextunity/commerce/core/images.py`
- `extensions/commerce/src/contextunity/commerce/core/management/commands/**`
- `extensions/commerce/src/contextunity/commerce/pim/templates/**` and first-party PIM JavaScript only.
- `services/router/src/contextunity/router/**` duplicate-code hotspots reported by jscpd.
- `extensions/rag/ui/**` first-party UI composables, stores, server middleware, and export utilities.
- Static-analysis configuration/excludes for pi-lens/ruff/jscpd where supported.

### Out of Scope / Must Exclude From Gates

- Vendored/minified JavaScript:
  - `**/vendor/**`
  - `**/*.min.js`
  - `extensions/commerce/src/contextunity/commerce/pim/static/pim/js/vendor/**`
- Generated Astro/types output:
  - `docs/website/.astro/**`
- Migrations unless the finding is exploitable at runtime.
- Broad rewrites of Commerce/RAG product features unrelated to the flagged issue families.

### Invariants

- Do not change database schema unless a specific SQL/path finding requires it and a migration plan is approved separately.
- Do not break existing harvester config formats without compatibility tests.
- Do not move vendor files into source lint gates; exclude them instead.
- Do not replace Django/Oscar admin conventions with generic abstractions that reduce framework clarity.
- Keep Router platform boundaries intact: no Commerce-specific logic in `contextunity.router` or `contextunity.core`.
- Any security validation failure must raise a typed `ContextUnityError` subclass where platform code is involved; Django form/admin validation may use Django-native validation errors.

## 3. Execution Steps (Embedded ToDo)

### Phase 0 — Scope & Baseline the Scanner Output

- [ ] Export a filtered pi-lens report that excludes vendor/generated paths. This prevents chasing minified code and makes the remaining finding count meaningful.
  - Suggested exclude set: `**/vendor/**`, `**/*.min.js`, `docs/website/.astro/**`, `**/migrations/**`, `node_modules/**`.
- [ ] Create a triage spreadsheet/table in this plan or a sibling appendix with columns: `finding`, `file`, `line`, `true_positive`, `risk`, `fix_strategy`, `test_required`.
- [ ] Run targeted grep/AST checks for each issue family to confirm exact current locations before editing:
  ```bash
  rg -n "execute\(|raw\(|cursor\.execute|format\(|f\".*SELECT|\.extra\(" extensions/commerce/src/contextunity/commerce
  rg -n "open\(|Path\(|resolve\(|joinpath\(|FileSystemStorage|default_storage" extensions/commerce/src/contextunity/commerce
  rg -n "except:\s*$" extensions/commerce
  ```

### Phase 1 — Commerce SQL Injection Hardening

- [ ] Inspect all SQL warning locations in Commerce harvester/matcher and classify them:
  - parameterized query already safe;
  - dynamic table/column identifier risk;
  - raw string interpolation risk;
  - migration/test-only false positive.
- [ ] For value parameters, convert to DB-driver parameter binding rather than string interpolation.
  - Psycopg style: `cursor.execute("... WHERE id = %s", [value])`.
  - Django ORM preferred where practical.
- [ ] For dynamic identifiers, add an explicit allowlist/identifier quoting helper local to Commerce persistence/query modules. Do not place Commerce schema logic in Core.
- [ ] Add regression tests for malicious values such as `"x'; DROP TABLE ...; --"` and suspicious identifiers such as `"foo;DELETE"`.
- [ ] Verify matcher query behavior still returns expected rows for normal filters and rejects/escapes unsafe identifiers.

### Phase 2 — Commerce Path Traversal Hardening

- [ ] Inventory all Commerce path traversal warnings and categorize by operation:
  - operator config path;
  - supplier-uploaded/imported file;
  - image download/cache path;
  - Django storage path;
  - management-command local-only path.
- [ ] Introduce a Commerce-local path validation helper for file-system paths that must stay within a base directory:
  ```python
  def resolve_under_base(base: Path, candidate: str | Path) -> Path:
      resolved_base = base.resolve()
      resolved_candidate = (resolved_base / candidate).resolve()
      if not resolved_candidate.is_relative_to(resolved_base):
          raise ValidationError("Path escapes allowed base directory")
      return resolved_candidate
  ```
- [ ] For Django storage object names, validate logical storage keys separately from filesystem paths. Reject absolute paths, `..`, NUL bytes, and backslash traversal.
- [ ] Add tests for `../`, absolute paths, URL-encoded traversal where applicable, and valid nested paths.
- [ ] Ensure image/fetcher code logs sanitized path labels, not full sensitive local paths.

### Phase 3 — Commerce Bare Except Cleanup

- [ ] Replace `except:` with typed exceptions or `except Exception as exc` only when immediately wrapping/logging with context.
- [ ] Preserve `KeyboardInterrupt` and `SystemExit` behavior in management commands and scripts.
- [ ] Where failures are expected fallback behavior, log the exception with bounded/sanitized context and add unit tests for fallback paths.
- [ ] Add a targeted static check or ruff rule if feasible so new bare excepts fail CI for Commerce source.

### Phase 4 — Duplicate Code Reduction in Router and Commerce

- [ ] Filter jscpd output to first-party, non-vendor files and rank duplicates by risk and churn.
- [ ] Router candidates to inspect first:
  - LLM provider wrappers with duplicated request/response/error handling.
  - `node_executors/federated.py` and `node_executors/platform.py` duplicated execution/error paths.
  - SQL planner/verifier/visualizer shared config patterns.
- [ ] Commerce candidates to inspect first:
  - PIM matcher template script partials.
  - Product/stock/dealer modal JavaScript fragments.
  - Harvester DB persistence helpers.
- [ ] Extract only stable, repeated behavior into named helpers/components. Do not create generic `utils` dumping grounds.
- [ ] Add regression tests or snapshot/template tests where extraction touches rendered UI or execution behavior.

### Phase 5 — RAG UI Complexity Reduction

- [ ] Exclude generated/build output and run a RAG-UI-focused complexity report only on first-party files.
- [ ] Prioritize these hotspots from the report:
  - `extensions/rag/ui/composables/useAgui.ts`
  - `extensions/rag/ui/composables/useHttpClient.ts`
  - `extensions/rag/ui/utils/export/pdf.ts`
  - `extensions/rag/ui/utils/export/markdown.ts`
  - `extensions/rag/ui/utils/bookmark.ts`
  - auth middleware/API handlers with high boolean/parameter complexity.
- [ ] Split large composables by responsibility:
  - transport/client state;
  - chat session state;
  - streaming/event handling;
  - persistence/bookmarks;
  - export formatting.
- [ ] Replace long parameter lists with typed options objects where call sites remain readable.
- [ ] Convert deeply nested branches to guard clauses and named predicates.
- [ ] Add or update UI/unit tests around auth/session state, export output, and bookmark behavior before/after refactors.

### Phase 6 — Quality Gate Configuration

- [ ] Update pi-lens/static-analysis excludes so vendor/generated files do not dominate reports.
- [ ] Add targeted CI/static checks for the actionable issue families where practical:
  - no bare `except:` in Commerce source;
  - no raw SQL interpolation in Commerce query modules except allowlisted identifier helpers;
  - no unsafe path joining in Commerce storage/import modules.
- [ ] Document the accepted false-positive policy for migrations, vendor files, and generated files.

### Phase 7 — Verification

- [ ] Run Commerce targeted tests after SQL/path/except fixes:
  ```bash
  cd extensions/commerce
  uv run pytest tests -q
  ```
- [ ] Run Router targeted tests after duplicate-code extraction:
  ```bash
  uv run pytest services/router/tests -q
  ```
- [ ] Run RAG UI checks after complexity refactors from `extensions/rag/ui` using the package's configured commands.
- [ ] Run static checks again with filtered scope and attach before/after counts to this plan.
- [ ] Run MemPalace hygiene after any file moves/deletes:
  ```bash
  python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
  ```

## 4. User Review Required

> [!IMPORTANT]
> This plan touches Commerce security-sensitive data import/query paths, Router shared execution abstractions, and RAG UI architecture. It must be executed in phases with tests and review after each phase. Do not attempt a single mega-refactor. Approval is required before implementing any code changes from this plan.

## 5. Acceptance Criteria

- Filtered static-analysis report excludes vendor/generated noise and shows actionable counts only.
- All true-positive Commerce SQL injection findings are fixed or documented with evidence as false positives.
- Commerce path traversal sinks validate base-directory or storage-key constraints.
- Commerce has no bare `except:` in first-party source except explicitly documented generated/legacy exclusions.
- Router/Commerce duplicate cleanup reduces repeated execution/template logic without introducing generic helper sprawl.
- RAG UI highest-complexity files are split or simplified with behavior-preserving tests.
- Targeted tests and static checks are green for each touched component.


# ==========================================================================
# FILE: docs/plans/_platform/high_systemd_deployment_architecture.md
# ==========================================================================

# Systemd Deployment Architecture & Configuration Specification

> **Status**: ACTIVE PLAN — partially implemented
> **Priority**: HIGH
> **Created**: 2026-04-13 (Consolidated from multiple legacy infrastructure plans)
> **Scope**: All Backend Services (Router, Brain, Worker, View, Shield)

---

## 1. Problem Statement

Historically, deploying ContextUnity involved convoluted setups utilizing either `.env` files placed alongside source code or Docker/LXC containers with ambiguous lifecycles.
*   **Security Risks**: `.env` files in application directories are susceptible to LFI (Local File Inclusion) or accidental Git commits. They lack structure and type safety.
*   **Lifecycle Issues**: Abrupt process termination drops active gRPC connections or incomplete temporal tasks.
*   **Target Architecture**: We enforce a **100% native systemd** deployment managed idempotently via **Ansible**. Containers are deprecated for service execution.

This document unifies the standards for deployment idempotency, the 3-tier secret/configuration architecture, and service graceful shutdown mechanisms.

---

## 2. The 3-Tier Configuration Architecture

ContextUnity strictly enforces the following hierarchy to decouple secrets from unclassified environment data.

```
┌─────────────────────────────────────────────┐
│  Tier 1: systemd-creds (encrypted on disk)  │
│  Only absolute secrets. Read via            │
│  _read_credential() from contextunity.core. │
│                                             │
│  • SHIELD_MASTER_KEY, SHIELD_ENCRYPTION_KEY │
│  • CU_PROJECT_SECRET, REDIS_SECRET_KEY      │
│  • DJANGO_SECRET_KEY, LANGFUSE_SECRET_KEY   │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 2: YAML/TOML Config Files             │
│  Loaded via _read_service_file().           │
│                                             │
│  • gRPC endpoints, TLS certificates         │
│  • Log levels, telemetry endpoints          │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 3: .env (development fallback)        │
│  Default for local dev workflows only.      │
└─────────────────────────────────────────────┘
```

**Settings priority**: config file (YAML/TOML) > .env > defaults
**Secrets priority**: systemd-creds > env var > empty string

### 2.1 Systemd-creds Implementation (✅ COMPLETE)

**Code**: `contextunity.core.config.env._read_credential()` reads from systemd `LoadCredential` path with env fallback.

**Ansible**: `cu_service/tasks/deploy_one.yml` provisions encrypted credentials:
- Creates `/etc/credstore.encrypted/`
- Encrypts secrets via `systemd-creds encrypt` per `svc_cfg.credentials` list
- `service.j2` template injects `LoadCredentialEncrypted=` directives conditionally

**Used for**: `SHIELD_MASTER_KEY`, `CU_PROJECT_SECRET`, `REDIS_SECRET_KEY` (via `factory.py`).

### 2.2 YAML/TOML Service Configuration (⚠️ PARTIALLY COMPLETE)

**Code — ✅ DONE**: `contextunity.core.config.loader._read_service_file()` discovers config files named by service (`brain.yml`, `router.toml`).

Resolution order (first file wins):

1. `CU_{SERVICE}_CONFIG_FILE` env → explicit file path
2. `CONTEXTUNITY_CONFIG_DIR` / `CU_CONFIG_DIR` env → directory override
3. `.contextunity/{service}.yml|toml` → project-local
4. `~/.contextunity/{service}.yml|toml` → user-local
5. `/etc/contextunity/{service}.yml|toml` → system / Ansible

Secret-like keys are automatically stripped from loaded files. Each service has a `{service}.yaml.example` template.

**Ansible — ❌ NOT DONE**: The Ansible `cu_service` role does NOT deploy YAML config files. Production still relies entirely on `.env` via `EnvironmentFile=`. To complete Tier 2:

- [ ] Create Jinja templates for YAML configs (`brain.yml.j2`, `router.yml.j2`, etc.)
- [ ] Add Ansible task in `deploy_one.yml` to render and deploy to `/etc/contextunity/{service}.yml`
- [ ] Create `/etc/contextunity/` directory in the role
- [ ] Migrate non-secret settings from `{service}.env.j2` → `{service}.yml.j2`
- [ ] Keep `EnvironmentFile=` in `service.j2` for secrets-only `.env` (reduced set)
- [ ] Verify services load correctly with YAML + minimal `.env`

**CLI — ❌ NOT DONE**: Future `contextunity` CLI tool for managing config directories is not yet implemented. Current CLI is `contextunity-core` (limited to `mint` and utility commands).

### 2.3 Core Config Package (✅ COMPLETE)

`contextunity.core.config` package:

- `models.py` — `SharedSecurityConfig`, `SharedConfig`, `ServiceConfig` (Pydantic)
- `env.py` — `get_env`, `get_bool_env`, `set_env_default`, `_read_credential`
- `loader.py` — `_read_service_file`, `_load_config_file` (YAML + TOML discovery)
- `factory.py` — `get_core_config`, `load_service_config`, `ServiceConfigRegistry`

All services inherit `ServiceConfig` and use `load_service_config()` factory. 48 tests.

---

## 3. Idempotent Ansible Orchestration (✅ COMPLETE)

Two-role architecture in `infrastructure/ansible/`:

### `contextunity` role — code sync
1. Syncs `packages/core/` to `/opt/contextunity/core/` (shared by all services)
2. Syncs each service to `/opt/contextunity/{svc}/`
3. Patches `pyproject.toml` workspace references → path references
4. Creates venv, installs `contextunity-core` + service via `uv pip install`

### `cu_service` role — configuration & lifecycle
1. Deploys `.env` from per-service Jinja template (`brain.env.j2`, `router.env.j2`...)
2. Provisions encrypted systemd credentials if `svc_cfg.credentials` defined
3. Renders `service.j2` → `/etc/systemd/system/contextunity-{svc}.service`
4. Optional extra units (e.g. `extra_contextunity-worker-temporal.service.j2`)
5. Django migrations for `view` service only
6. Enables, starts, health-checks port

### Playbooks
- `site.yml` — full infrastructure (OS packages, Postgres, Redis, Temporal, code, services)
- `deploy.yml` — fast code-only (rsync + restart, no OS changes)

---

## 4. Native Graceful Shutdown & Health (✅ COMPLETE)

### 4.1 gRPC Interception (Router, Brain, Shield)
Implemented in `contextunity.core.grpc_utils`:
- `graceful_shutdown()` — registers `SIGTERM`/`SIGINT` handlers via `asyncio` event loop
- `start_grpc_server()` — bind port + start + register in Redis for discovery
- Supports pre-shutdown hooks (e.g. drain bidi streams), configurable grace period, heartbeat task cancellation

### 4.2 Temporal Worker Draining
`contextunity.worker` triggers its internal cancellation token to finalize active workflow/activity boundaries before shutting down.

### 4.3 Systemd Integration
`service.j2` enforces:
```ini
[Service]
TimeoutStopSec={{ svc_cfg.stop_timeout | default(15) }}
KillMode=mixed
KillSignal=SIGTERM
Restart=on-failure
RestartSec=5s
```

Plus hardening: `NoNewPrivileges=true`, `ProtectSystem=strict`, `PrivateTmp=true`.

---

## 5. Remaining Work

| Item | Status | Effort |
|------|--------|--------|
| Ansible YAML config deployment | ❌ Not started | Medium — Jinja templates + deploy task |
| Reduce `.env.j2` to secrets-only | ❌ Not started | Low — after YAML deploy works |
| `contextunity` CLI config management | ❌ Not started | High — new CLI tool |
| Remove `EnvironmentFile=` from `service.j2` | ❌ Blocked | After YAML migration complete |


# ==========================================================================
# FILE: docs/plans/_platform/high_test_suite_budget_architecture.md
# ==========================================================================

# Test Suite Budget Architecture
**Initiative**: Platform Testing (`docs/plans/_platform`, root `tests/`, package/service test suites)
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
ContextUnity currently has a useful but uneven test layout:

- Root platform tests under `tests/` already distinguish `contract`, `inproc`, and `integration_live` intent.
- Package and service tests live beside their owners under `packages/*/tests/` and `services/*/tests/`.
- Optional extensions such as Commerce and RAG keep separate test trees and are excluded from the default root gate when they are outside the workspace.
- CI and `scripts/hooks/pre-push` still run large path-based suites, which makes the fast signal depend more on directory shape than on test value.

The goal is to introduce an explicit **test budget** for the always-run platform suite:

> Core / Golden test suite: at most 100 high-value logical tests. A new core test is accepted only when it is more valuable than the weakest current core test, or when a weaker test is merged, demoted, or removed without losing regression intent.

This is not a cap on all tests. It is a cap on the tests that run in every default gate.

**Rationale & Impact (MANDATORY)**: ContextUnity is a service mesh; slow or noisy gates encourage agents and humans to skip verification. A small core suite keeps the most important contracts permanently visible: ContextToken, ContextUnit, gRPC metadata, manifest compilation, cross-service in-process RPC, permission interceptors, and platform boundary guards. Regression tests remain preserved, but they move into explicit archive or extended jobs instead of bloating the always-run loop.

## 2. Boundaries & Invariants
- Do not delete regression coverage just to satisfy the core budget. Preserve the original bug intent in `regression` unless the test is demonstrably duplicate, impossible, or obsolete.
- Do not move tests across ownership boundaries unless the test asserts a cross-package platform invariant. Local implementation tests should stay under the package or service that owns the code.
- Do not require live Postgres, Redis, Docker, Temporal, external APIs, or real service daemons in `core`.
- Do not weaken existing security guarantees around ContextToken, service permission interceptors, tenant isolation, mTLS/PKI posture, or no-direct-env guards.
- Preserve the existing `contract`, `inproc`, `integration`, and `integration_live` markers during migration. Add budget markers beside them; do not replace semantic markers in one pass.
- Keep `extensions/commerce`, `extensions/rag`, and `extensions/spatial` out of the default root workspace gate unless their workspace membership changes.
- Any `.proto` test migration that touches `packages/core/protos/` must still run `uv run scripts/build_protos.py`.

## 3. Target Test Taxonomy

### 3.1 Core / Golden (`@pytest.mark.core`)
Budget: **maximum 100 logical tests**.

Purpose: fast, deterministic, always-run tests that protect the platform contract. These are the tests a developer or agent should run before trusting any cross-cutting change.

Allowed content:
- Token signing, verification, permission scope, and metadata propagation.
- `ContextUnit` invariants and protobuf compatibility.
- Manifest schema and SDK bootstrap smoke tests.
- gRPC interceptor and in-process service round-trip smoke tests.
- Static architectural guards that prevent known platform boundary violations.
- One representative happy path per critical service boundary.

Disallowed content:
- Implementation detail assertions for one helper function.
- Repeated variants of the same validation rule.
- Slow storage semantics, live infrastructure, or network-dependent tests.
- Bug-specific regression cases that do not generalize into an invariant.

Recommended layout:

```text
tests/core/
  test_contextunit_contract.py
  test_contexttoken_contract.py
  test_sdk_metadata_contract.py
  test_manifest_contract.py
  test_service_mesh_contract.py
  test_architecture_guards.py
  inproc/
    test_router_roundtrip.py
    test_shield_roundtrip.py
    test_worker_roundtrip.py
    test_cross_service_roundtrip.py
```

Migration note: this can be introduced with markers first, then file moves later. The first phase should avoid unnecessary churn.

### 3.2 Regression Archive (`@pytest.mark.regression`)
Budget: no hard cap. Curated by usefulness.

Purpose: preserve tests for bugs that already happened or high-risk edge cases that are too specific for core.

Recommended layout:

```text
tests/regression/
  router/
  brain/
  shield/
  zero/
  worker/
  core/
```

Each regression file should include a short module docstring or test name that states the original failure mode. A regression test may be promoted to `core` only when it protects a broad invariant, not just a historical incident.

### 3.3 Component Suites (`packages/*/tests`, `services/*/tests`)
Budget: owned by the component, not by the platform core limit.

Purpose: validate local behavior close to the code owner. These suites can contain ordinary unit tests, service-specific contract tests, model tests, and implementation-level tests when they are genuinely useful.

Rules:
- Component tests should use `@pytest.mark.component` unless they already carry a stronger semantic marker.
- A component test can also be marked `core` only if it protects a platform-wide invariant.
- Component suites should remain runnable directly, e.g. `uv run pytest services/router/tests/`.

### 3.4 Extended / In-Process Integration (`@pytest.mark.extended` + optional `@pytest.mark.inproc`)
Budget: no hard cap, but each test must justify cross-component setup cost.

Purpose: richer integration paths that are deterministic but heavier than core. Existing `tests/integration_inproc/` should mostly live here, with only the best representative smoke tests marked `core`.

Recommended command:

```bash
uv run --all-packages pytest -m "extended or inproc" -v --tb=short
```

### 3.5 Live Infrastructure (`@pytest.mark.integration_live`)
Budget: no hard cap. Not default.

Purpose: storage and infrastructure semantics that cannot be represented by in-process fakes: pgvector, Redis revocation, external service behavior, and deployment-like paths.

Recommended command:

```bash
uv run --all-packages pytest -m integration_live -v --tb=short
```

## 4. Pytest Configuration
Update root `pyproject.toml` markers:

```toml
[tool.pytest.ini_options]
markers = [
    "core: always-run golden platform suite; hard budget of <=100 logical tests",
    "component: package/service-owned tests outside the platform core budget",
    "regression: archived bug-specific tests; not part of default core gate",
    "extended: deterministic but heavier integration or behavioral coverage",
    "contract: fast deterministic contract / smoke tests (no real service TCP)",
    "inproc: strict in-process gRPC (real servicer + interceptor + SDK on localhost:0)",
    "integration: optional cross-process or legacy integration (prefer contract/inproc)",
    "integration_live: requires Postgres, Redis, or other real infra -- not a default CI gate",
]
```

Recommended commands:

```bash
# Fast default gate.
uv run --all-packages pytest -m core --strict-markers -q --tb=short

# Component suite for a touched package or service.
uv run pytest services/router/tests/ -v --tb=short

# Regression archive.
uv run --all-packages pytest -m regression -v --tb=short

# Full deterministic suite, still no live infra.
uv run --all-packages pytest -m "core or component or regression or extended or contract or inproc" -v --tb=short

# Live infrastructure only.
uv run --all-packages pytest -m integration_live -v --tb=short
```

## 5. Core Budget Enforcement
Add a lightweight budget check after the first marker pass:

```bash
uv run pytest --collect-only -q -m core | python scripts/test_budget.py --max-core-tests 100
```

The script should count collected test items, not files. It should fail when the budget is exceeded and print the current count.

Acceptance rules for adding `@pytest.mark.core`:
- The test protects a public platform contract or a critical cross-service invariant.
- The test is deterministic and does not use live infrastructure.
- The test runs quickly enough to belong in every local and CI gate.
- The author can name the weaker core test it replaces, merges with, or demotes if the suite is already at budget.

Demotion rules:
- Demote to `regression` when the test protects a historical bug but not a broad invariant.
- Demote to `component` when the test belongs to one service implementation.
- Demote to `extended` when the test is deterministic but too broad or setup-heavy for the default loop.
- Delete only when the test is duplicate, flaky without useful signal, obsolete, or asserts irrelevant implementation details.

## 6. Migration Plan for Current Tests

Current rough inventory: 156 test files under root `tests/`, `packages/`, `services/`, and selected `extensions/` when excluding virtualenv and cache directories. The migration should be marker-first, then directory cleanup.

### Phase 1: Inventory and Classify
- [ ] Generate a machine-readable inventory of collected test items with path, marker, duration, and failure history where available.
- [ ] Add missing semantic markers without moving files.
- [ ] Mark the first core candidate set. Start under budget; do not aim for exactly 100.
- [ ] Tag obvious bug-history tests as `regression`.
- [ ] Tag ordinary package/service tests as `component`.
- [ ] Tag heavier deterministic cross-service paths as `extended`.

Suggested first core candidates:
- `tests/contracts/test_sdk_metadata_smoke.py`
- `tests/test_architecture_conformance.py`
- `tests/test_service_mesh_auth.py`
- `tests/test_token_compliance.py`
- Representative tests from `tests/integration_inproc/`, not every variant.
- Core manifest, protobuf, token, SDK, and security smoke tests from `packages/core/tests/`.
- One interceptor or service contract smoke per service where it protects platform behavior.

### Phase 2: Configure Gates
- [ ] Register `core`, `component`, `regression`, and `extended` markers in root `pyproject.toml`.
- [ ] Add `scripts/test_budget.py`.
- [ ] Update `scripts/hooks/pre-push` to run the core budget gate first.
- [ ] Keep the existing full deterministic suite as a second phase while migration is in progress.
- [ ] Add a CI job named `core-golden` that runs on every platform code change.
- [ ] Add a CI job named `regression-archive` that runs on PRs touching test-covered domains, or at least nightly/pre-release.
- [ ] Keep live infrastructure jobs separate and explicitly marked.

### Phase 3: Reshape Root Tests
- [ ] Create `tests/core/` and move only platform-owned golden tests there.
- [ ] Create `tests/regression/` for root-owned historical bug tests.
- [ ] Keep `tests/integration_inproc/` for heavier in-process suites, or move them under `tests/extended/inproc/` after imports stabilize.
- [ ] Update `tests/README.md`, `tests/contracts/README.md`, `tests/integration_inproc/README.md`, and `tests/LIVE_INFRA.md`.
- [ ] Grep docs and hooks for stale path assumptions after moves.

### Phase 4: Component Ownership Cleanup
- [ ] For `packages/core/tests/`, promote only broad Core protocol tests to `core`; keep local model/helper tests as `component`.
- [ ] For `services/router/tests/`, keep graph compiler and platform tool implementation tests as `component`; promote only manifest registration, execution contract, and permission-path smokes when they protect platform invariants.
- [ ] For `services/brain/tests/`, keep pgvector/Postgres behavior out of `core`; use `integration_live` for storage semantics.
- [ ] For `services/shield/tests/`, split pure token/PKI/interceptor invariants from Redis-backed revocation or policy-store paths.
- [ ] For `services/zero`, `worker`, `view`, and `workshop`, promote only representative service-boundary smokes if they are fast and deterministic.
- [ ] Leave optional non-workspace suites (`extensions/commerce`, `extensions/rag`, `extensions/spatial`) under their package-local commands unless their workspace status changes.

### Phase 5: Enforce the Budget Culture
- [ ] Add a short "Adding a Core Test" checklist to `tests/README.md`.
- [ ] Require PRs that add `@pytest.mark.core` to state the invariant protected and the test displaced, merged, or demoted when at budget.
- [ ] Periodically review the slowest and weakest core tests.
- [ ] Track core count and runtime in CI output.
- [ ] Treat flaky core tests as release blockers: fix, demote, or delete with rationale.

## 7. Proposed CI Shape

```text
lint
core-golden
  uv run --all-packages pytest -m core --strict-markers -q --tb=short
  uv run pytest --collect-only -q -m core | python scripts/test_budget.py --max-core-tests 100

changed-component-tests
  packages/core/tests/ when packages/core changes
  services/router/tests/ when router or core changes
  service-local suites for touched services

regression-archive
  uv run --all-packages pytest -m regression -v --tb=short

extended-inproc
  uv run --all-packages pytest -m "extended or inproc" -v --tb=short

live-infra
  explicit/manual/nightly/pre-release only
```

During migration, keep the existing full monorepo test matrix as a safety net. Remove or narrow it only after the marker taxonomy is stable and the core gate has caught real regressions for several cycles.

## 8. User Review Required
> [!IMPORTANT]
> This plan changes test governance, CI expectations, and pre-push behavior. The risky part is not adding markers; it is later demoting or deleting tests. No test should be removed solely to satisfy the number 100. The required review question for implementation is: which current tests deserve to be in the first `core` candidate set, and which should become `regression` instead of disappearing?


# ==========================================================================
# FILE: docs/plans/_platform/high_tui_observability.md
# ==========================================================================

# TUI Observability Interface
**Initiative**: Platform CLI / Local Dev Experience
**Priority**: High
**Status**: 🔨 In Progress

## 1. Context & Goal

The TUI (`--tui` flag on `contextunity local up`) provides a Textual-based terminal multiplexer for observing the entire local platform in a single terminal. It replaces the need for tmux/multiple terminals when developing against ContextUnity services.

**Rationale**: Local development involves 4+ services (Router, Brain, Worker, View) plus project subprocesses. Without a unified observability interface, developers must juggle terminals, miss critical logs, and lack visibility into the registered project state. The TUI solves this by providing per-service log tabs, live project manifest inspection, and configuration display — all in one screen.

## 2. Boundaries & Invariants

### Files
- `packages/cli/src/contextunity/cli/tui.py` — Main TUI app (SupervisorTUI)
- `packages/cli/src/contextunity/cli/local_supervisor.py` — LocalSupervisor (non-TUI mode)
- `services/router/src/contextunity/router/service/mixins/registration.py` — RegisterManifest handler
- `services/router/src/contextunity/router/service/mixins/persistence.py` — Redis bundle persistence
- `packages/core/protos/router.proto` — Router gRPC service definition (Phase 3)

### Invariants
- TUI must NEVER import router/brain/worker internals directly — all data via Redis or gRPC
- Configuration display must REDACT all secrets (pattern-based: `secret`, `key`, `password`, `token`, `credential`, `hmac`)
- Pydantic model_fields accessed at class level (not instance) to avoid V3 deprecation
- All errors inherit from `ContextUnityError`
- No `os.environ` in config display — only Pydantic model values
- Subprocess lifecycle: SIGTERM → 5s grace → SIGKILL with named logging

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Core TUI Infrastructure ✅

- [x] **Textual app scaffolding** — `SupervisorTUI` with `TabbedContent`, `Header`, `Footer`
- [x] **Per-service log tabs** — Main, Router, Brain, Worker, View with `RichLog` widgets
- [x] **Subprocess management** — `start_new_session=True`, pipe-based stdout capture, threaded readers
- [x] **Graceful shutdown** — SIGTERM → 5s wait → SIGKILL with process name logging
- [x] **Mnemonic hotkeys** — `m/r/b/w/v/p/c` for tab switching, `q` quit, `R` restart
- [x] **Log suppression** — Filter Django dev server noise (startup warnings)

### Phase 2: Service Logging Fixes ✅

- [x] **Router subprocess logging** — Added `setup_logging()` to `router/service/local.py` entry point
- [x] **Brain subprocess logging** — Added `setup_logging()` to `brain/service/local.py` entry point
- [x] **Worker subprocess logging** — Added `setup_logging()` to `worker/local.py` entry point
- [x] **PYTHONUNBUFFERED=1** — Forced on all subprocesses for real-time log streaming

### Phase 3: Config Tab ✅

- [x] **Service configuration display** — `ServiceConfig` fields rendered via `load_service_config()`
- [x] **Security configuration display** — `SharedSecurityConfig` fields rendered separately
- [x] **Secret redaction** — Pattern-based `_redact()` for sensitive fields
- [x] **Pydantic V3 compliance** — `model_fields` accessed on class, not instance
- [x] **Word wrap** — `RichLog(wrap=True)` to prevent horizontal overflow

### Phase 4: Projects Tab — Redis Discovery ✅

- [x] **Auto-refreshing poll** — Background thread polls every 10s (0.5s granularity for stop signal)
- [x] **Project cards as columns** — `ProjectCard` widgets in `Horizontal` container with scroll
- [x] **Registry data** — owner, security mode (shield/hmac/none), key ID
- [x] **Bundle data from Redis** — `router:registrations:<project_id>` persisted bundles
- [x] **Rich manifest rendering**:
  - Tools with types (bidi, sql, commerce, etc.)
  - Graphs with source type (template/builtin/inline), default marker ★
  - Nodes: name, type, LLM model, PII 🔒 indicator, tool bindings
  - Edges: simplified flow (source → target, conditional branches)
  - Policy: default LLM, fallback models, langfuse on/off
  - Services enabled list

### Phase 5: IntrospectRegistrations RPC — HMAC (Minimal) 📋

Router exposes registered manifest data via gRPC for environments without Redis.

- [x] **Proto addition** — Add `IntrospectRegistrations` to `RouterService` in `router.proto`
- [x] **Rebuild stubs** — `uv run scripts/build_protos.py`
- [x] **Router handler** — New mixin method reading from `_project_configs`, `_project_tools`, `_project_graphs`
- [x] **Response sanitization** — Strip `project_secret`, `api_keys`, `stream_secret`, `model_secret_ref`, `prompt_ref`
- [x] **Interceptor permission** — `"IntrospectRegistrations": "router:introspect"` in permission map
- [x] **HMAC auth in local mode** — Interceptor accepts HMAC token when `CU_LOCAL_MODE=1`, even if Shield is configured
- [x] **TUI gRPC client** — Fallback path: if Redis bundles empty, call `IntrospectRegistrations` with HMAC-signed token
- [x] **Token minting in TUI** — `HmacBackend().create_token(permissions=["router:introspect"], allowed_tenants=["*"], ttl=60)`

**Fallback chain:**
```
1. Redis bundles (router:registrations:*)     → fast, no auth
2. gRPC IntrospectRegistrations (HMAC token)  → no-Redis fallback
3. Empty card: "Waiting for projects..."      → last resort
```

**Interceptor logic:**
```python
# In CU_LOCAL_MODE, accept HMAC for introspection even when Shield is primary
if rpc_name == "IntrospectRegistrations" and os.environ.get("CU_LOCAL_MODE") == "1":
    try:
        return HmacBackend().verify(token)
    except Exception:
        pass  # fall through to Shield
```

### Phase 6: IntrospectRegistrations — Shield Broker (Future) 📋

Full production-grade flow using Shield as identity broker.

- [ ] **Shield `IssueServiceToken` RPC** — Shield issues scoped session tokens to platform CLI tools
- [ ] **CLI Shield client** — `cu` CLI requests session token from Shield with `router:introspect` scope
- [ ] **Ed25519 verification** — Router verifies Shield-issued token via standard Shield flow
- [ ] **Multi-tenant scoping** — Admin token sees all projects; project token sees only own manifest
- [ ] **Token caching** — CLI caches Shield session token for TTL duration (avoid per-call round-trip)

**Flow:**
```
CLI → Shield.IssueServiceToken(scope="router:introspect")
   ← session_token (Ed25519, TTL=60s)
CLI → Router.IntrospectRegistrations(session_token)
      Router → Shield.Verify(session_token) ✓
   ← sanitized manifest data
```

### Phase 7: UX Polish (Future) 📋

- [ ] **Log search/filter** — `/` key to activate search within active RichLog
- [ ] **Config hot-reload** — Watch `settings.yaml` for changes, re-render Config tab
- [ ] **Interactive project actions** — Trigger re-indexing, graph reload from Projects tab
- [ ] **Service health indicators** — Green/red dots next to tab names
- [ ] **`contextunity stop`** — CLI command to stop a running TUI/supervisor (currently Ctrl+C only)

## 4. Authentication Design

### Local Mode (CU_LOCAL_MODE=1)

| Component | Auth Mechanism | Secret |
|-----------|---------------|--------|
| CLI → Router | HMAC | `CU_PROJECT_SECRET` (shared via env) |
| Project → Router | HMAC | `CU_PROJECT_SECRET` (shared via env) |
| CLI → Shield | N/A (Shield is local) | — |

HMAC is always available because `CU_PROJECT_SECRET` is set by the CLI before launching services. Both the TUI and the Router have it.

### Production Mode

| Component | Auth Mechanism | Secret |
|-----------|---------------|--------|
| CLI → Shield | Ed25519 service identity | Platform keypair |
| CLI → Router | Shield session token | Ed25519 (via Shield) |
| Project → Router | Shield session token | Project keypair |

Shield acts as the central identity broker. CLI must authenticate with Shield first.

## 5. User Review Required

> [!IMPORTANT]
> Phase 5 (IntrospectRegistrations HMAC) requires modifying `router.proto` and rebuilding gRPC stubs. This is a new RPC surface on the Router.

> [!IMPORTANT]
> The HMAC fallback in the interceptor (`CU_LOCAL_MODE` check) creates a deliberate auth bypass for local development. This is safe because: (1) only in local mode, (2) Router listens on localhost, (3) read-only RPC, (4) HMAC still requires shared secret.


# ==========================================================================
# FILE: docs/plans/platform/high_type_unification.md
# ==========================================================================

# Platform Type Unification & Error Contract Validation
**Initiative**: packages/ & services/ (cross-cutting)
**Priority**: High
**Status**: 🔧 In Progress — Phase 0 Complete, Phase 1 Starting

## 1. Context & Goal

We are standardizing type contracts, exception hierarchies, and error handling across the ContextUnity platform. Currently, typing and error handling are highly fragmented. Some services follow a clean, testable pattern (shield, zero); others have accumulated ad-hoc dicts, bare `Exception` raises, and duplicated type definitions (router, brain).

**Rationale & Impact**: Unified contracts make the platform:
- **Predictable**: Every service error maps to a known gRPC status via `ErrorRegistry`.
- **Debuggable**: Structured errors with stable codes propagate cleanly through `@grpc_error_handler`.
- **Maintainable**: Shared `TypedDict`/`TypeAlias` contracts eliminate shape drift between services.
- **Auditable**: Type-checker at 0 errors means no silent `None` returns, no untyped dict leaks.

---

## 2. Analysis: What's Golden (Keep & Extend)

### 2.1 Exception Hierarchy (`core/exceptions.py`) ✅ GOLDEN

The foundation is solid and well-designed:

```
ContextUnityError (code="INTERNAL_ERROR")          ← CORE OWNS
├── ConfigurationError
│   ├── RedisNotAvailable
│   └── ServiceStartupError
├── SecurityError
│   └── TamperDetectedError
├── ProviderError
│   └── StorageError
│       ├── DatabaseConnectionError
│       └── RedisConnectionError
└── PlatformServiceError

ContextrouterError (→ ContextUnityError)             ← ROUTER OWNS
├── RouterGraphBuilderError
├── RouterLLMError
├── RouterModelError
├── RouterRetrievalError
├── RouterToolTimeout
├── RouterStreamError
├── RouterPIIError
├── RouterPluginError
├── RouterRegistryError
└── RouterConnectorError

ContextbrainError (→ ContextUnityError)              ← BRAIN OWNS
├── BrainIngestionError
├── BrainPluginError
├── EmbeddingError
├── BrainStorageError
└── BrainGraphError

CommerceTransformerError (→ ContextUnityError)       ← COMMERCE OWNS
├── HarvestTransformError
└── HarvestAnomalyError

CommerceIngestionError (→ ContextUnityError)         ← COMMERCE OWNS
├── HarvestFetchError
└── HarvestDuplicateError

ModelError (→ ContextUnityError)                     ← ROUTER LEGACY (models/types.py)
├── ModelCapabilityError
├── ModelExhaustedError
├── ModelTimeoutError
├── ModelRateLimitError
└── ModelQuotaExhaustedError
```

**What works well:**
- Every exception has a stable `code` string (`"SECURITY_ERROR"`, `"STORAGE_ERROR"`).
- `ErrorRegistry` provides bidirectional mapping: code → class, class → code.
- `@register_error` decorator for extensibility.
- `ContextUnityError.__init__` accepts `**kwargs` as `details` — structured context without string interpolation.

### 2.2 gRPC Error Decorators (`core/grpc_errors.py`) ✅ GOLDEN

```python
@grpc_error_handler       # Unary RPCs
@grpc_stream_error_handler # Streaming RPCs
```

**What works well:**
- Automatic mapping: `ContextUnityError.code` → `grpc.StatusCode`.
- Trailing metadata with `error-code` for client-side structured handling.
- `asyncio.CancelledError` handled cleanly (not logged as errors).
- `response_factory` hook for custom error response shaping.

### 2.3 Brain Handler Pattern ✅ GOLDEN

`services/brain/service/handlers/knowledge.py` demonstrates the ideal pattern:

```python
class KnowledgeHandlersMixin:
    @grpc_stream_error_handler
    async def Search(self, request, context):
        unit = parse_unit(request)                    # 1. Parse ContextUnit
        token = extract_token_from_context(context)   # 2. Extract auth
        validate_token_for_read(...)                  # 3. Validate permissions
        params = SearchPayload(**unit.payload)         # 4. Validate payload via Pydantic
        validate_tenant_access(token, params.tenant_id, context)  # 5. Tenant check
        # 6. Business logic
        results = await self.storage.hybrid_search(...)
        # 7. Structured response
        for res in results:
            yield make_response(payload={...}, parent_unit=unit)
```

**Pattern**: `decorator → parse → auth → validate → execute → respond`.  
No `try/except Exception` needed — the decorator handles it all.

### 2.4 Brain `payloads.py` ✅ GOLDEN

```python
class StrictPayloadModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

class SearchPayload(StrictPayloadModel):
    tenant_id: str
    query_text: str
    limit: int = 10
    ...
```

**What works well:**
- `extra="forbid"` prevents payload injection attacks.
- Pydantic provides auto-validation, defaults, and typed access.
- Every RPC has its own payload model — no loose `dict[str, Any]` extraction.

### 2.5 Zero `schemas.py` ✅ GOLDEN

```python
class ZeroState(TypedDict):
    session_id: str
    tenant_id: str
    raw_prompt: str
    ...

class ZeroStateUpdate(TypedDict, total=False):
    ...  # same fields, all optional
```

**What works well:**
- Full/Partial state pair (`ZeroState` + `ZeroStateUpdate`) — safe for LangGraph reducers.
- `TypedDict` for shapes that cross the gRPC boundary or state machine boundary.
- `Mapping[str, object]` for read-only parameters (`MiddlewareStats`).
- Dedicated `schemas.py` file per service — single source of truth for shapes.

### 2.6 Router `core/types.py` — StructData & Query ✅ GOLDEN

```python
type StructDataPrimitive = str | int | float | bool | None
type StructDataValue = StructDataPrimitive | list["StructDataValue"] | dict[str, "StructDataValue"]
type StructData = dict[str, StructDataValue]
```

Also `Query = TextQuery | SqlQuery | QueryPayload` discriminated union with `kind` literal.

**What works well:**
- Recursive JSON-safe type eliminates `dict[str, Any]` at serialization boundaries.
- `coerce_struct_data()` utility for boundary normalization.
- Discriminated union pattern for query types.

### 2.7 Core SDK Types (`core/sdk/types.py`) ✅ GOOD, NEEDS EXTENSION

```python
JsonPrimitive: TypeAlias = str | int | float | bool | None
JsonValue: TypeAlias = JsonPrimitive | dict[str, "JsonValue"] | list["JsonValue"]
JsonDict: TypeAlias = dict[str, JsonValue]
ToolPayload: TypeAlias = dict[str, object]
ToolResult: TypeAlias = dict[str, object]
PromptMap: TypeAlias = Mapping[str, object]
```

**Good foundation but too few aliases.** Missing semantic types for commonly repeated shapes.

### 2.8 Service-Level Exception Base Classes ✅ CORRECT PATTERN

```python
# services/router/core/exceptions.py
class ContextrouterError(ContextUnityError): pass

# services/brain/core/exceptions.py
class ContextbrainError(ContextUnityError): pass
```

**What works well:** Thin subclass, inherits `code`/`message`/`details`, caught automatically by gRPC decorators.
**What's missing:** No service-specific sub-exceptions with user-friendly messages.

---

## 3. Analysis: Weaknesses & Issues

### 3.1 Duplicated Types Between Services ❌ CRITICAL

`StructData`, `StructDataValue`, `coerce_struct_data()` are **copy-pasted identically** in:
- `services/router/src/contextunity/router/core/types.py` (PEP 695 `type` syntax)
- `services/brain/src/contextunity/brain/core/types.py` (old `Union` syntax)
- `packages/core/src/contextunity/core/sdk/types.py` (different alias: `JsonValue`)

**All three are the same concept.** Should live in `core` only.

### 3.2 Zero Servicer — Manual gRPC Error Handling ❌ ANTI-PATTERN

```python
# zero/service/servicer.py — EVERY RPC does this:
except Exception as e:
    logger.error("Anonymize failed: %s", e, exc_info=True)
    context.set_code(grpc.StatusCode.INTERNAL)
    context.set_details("Internal processing error")
    return self._build_error("Internal processing error", req_unit)
```

Zero has 0 pyright errors (good typing), but every RPC handler has its own `try/except Exception` block instead of using `@grpc_error_handler`. This is the same boilerplate repeated 7 times. Zero is synchronous (not `async`), so the async decorators don't apply directly — we need sync variants or a wrapper.

### 3.3 Router — Bare `ValueError` / `RuntimeError` Everywhere ❌ CRITICAL

50+ bare exception raises across the router:
- `raise ValueError("entry_point must be a .py file")` — should be `ConfigurationError`
- `raise ValueError(f"Unknown provider: {name}")` — should be `ProviderError`  
- `raise RuntimeError("contextunity.zero anonymization failed")` — should be `PlatformServiceError`
- `ConnectionError` in `stream_executors.py` — should be `PlatformServiceError`

The gRPC decorator's fallback branch catches these and maps them generically (`ValueError → INVALID_ARGUMENT`), but this is a leaky abstraction — the caller doesn't get structured error codes.

### 3.4 Brain — Bare `ValueError` / `RuntimeError` in Ingestion ❌ CRITICAL

Similar to router: 50+ bare exceptions in `ingestion/rag/` subsystem:
- `raise ValueError("BookPlugin._analyze_chunks_batch requires core_cfg")` — should be `ConfigurationError`
- `raise ValueError("No plugin registered for: {source_type}")` — should be `IngestionError`
- `raise RuntimeError(...)` in book plugin — should be `IngestionError` or `GraphBuilderError`

### 3.5 Core `interfaces.py` — Legacy Duplication ❌ REMOVE

`packages/core/src/contextunity/core/interfaces.py` defines `BaseTransformer` and `Transformer` using old `Dict[str, Any]` typing. Meanwhile, `services/router/core/interfaces.py` has a more complete, modern version with `BaseAgent`, `IRead`, `IWrite`, `BaseConnector`, `BaseTransformer`, `BaseProvider`. 

The core version is a ghost — either used by nobody or only by an obsolete path. Should be consolidated.

### 3.6 Router State Duplication ❌ FIX

Two parallel state definitions exist:
1. `router/core/state.py` — Pydantic-based (`_BaseState → InputState → AgentState → OutputState`)
2. `router/cortex/core_state.py` — TypedDict-based (same names, used by LangGraph)

The comment says "During migration..." but both exist and have drifted. Fields are slightly different (`rag_filter`, `grounding_response`, `enable_rag` in cortex version but not in Pydantic version).

### 3.7 Untyped Generic Classes ❌ BULK (403 router + 271 brain errors)

Majority of pyright errors are `reportMissingTypeArgument`:
- `asyncio.Queue` → `asyncio.Queue[dict[str, Any] | None]`
- `asyncio.Future` → `asyncio.Future[dict[str, Any]]`
- Bare `dict`, `list`, `tuple` in function signatures

### 3.8 Brain Mixin Attribute Access ❌ STRUCTURAL

Brain uses mixins (`KnowledgeHandlersMixin`, `TraceHandlersMixin`, etc.) that access `self.storage`, `self.embedder`, `self.duckdb` — but pyright can't see these because the mixin classes don't declare them. Need either:
- A `Protocol` for the mixin host
- Abstract property declarations in a shared base

### 3.9 Router `ModelError` Redefinition ❌ SHADOW

`services/router/src/contextunity/router/modules/models/types.py:257` defines a `ModelError(ContextUnityError)` — but `core/exceptions.py` already has `ModelError`. This shadows the core class and may confuse `ErrorRegistry` lookups.

### 3.10 SDK Clients: The `dict[str, Any]` Black Hole ❌ CRITICAL (MISSED)

Every SDK client method returns `dict[str, Any]`:

```python
# ZeroClient — ALL methods return dict[str, Any]
async def anonymize(...) -> dict[str, Any]
async def scan_pii(...) -> dict[str, Any]

# ShieldClient — 10+ methods, all return dict[str, Any]
async def get_secret(...) -> dict[str, Any]
async def encrypt(...) -> dict[str, Any]

# RouterClient
async def execute_agent(...) -> dict[str, Any]
async def execute_node(...) -> dict[str, Any]

# BrainClient.graph_search
async def graph_search(...) -> dict[str, Any]
```

The **only** exception is `BrainClient.search()` which returns `list[SearchResult]` — the golden example.

This means **the entire type system is defeated at the SDK boundary**. Server-side Pydantic validation is strong, but every caller of the SDK gets `dict[str, Any]` and must guess keys. The type contracts exist on the server but are invisible to the client.

**Fix**: Each SDK method should return a typed `TypedDict` or Pydantic model (like `SearchResult` already does). These response types live in `core/sdk/types.py` or `core/sdk/responses.py` — they are the **client-visible contract**.

### 3.11 Service Helpers: 5x Duplication of `parse_unit` / `make_response` ❌ MISSED

Identical or near-identical helpers are copy-pasted across services:

| Helper | brain | router | shield | worker | zero |
|--------|-------|--------|--------|--------|------|
| `parse_unit()` | ✓ | ✓ | — | ✓ | (inline) |
| `make_response()` | ✓ | ✓ | ✓ | — | `_build_response` |
| `_build_error()` | — | `router_error_response_factory` | — | — | ✓ |
| `extract_token_from_context()` | ✓ | (via interceptor) | — | — | — |
| `validate_tenant_access()` | ✓ | (via interceptor) | — | — | — |

`parse_unit` and `make_response` are literally identical across brain, router, and worker. They should live in `core/sdk/` as reusable service helpers.

The auth helpers (`validate_token_for_read`, `validate_tenant_access`, `resolve_tenant_id`) are Brain-specific but will be needed by any service that does per-RPC auth. Consider promoting to `core/authz/` as a shared service-side auth toolkit.

### 3.12 Multi-Inheritance Exception Pattern Doesn't Scale ❌ SELF-CRITIQUE

The proposed pattern in §4.1 (`BrainIngestionError(ContextbrainError, IngestionError)`) has a **diamond inheritance problem**:

```
ContextUnityError
├── ContextbrainError (code="BRAIN_ERROR")
└── IngestionError    (code="INGESTION_ERROR")
    └── BrainIngestionError(ContextbrainError, IngestionError)
        # Which `code` default wins? MRO says ContextbrainError.
        # But we override anyway, so it's noise, not value.
```

The dual inheritance adds complexity without real benefit. The `isinstance()` check (`isinstance(e, IngestionError)`) seems useful but nobody actually does that — the gRPC decorator checks `e.code`, not `isinstance`. The `ErrorRegistry` also maps by code string.

**Better pattern**: Single inheritance from service base, use `code` string prefix for categorization:

```python
class BrainIngestionError(ContextbrainError):
    code = "BRAIN_INGESTION_FAILED"
    message = "Document ingestion failed"
```

The code prefix `BRAIN_` is sufficient for filtering. No diamond, no MRO surprises.

---

## 4. Architecture Recommendations

### 4.1 Service Exception Registry Pattern (REVISED)

Single inheritance from service base. No diamond patterns. Each exception carries:
- `code` — stable string for `ErrorRegistry` + gRPC trailing metadata
- `message` — **safe default** that goes to the client (never leaks internals)
- Constructor `message` param can override the default when extra context is safe
- `details` kwargs — server-side debug context, logged but **never** sent to client

```python
# services/brain/core/exceptions.py
from contextunity.core.exceptions import ContextUnityError, register_error

class ContextbrainError(ContextUnityError):
    """Base exception for contextunity.brain."""
    code = "BRAIN_ERROR"
    message = "Brain service error"

@register_error("BRAIN_EMBEDDING_FAILED")
class EmbeddingError(ContextbrainError):
    code = "BRAIN_EMBEDDING_FAILED"
    message = "Failed to generate embeddings"

@register_error("BRAIN_INGESTION_FAILED")
class BrainIngestionError(ContextbrainError):
    code = "BRAIN_INGESTION_FAILED"
    message = "Document ingestion failed"

@register_error("BRAIN_STORAGE_UNAVAILABLE")
class BrainStorageError(ContextbrainError):
    code = "BRAIN_STORAGE_UNAVAILABLE"
    message = "Brain storage is unavailable"

@register_error("BRAIN_PLUGIN_ERROR")
class BrainPluginError(ContextbrainError):
    code = "BRAIN_PLUGIN_ERROR"
    message = "Ingestion plugin failed"
```

**Usage in service code:**
```python
# Safe — client sees default message "Document ingestion failed"
raise BrainIngestionError(source_type="video", file_path=path)

# Safe — client sees custom message, debug info in details
raise BrainIngestionError(
    message="Document ingestion failed: unsupported format 'xyz'",
    source_type=source_type, chunk_count=len(chunks),
)
```

**Pattern rules:**
1. Service base inherits `ContextUnityError` (single inheritance, no diamonds).
2. Every sub-exception has a stable `code` string with service prefix (`BRAIN_`, `ROUTER_`).
3. Default `message` is safe for client exposure.
4. `@register_error` auto-registers with `ErrorRegistry`.
5. `details` kwargs are debug-only — logged server-side, never in gRPC response.

### 4.2 Move StructData to Core

**Action:** Consolidate `StructData`/`StructDataValue`/`coerce_struct_data` into `core/sdk/types.py`. Router and Brain import from there. Delete the local copies.

### 4.3 Remove Core `interfaces.py`

**Action:** Delete `packages/core/src/contextunity/core/interfaces.py`. If anything imports `BaseTransformer` from core, redirect to `contextunity.router.core.interfaces`.

### 4.4 Missing High-Level Contracts for Inter-Service Typing

**What NOT to do**: Bare `TypeAlias` aliases like `TenantId = str` don't enforce anything — pyright treats them as transparent, so `TenantId` and `str` are interchangeable. This adds noise without value.

**What actually helps**: Typed response contracts for SDK clients and shared payload shapes.

#### 4.4a SDK Response Types (NEW — `core/sdk/responses.py`)

Replace every `-> dict[str, Any]` in SDK clients with typed returns:

```python
# core/sdk/responses.py
class AnonymizeResult(TypedDict):
    anonymized_text: str
    entities_masked: int
    entity_types: list[str]
    session_id: str

class GraphSearchResult(TypedDict):
    nodes: list[dict[str, StructDataValue]]
    edges: list[dict[str, StructDataValue]]

class SecretResult(TypedDict, total=False):
    value: str
    version: int
    tenant_id: str
```

The pattern: **one response TypedDict per SDK method** (or per logical group). Same approach as `SearchResult` which already exists and works well.

#### 4.4b Shared Service Helpers (NEW — `core/sdk/service_helpers.py`)

Deduplicate `parse_unit()` and `make_response()` into core:

```python
# core/sdk/service_helpers.py
def parse_unit(request: Any) -> ContextUnit: ...
def make_response(payload: dict[str, Any], parent_unit: ContextUnit | None = None) -> Any: ...
```

#### 4.4c StructData consolidation

`StructData`/`StructDataValue`/`coerce_struct_data` must live in `core/sdk/types.py` only. Delete copies from router and brain.

#### 4.4d GrpcMetadata type

```python
GrpcMetadata: TypeAlias = list[tuple[str, str]]
```

Used by every SDK client's `_get_metadata()` — currently untyped everywhere.

### 4.5 Zero Error Handling: Sync-Aware Pattern

Zero's synchronous servicer can't use async `@grpc_error_handler`. Options:
1. **Add `@grpc_sync_error_handler`** to `core/grpc_errors.py` — same logic, no `async`/`await`.
2. **Migrate Zero to async** (bigger effort, better long-term).

Recommendation: Option 1 first (minimal disruption), migrate to async later.

### 4.6 Brain Mixin Protocol

```python
# services/brain/core/contracts.py — NEW
from typing import Protocol, runtime_checkable

@runtime_checkable
class BrainServiceHost(Protocol):
    """Protocol for Brain mixin host — declares shared attributes."""
    storage: KnowledgeStoreProtocol
    duckdb: DuckDBStore
    embedder: BaseEmbedder
```

All handler mixins can then declare `self: BrainServiceHost` in their method signatures, or inherit from a common abstract base.

### 4.7 Core Diet — Move Domain Exceptions Back to Services

Core currently has 15+ exception classes. Many are **domain-specific** and violate the principle that core defines infrastructure, not business logic. Audit:

| Exception | Currently | Used By | Recommendation |
|-----------|-----------|---------|----------------|
| `ConfigurationError` | core | everywhere | **keep** — infrastructure |
| `SecurityError` | core | everywhere | **keep** — infrastructure |
| `TamperDetectedError` | core | shield | **keep** — inherits SecurityError |
| `ProviderError` | core | abstract | **keep** — base for StorageError |
| `StorageError` | core | brain, worker | **keep** — infrastructure |
| `DatabaseConnectionError` | core | brain | **keep** — inherits StorageError |
| `RedisConnectionError` | core | discovery | **keep** — infrastructure |
| `PlatformServiceError` | core | SDK clients | **keep** — cross-service calls |
| `ServiceStartupError` | core | CLI | **keep** — infrastructure |
| `RedisNotAvailable` | core | discovery | **keep** — infrastructure |
| `IntentDetectionError` | core | **nobody uses it** | **delete** — unused |
| `RetrievalError` | core | router (1 site) | **move → router** |
| `ConnectorError` | core | workshop (1 site) | **move → workshop** |
| `ModelError` | core | router (shadowed!) | **move → router** (already there as a hierarchy) |
| `IngestionError` | core | brain (1 site) | **move → brain** as `BrainIngestionError` |
| `GraphBuilderError` | core | router (20+ sites), brain (1) | **move → router** |
| `TransformerError` | core | **nobody uses it** | **delete** — unused |
| `LLMExecutionError` | core | router (4 sites) | **move → router** |
| `FederatedToolTimeout` | core | router (2 sites) | **move → router** |

**After diet, core keeps only:**
```
ContextUnityError
├── ConfigurationError
│   ├── RedisNotAvailable
│   └── ServiceStartupError
├── SecurityError
│   └── TamperDetectedError
├── ProviderError
│   └── StorageError
│       ├── DatabaseConnectionError
│       └── RedisConnectionError
└── PlatformServiceError
```

10 classes (from 18). Pure infrastructure. No domain logic.

The gRPC decorator and `ErrorRegistry` don't need the classes in core — they work via `code` string and `ContextUnityError` base class.

### 4.8 Per-Service Exception Registries — Full Design

Each service gets its own `exceptions.py` with a complete sub-hierarchy. The `code` prefix determines gRPC status mapping:

```python
# core/grpc_errors.py — extended prefix-based mapping
def get_grpc_status_code(error: ContextUnityError) -> grpc.StatusCode:
    # 1. Exact code match (existing)
    exact = _CODE_TO_STATUS.get(error.code)
    if exact:
        return exact
    # 2. Prefix match (NEW) — BRAIN_*, ROUTER_*
    prefix = error.code.split("_")[0]
    return _PREFIX_TO_STATUS.get(prefix, grpc.StatusCode.INTERNAL)
```

**Router `exceptions.py`** (absorbs from core):
```python
class ContextrouterError(ContextUnityError):
    code = "ROUTER_ERROR"
    message = "Router service error"

# Moved from core:
class RouterRetrievalError(ContextrouterError):   # was RetrievalError
    code = "ROUTER_RETRIEVAL_ERROR"
    message = "Knowledge retrieval failed"

class RouterGraphBuilderError(ContextrouterError):  # was GraphBuilderError
    code = "ROUTER_GRAPH_BUILDER_ERROR"
    message = "Graph compilation failed"

class RouterLLMError(ContextrouterError):  # was LLMExecutionError
    code = "ROUTER_LLM_ERROR"
    message = "LLM invocation failed"

class RouterPIIError(ContextrouterError):  # was RuntimeError in pii.py
    code = "ROUTER_PII_ERROR"
    message = "Privacy service unavailable"

class RouterStreamError(ContextrouterError):
    code = "ROUTER_STREAM_ERROR"
    message = "Stream execution failed"

class RouterToolTimeout(ContextrouterError):  # was FederatedToolTimeout
    code = "ROUTER_TOOL_TIMEOUT"
    message = "Federated tool execution timed out"

# Router's ModelError sub-hierarchy (already exists, just needs code strings):
class RouterModelError(ContextrouterError):
    code = "ROUTER_MODEL_ERROR"
    message = "Model invocation failed"

class ModelCapabilityError(RouterModelError):
    code = "ROUTER_MODEL_CAPABILITY"
    message = "Model does not support required modalities"

class ModelExhaustedError(RouterModelError):
    code = "ROUTER_MODEL_EXHAUSTED"
    message = "All candidate models failed"

class ModelRateLimitError(RouterModelError):
    code = "ROUTER_MODEL_RATE_LIMIT"
    message = "Model rate limited, retry later"
```

This is a **good idea** because:
1. Each service owns its exception definitions — no coupling to core for domain errors.
2. Messages are user-friendly by default — safe to send to gRPC clients.
3. `code` prefix (`ROUTER_`, `BRAIN_`) enables service identification from error codes alone.
4. `ErrorRegistry` auto-discovers via `@register_error` at import time.
5. Core stays thin — only infrastructure exceptions.

### 4.9 Universal RPC Handler — Eliminate Boilerplate

Every Brain handler has identical boilerplate:
```python
@grpc_error_handler
async def Search(self, request, context):
    unit = parse_unit(request)                      # ← identical
    token = extract_token_from_context(context)      # ← identical
    validate_token_for_read(unit, token, context, ...) # ← identical
    params = SearchPayload(**unit.payload)            # ← only payload type varies
    validate_tenant_access(token, params.tenant_id, context)  # ← identical
    validate_user_access(token, params.user_id, context)      # ← identical
    # ... actual logic
```

**Proposed: `@rpc_handler` decorator** (lives in `core/sdk/service_helpers.py`):

```python
from contextunity.core.sdk.service_helpers import rpc_handler

class KnowledgeHandlersMixin:
    @rpc_handler(
        payload_type=SearchPayload,
        permission="brain:read",
        stream=True,
    )
    async def Search(self, params: SearchPayload, token: ContextToken, unit: ContextUnit, context):
        # Pure business logic — no boilerplate
        query_vec = await self.embedder.embed_async(params.query_text)
        results = await self.storage.hybrid_search(
            query_text=params.query_text,
            query_vec=query_vec,
            tenant_id=params.tenant_id,
        )
        for res in results:
            yield make_response(payload={...}, parent_unit=unit)
```

The decorator handles: parse → auth → validate payload → validate tenant → validate user → call handler → error handling. The handler receives only typed, validated data.

**This is additive** — existing handlers keep working, new handlers adopt gradually.

---

## 5. Pyright Error Summary (Baseline)

| Component | Errors | Primary Categories |
|-----------|--------|--------------------|
| `packages/core` | **0** | — |
| `packages/cli` | **13** | Missing generic args (`dict`, `dict`) |
| `services/router` | **403** | Missing generic args, `Future`, `Queue`, bare `dict`/`list` |
| `services/brain` | **271** | Missing generic args, mixin attribute access, `Any` usage |
| `services/zero` | **0** | — |
| `services/shield` | **0** | — |
| **TOTAL** | **687** | |

---

## 6. Execution Steps (Embedded ToDo)

### Phase 0: Core Diet + Contracts Consolidation
- [ ] **Core exception diet**: Delete `IntentDetectionError`, `TransformerError` (unused). Move `RetrievalError`, `GraphBuilderError`, `LLMExecutionError`, `FederatedToolTimeout`, `ConnectorError`, `ModelError`, `IngestionError` to their respective services.
- [ ] **Update gRPC status mapping** in `core/grpc_errors.py` — add prefix-based fallback so service codes (`ROUTER_*`, `BRAIN_*`) map correctly without hardcoding every code in core.
- [ ] **Create `BaseSDKClient`** in `core/sdk/clients/base.py` — consolidate `__init__` (proto loading, discovery, channel, stub), `_get_metadata()`, `_grpc_unary()`, `_grpc_stream()`, `close()`, `__aenter__`/`__aexit__`. All 5 clients inherit. Absorbs 5x `_ensure_protos()` duplication. Fixes missing gRPC error mapping in Zero/Shield/RouterAsync/Worker clients.
- [ ] **Consolidate `interfaces.py`** — brain and router have identical copies (6 ABCs: `BaseAgent`, `IRead`, `IWrite`, `BaseConnector`, `BaseTransformer`, `BaseProvider`). Merge into `core/sdk/interfaces.py`. Delete both service-local copies.
- [ ] **Move `StructData` + `StrictPayloadModel` to `core/sdk/types.py`** — unify the three `StructData` copies and two `StrictPayloadModel` copies. `StrictPayloadModel` is a contract class (all 28+ payloads inherit from it).
- [ ] **Create `core/sdk/responses.py`** — typed response `TypedDict`s for all SDK client methods.
- [ ] **Create `core/sdk/service_helpers.py`** — deduplicate `parse_unit()`, `make_response()`, `rpc_handler()` decorator.
- [ ] **Add `GrpcMetadata` type alias** to `core/sdk/types.py`.
- [ ] **Audit `core/interfaces.py`** — verify no live imports, then delete if unused.
- [ ] **Add `@grpc_sync_error_handler`** to `core/grpc_errors.py` for Zero.
- [ ] **Re-run pyright on `packages/core`** — must remain at 0 errors.

### Phase 1: Service Exception Registries (single inheritance, no diamonds)
- [ ] **Router `exceptions.py`** — expand `ContextrouterError` with single-inheritance subclasses:
  - `RouterPluginError(ContextrouterError)` code=`ROUTER_PLUGIN_ERROR`
  - `RouterRegistryError(ContextrouterError)` code=`ROUTER_REGISTRY_ERROR`
  - `RouterStreamError(ContextrouterError)` code=`ROUTER_STREAM_ERROR`
  - `RouterLLMError(ContextrouterError)` code=`ROUTER_LLM_ERROR`
  - `RouterPIIError(ContextrouterError)` code=`ROUTER_PII_ERROR` (replaces `RuntimeError` in `cortex/utils/pii.py`)
- [ ] **Brain `exceptions.py`** — expand `ContextbrainError` with:
  - `EmbeddingError(ContextbrainError)` code=`BRAIN_EMBEDDING_FAILED`
  - `BrainIngestionError(ContextbrainError)` code=`BRAIN_INGESTION_FAILED`
  - `BrainStorageError(ContextbrainError)` code=`BRAIN_STORAGE_UNAVAILABLE`
  - `BrainPluginError(ContextbrainError)` code=`BRAIN_PLUGIN_ERROR`
- [ ] **Replace all bare `ValueError`/`RuntimeError`** in router (87 sites) and brain (43 sites) with service-specific exceptions.
- [ ] **Remove duplicate `ModelError`** from `router/modules/models/types.py` — use `core.exceptions.ModelError`.
- [ ] **Shield `exceptions.py`** — create `ContextshieldError` with subclasses for Shield's 17 bare `ValueError` raises.
- [ ] **Register all new exception codes** via `@register_error` decorator.

### Phase 1b: SDK Client Return Types
- [ ] **Update `ZeroClient`** — all 6 methods return typed `TypedDict` instead of `dict[str, Any]`.
- [ ] **Update `ShieldClient`** — all 10 methods return typed responses.
- [ ] **Update `RouterClient`** — `execute_agent`, `execute_node`, `stream_agent` return typed responses.
- [ ] **Update `BrainClient`** — `graph_search` returns `GraphSearchResult`, `upsert` returns `UpsertResult`, etc.
- [ ] **Migrate `_call()` pattern** in ZeroClient/ShieldClient to parse response into typed model.

### Phase 2: Router Type Hardening (403 → 0 errors)
- [ ] **Fix `stream_executors.py`** — add generic args: `asyncio.Queue[dict[str, Any] | None]`, `asyncio.Future[dict[str, Any]]`, typed `PendingRequest`.
- [ ] **Delete `ContextUnit = Any` else-branch** in `router/core/interfaces.py` — `from __future__ import annotations` already makes this unnecessary. Remove all 3 `# type: ignore` lines.
- [ ] **Resolve state duplication** — merge `core/state.py` and `cortex/core_state.py` into one canonical definition.
- [ ] **Sweep all `dict`/`list`/`tuple`** without type args in router. Apply `dict[str, Any]`, `list[str]`, etc.
- [ ] **Re-run pyright on `services/router`** — target 0 errors.

### Phase 3: Brain Type Hardening (271 → 0 errors)
- [ ] **Define `BrainServiceHost` Protocol** — declare `storage`, `duckdb`, `embedder` for mixin resolution.
- [ ] **Fix mixin attribute access errors** — all handler mixins reference the protocol.
- [ ] **Delete `ContextUnit = Any` else-branch** in `brain/core/interfaces.py` — same fix as router.
- [ ] **Tighten `KnowledgeStoreProtocol`** — replace `Any` in `upsert_graph(nodes: list[Any])` with domain models.
- [ ] **Replace local StructData** with `core` import.
- [ ] **Sweep all `dict`/`list`** without type args in brain.
- [ ] **Re-run pyright on `services/brain`** — target 0 errors.

### Phase 4: Zero & CLI Cleanup
- [ ] **Apply `@grpc_sync_error_handler`** to all Zero servicer RPCs — remove 7 manual `try/except Exception` blocks.
- [ ] **Fix CLI 13 errors** — add missing generic args in `tui.py` and `tui_projects.py`.
- [ ] **Re-run pyright on `services/zero`** and `packages/cli` — must remain at 0 errors.

### Phase 5: Verification & Audit
- [ ] **Run `uv run ruff check packages/ services/`** — clean.
- [ ] **Run `uv run ruff format --check packages/ services/`** — clean.
- [ ] **Run `.venv/bin/basedpyright --level error` across all 6 targets** — 0 errors globally.
- [ ] **Audit**: No bare `Exception`, `ValueError`, `RuntimeError`, `PermissionError` raised for platform failures (grep scan).
- [ ] **Audit**: No new `type: ignore` or `pyright: ignore` without inline justification.
- [ ] **Audit**: All exception `code` strings registered in `ErrorRegistry`.
- [ ] **Audit `except Exception` in handlers**: every `except Exception` in `service/handlers/`, `service/servicer.py`, `cortex/compiler/` must re-raise as domain exception or have `# graceful-degrade: <reason>` comment.
- [ ] **Update tests**: `test_exceptions_contract.py` in router, brain, and shield to validate new exception classes.

---

## 7. Boundaries & Invariants

- `ContextUnit` envelope **must remain** the single inter-service payload contract.
- **Core = infrastructure only**. Domain exceptions, domain types, business logic — all in services.
- Core exceptions: `ContextUnityError`, `ConfigurationError`, `SecurityError`, `StorageError`, `PlatformServiceError` (and their direct subclasses).
- Service exceptions: everything domain-specific (`ROUTER_*`, `BRAIN_*`, `SHIELD_*`).
- New `TypedDict`/`TypeAlias` contracts live in explicit boundary modules (`types.py`, `contracts.py`, `schemas.py`).
- SDK client methods **must** return typed responses, not `dict[str, Any]`.
- SDK clients **must** inherit `BaseSDKClient` for consistent error mapping and metadata handling.
- Service helpers (`parse_unit`, `make_response`) **must** be imported from core, not copy-pasted.
- Shared ABCs (`BaseAgent`, `BaseConnector`, etc.) live in `core/sdk/interfaces.py` — not duplicated per service.
- No `ContextUnit = Any` runtime hacks. Use `from __future__ import annotations` + `TYPE_CHECKING`.
- No `Any` without inline comment justifying why stronger typing is not feasible.
- No `type: ignore` without inline justification.
- All exceptions crossing gRPC boundary **must** inherit from `ContextUnityError`.
- `ErrorRegistry` **must** contain all error codes used in production.
- Exception `message` defaults **must** be safe for client exposure.


# ==========================================================================
# FILE: docs/plans/_platform/low_openfang_a2a_bridge.md
# ==========================================================================

# OpenFang A2A Bridge Plugin for ContextRouter

## source

Agent-to-Agent (A2A) integration between OpenFang (Rust-based Agent OS) and ContextRouter (AI Gateway).

## summary

Implement a ContextRouter plugin (`openfang-bridge`) that exposes a lightweight HTTP endpoint within the Router process, allowing OpenFang to delegate cognitive workloads. OpenFang manages all external I/O (Telegram, Slack, webhooks, autonomous tasks); ContextRouter acts as a stateless brain — receives structured A2A envelopes, wraps them in `ContextUnit`, routes through the existing `Dispatcher` graph, and returns results.

**Separation of concerns:**
- OpenFang owns: transport, authentication, session management, messenger connectors, background scheduling.
- ContextRouter owns: LLM orchestration, RAG, tool execution, observability, tenant isolation.
- The bridge owns: protocol translation (OpenFang ↔ ContextUnit), provenance tagging, error mapping.

## architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  OpenFang (Agent OS, Rust)                                      │
│  ┌────────┐ ┌────────┐ ┌──────────┐ ┌────────────────────────┐  │
│  │Telegram│ │ Slack  │ │ Webhooks │ │ Autonomous Scheduler   │  │
│  └───┬────┘ └───┬────┘ └────┬─────┘ └───────────┬────────────┘  │
│      └──────────┴───────────┴───────────────────┘               │
│                        │                                         │
│                HTTP POST (JSON)                                  │
│         ┌──────────────▼──────────────┐                         │
└─────────┤  /v1/openfang/invoke        ├─────────────────────────┘
          └──────────────┬──────────────┘
                         │
┌────────────────────────▼────────────────────────────────────────┐
│  ContextRouter Process                                          │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  openfang-bridge plugin (loaded via plugin.yaml)         │   │
│  │                                                          │   │
│  │  1. Parse OpenFangPayload                                │   │
│  │  2. Wrap in ContextUnit(provenance=["connector:openfang"])│   │
│  │  3. Build LangChain messages from payload                │   │
│  │  4. Call invoke_dispatcher() / stream_dispatcher()       │   │
│  │  5. Map result → OpenFang response format                │   │
│  └────────────────────────┬─────────────────────────────────┘   │
│                           │                                      │
│  ┌────────────────────────▼─────────────────────────────────┐   │
│  │  Dispatcher Graph (LangGraph)                            │   │
│  │  ┌──────────┐  ┌──────────┐  ┌───────────────────────┐  │   │
│  │  │ Classify  │→│ Route    │→│ Tool Execution / LLM  │  │   │
│  │  └──────────┘  └──────────┘  └───────────────────────┘  │   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  Supporting services (via gRPC)                          │   │
│  │  Brain (vector store) · Shield (policy) · Zero (PII)    │   │
│  └──────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────┘
```

### Key architectural constraints

1. **Plugin is process-local.** The bridge runs inside the ContextRouter process using `asyncio.create_task`. No separate container required.
2. **No messenger secrets in Router.** All auth tokens, API keys, and session state remain inside OpenFang's process. The bridge receives pre-authenticated, structured data only.
3. **Stateless bridge.** Conversation state is managed via ContextRouter's Redis-backed checkpointing (keyed by `tenant_id:session_id`). The plugin itself stores nothing.
4. **Standard ContextUnit protocol.** All data flowing through the Dispatcher is wrapped in `ContextUnit`. The `provenance` chain marks origin as `connector:openfang` for observability and policy routing.

## file structure

```
plugins/openfang-bridge/
├── plugin.yaml           # Manifest: name, version, capabilities
├── plugin.py             # Entry point: on_load(ctx), server lifecycle
├── server.py             # FastAPI app with /v1/openfang/* endpoints
├── models.py             # Pydantic request/response schemas
├── bridge.py             # Core logic: payload → ContextUnit → Dispatcher
└── tests/
    ├── __init__.py
    ├── test_models.py    # Schema validation tests
    ├── test_bridge.py    # Unit tests for ContextUnit wrapping
    └── test_server.py    # Integration tests (TestClient)
```

## plugin manifest (`plugin.yaml`)

```yaml
name: openfang-bridge
version: 1.0.0
description: "Agent-to-Agent bridge between OpenFang Agent OS and ContextRouter Dispatcher."
author: ContextUnity
requires:
  contextrouter: ">=0.9.0"
capabilities:
  - connectors
  - tools
entry_point: plugin.py
enabled: true
```

**Manifest validation rules** (enforced by `PluginManifest` in `contextrouter.core.plugins`):
- `name`: lowercase alphanumeric + dashes, matches `^[a-z0-9][a-z0-9._-]*$`
- `version`: semver `^\d+\.\d+\.\d+`
- `entry_point`: must be `.py`, no path traversal (`..`, `/`, `\`)
- `capabilities`: enum subset of `tools | graphs | connectors | providers | transformers`

## implementation details

### `models.py` — Request/Response schemas

```python
"""Pydantic models for OpenFang ↔ Bridge communication."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class OpenFangRequest(BaseModel):
    """Inbound request from OpenFang Agent OS.

    Maps to the minimal A2A invoke contract:
    - session_id: OpenFang's conversation/session identifier
    - tenant_id: ContextUnity tenant for multi-tenant isolation
    - message: User-facing text content
    - platform: Origin messenger (telegram, slack, webhook, autonomous)
    - metadata: Arbitrary KV pairs (user_id, language, attachments, etc.)
    """

    session_id: str = Field(..., min_length=1, max_length=256)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=32_000)
    platform: str = Field(default="openfang")
    metadata: dict[str, Any] = Field(default_factory=dict)
    # Optional: streaming mode (future — SSE/WebSocket)
    stream: bool = Field(default=False)


class OpenFangResponse(BaseModel):
    """Response returned to OpenFang Agent OS."""

    status: str = "success"
    trace_id: str
    output: str  # Final text response from Dispatcher
    metadata: dict[str, Any] = Field(default_factory=dict)


class OpenFangError(BaseModel):
    """Error response returned on failure."""

    status: str = "error"
    error: str
    error_code: str = "INTERNAL_ERROR"
    trace_id: str | None = None
```

### `bridge.py` — Core orchestration logic

```python
"""Core bridge logic: OpenFang payload → ContextUnit → Dispatcher → response."""

from __future__ import annotations

from typing import Any

from contextunity.core import get_contextunit_logger
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.router.cortex.runners.dispatcher import invoke_dispatcher

from .models import OpenFangRequest, OpenFangResponse

logger = get_contextunit_logger(__name__)


async def handle_invoke(request: OpenFangRequest) -> OpenFangResponse:
    """Process an OpenFang A2A invoke request.

    Steps:
    1. Create ContextUnit with provenance marker
    2. Convert message to LangChain message format
    3. Delegate to Dispatcher graph via standard runner
    4. Extract final AI message from graph state
    5. Return structured response
    """
    # 1. Create ContextUnit for protocol compliance and tracing
    unit = ContextUnit(
        payload={
            "message": request.message,
            "session_id": request.session_id,
            "platform": request.platform,
        },
        provenance=["connector:openfang"],
    )

    trace_id = str(unit.trace_id)
    logger.info(
        "OpenFang invoke: tenant=%s session=%s trace=%s platform=%s",
        request.tenant_id,
        request.session_id,
        trace_id,
        request.platform,
    )

    # 2. Build LangChain messages
    messages = [{"role": "user", "content": request.message}]

    # 3. Merge metadata, inject openfang-specific fields
    metadata = {
        **request.metadata,
        "openfang_trace": trace_id,
        "connector": "openfang",
        "platform": request.platform,
    }

    # 4. Invoke the existing Dispatcher graph
    result = await invoke_dispatcher(
        messages=messages,
        tenant_id=request.tenant_id,
        session_id=request.session_id,
        platform=request.platform,
        metadata=metadata,
        trace_id=trace_id,
    )

    # 5. Extract final response text
    output_text = _extract_response_text(result)

    return OpenFangResponse(
        trace_id=trace_id,
        output=output_text,
        metadata={"graph_iterations": result.get("iteration", 0)},
    )


def _extract_response_text(result: dict[str, Any]) -> str:
    """Extract the final AI message text from Dispatcher graph state.

    The Dispatcher graph returns state with a 'messages' list.
    The last AI message contains the final response.
    """
    messages = result.get("messages", [])
    if not messages:
        return ""

    last_msg = messages[-1]

    # LangChain BaseMessage
    if hasattr(last_msg, "content"):
        return str(last_msg.content)

    # Dict format
    if isinstance(last_msg, dict):
        return last_msg.get("content", "")

    return str(last_msg)
```

### `server.py` — FastAPI endpoint

```python
"""Lightweight HTTP server for OpenFang A2A bridge.

Runs inside the ContextRouter process as an async background task.
Default bind: 127.0.0.1:8999 (localhost only — OpenFang connects locally
or via an SSH tunnel / internal network).
"""

from __future__ import annotations

import os

from contextunity.core import get_contextunit_logger
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from .bridge import handle_invoke
from .models import OpenFangError, OpenFangRequest

logger = get_contextunit_logger(__name__)

app = FastAPI(
    title="OpenFang Bridge",
    description="A2A bridge endpoint for OpenFang → ContextRouter Dispatcher",
    version="1.0.0",
    docs_url="/v1/openfang/docs",
    redoc_url=None,
)


@app.post("/v1/openfang/invoke", response_model=None)
async def invoke(request: OpenFangRequest):
    """Handle an invoke request from OpenFang.

    Translates the payload into a ContextUnit, runs it through the
    Dispatcher graph, and returns the final AI response.
    """
    try:
        response = await handle_invoke(request)
        return response.model_dump()
    except Exception as e:
        logger.exception("OpenFang invoke failed: %s", e)
        error = OpenFangError(
            error="Internal dispatcher error",
            error_code="DISPATCHER_ERROR",
        )
        raise HTTPException(status_code=500, detail=error.model_dump()) from e


@app.get("/v1/openfang/health")
async def health():
    """Health check endpoint for OpenFang connectivity verification."""
    return {"status": "ok", "plugin": "openfang-bridge", "version": "1.0.0"}


def get_bind_host() -> str:
    """Resolve bind host from environment."""
    return os.environ.get("OPENFANG_BRIDGE_HOST", "127.0.0.1")


def get_bind_port() -> int:
    """Resolve bind port from environment."""
    return int(os.environ.get("OPENFANG_BRIDGE_PORT", "8999"))
```

### `plugin.py` — Entry point

```python
"""OpenFang Bridge plugin entry point.

Loaded by ContextRouter's plugin scanner when the plugin directory
is discovered under a configured plugins path.

Lifecycle:
1. ContextRouter scans plugin dirs → finds plugin.yaml
2. Parses manifest → validates capabilities (connectors, tools)
3. Imports this module → calls on_load(ctx: PluginContext)
4. on_load registers the connector marker and starts the HTTP server
"""

from __future__ import annotations

import asyncio

from contextunity.core import get_contextunit_logger
from contextunity.router.core.plugins import PluginContext

logger = get_contextunit_logger(__name__)


def on_load(ctx: PluginContext) -> None:
    """Standard ContextUnity plugin entry point.

    Args:
        ctx: Capability-gated plugin context. Provides access to
             register_connector, register_tool, etc.
    """
    logger.info("Loading plugin: %s v%s", ctx.name, ctx.version)

    # Register connector marker in the global registry
    # This makes the connector discoverable via ComponentFactory
    class OpenFangConnector:
        """Marker connector for OpenFang A2A bridge.

        The actual HTTP endpoint runs as a background task.
        This class exists for registry introspection and plugin summary.
        """

        name = "openfang"

        def test_connection(self) -> bool:
            return True

    ctx.register_connector("openfang", OpenFangConnector)

    # Start the HTTP server as a background task
    _start_bridge_server()

    logger.info(
        "OpenFang Bridge loaded: %s",
        ctx.summary(),
    )


def _start_bridge_server() -> None:
    """Launch the FastAPI server as an asyncio background task.

    The server runs inside the existing ContextRouter event loop.
    It binds to localhost by default (configurable via env).
    """
    import uvicorn

    from .server import app, get_bind_host, get_bind_port

    host = get_bind_host()
    port = get_bind_port()

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="info",
        access_log=False,  # Reduce noise in Router logs
    )
    server = uvicorn.Server(config)

    # Schedule the server in the running event loop
    loop = asyncio.get_event_loop()
    loop.create_task(server.serve())

    logger.info("OpenFang Bridge HTTP endpoint starting on %s:%d", host, port)
```

## configuration

The plugin requires no new entries in `SharedConfig` or `SharedSecurityConfig` — it is self-contained. Configuration is via environment variables (read in `server.py`):

| Variable | Default | Description |
|---|---|---|
| `OPENFANG_BRIDGE_HOST` | `127.0.0.1` | Bind address for the HTTP endpoint |
| `OPENFANG_BRIDGE_PORT` | `8999` | Bind port for the HTTP endpoint |

To enable the plugin, add the plugin directory to `settings.toml`:

```toml
[plugins]
paths = [
    "./plugins",
]
```

Or place the `openfang-bridge/` directory under an existing configured plugins path.

## security considerations

1. **No API keys in Router.** Messenger tokens, OAuth credentials, and external API keys remain exclusively in the OpenFang process. The bridge never sees them.
2. **Localhost binding.** Default bind is `127.0.0.1` — the endpoint is not exposed externally. For remote OpenFang instances, use SSH tunnels or internal VPN.
3. **ContextToken passthrough.** If OpenFang holds a signed `ContextToken`, it can pass it via the `metadata.access_token` field. The bridge will forward it to `invoke_dispatcher(access_token=...)` for permission enforcement.
4. **Provenance chain.** Every request is tagged with `provenance=["connector:openfang"]`, providing an audit trail in Langfuse/Brain traces.
5. **No new attack surface on gRPC.** The bridge uses the internal Python runner API (`invoke_dispatcher`), not the gRPC interface. The gRPC interceptor (`RouterPermissionInterceptor`) is not bypassed — it simply isn't involved for internal calls. If external gRPC access is needed in the future, OpenFang should use the standard `ExecuteDispatcher` RPC with a signed token.

## integration testing plan

### Phase 1: Unit tests (no external services)

```python
# tests/test_models.py
def test_valid_request():
    req = OpenFangRequest(
        session_id="sess-001",
        tenant_id="acme",
        message="What is the weather today?",
        platform="telegram",
    )
    assert req.session_id == "sess-001"

def test_request_validation():
    with pytest.raises(ValidationError):
        OpenFangRequest(session_id="", message="")  # min_length=1
```

```python
# tests/test_bridge.py
async def test_contextunit_provenance():
    """Verify ContextUnit is created with correct provenance."""
    from contextunity.core.sdk.contextunit import ContextUnit

    unit = ContextUnit(
        payload={"message": "test"},
        provenance=["connector:openfang"],
    )
    assert "connector:openfang" in unit.provenance
    assert unit.unit_id is not None
    assert unit.trace_id is not None
```

### Phase 2: Integration tests (with mock Dispatcher)

```python
# tests/test_server.py
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from plugins.openfang_bridge.server import app

client = TestClient(app)

def test_health_endpoint():
    resp = client.get("/v1/openfang/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

@patch("plugins.openfang_bridge.bridge.invoke_dispatcher", new_callable=AsyncMock)
def test_invoke_endpoint(mock_dispatcher):
    mock_dispatcher.return_value = {
        "messages": [{"role": "assistant", "content": "It is sunny."}],
        "iteration": 1,
    }
    resp = client.post("/v1/openfang/invoke", json={
        "session_id": "test-001",
        "tenant_id": "default",
        "message": "What is the weather?",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert "sunny" in data["output"]
    assert data["trace_id"]

    # Verify Dispatcher was called with correct args
    mock_dispatcher.assert_called_once()
    call_kwargs = mock_dispatcher.call_args.kwargs
    assert call_kwargs["tenant_id"] == "default"
    assert call_kwargs["session_id"] == "test-001"
```

### Phase 3: End-to-end (with running ContextRouter)

1. **Start ContextRouter** with plugins path pointing to `openfang-bridge`:
   ```bash
   export OPENFANG_BRIDGE_PORT=8999
   ./infrastructure/scripts/start_contextunity_services.sh services
   ```

2. **Verify plugin loaded** — check Router logs for:
   ```
   [Plugin:openfang-bridge] Registered connector: openfang
   OpenFang Bridge HTTP endpoint starting on 127.0.0.1:8999
   ```

3. **Simulate OpenFang A2A call:**
   ```bash
   curl -X POST http://127.0.0.1:8999/v1/openfang/invoke \
        -H "Content-Type: application/json" \
        -d '{
              "session_id": "test-session-001",
              "tenant_id": "default",
              "message": "Summarize the latest product updates.",
              "platform": "telegram",
              "metadata": {"user_id": "u-42", "language": "en"}
            }'
   ```

4. **Validate response:**
   ```json
   {
     "status": "success",
     "trace_id": "a1b2c3d4...",
     "output": "Here are the latest product updates...",
     "metadata": {"graph_iterations": 2}
   }
   ```

5. **Verify observability:** Check Langfuse traces for `connector:openfang` provenance and `platform=telegram` metadata.

## dependencies

The plugin requires `fastapi` and `uvicorn` at runtime. These should be added as optional dependencies in `contextunity.router`'s `pyproject.toml`:

```toml
[project.optional-dependencies]
openfang = ["fastapi>=0.115.0", "uvicorn>=0.34.0"]
```

Or installed separately in the Router's virtualenv.

## implementation milestones

1. ⬜ Create `plugins/openfang-bridge/` directory structure
2. ⬜ Write `plugin.yaml` manifest
3. ⬜ Implement `models.py` (request/response schemas)
4. ⬜ Implement `bridge.py` (ContextUnit wrapping + Dispatcher invocation)
5. ⬜ Implement `server.py` (FastAPI endpoints)
6. ⬜ Implement `plugin.py` (entry point + server lifecycle)
7. ⬜ Unit tests for models and bridge logic
8. ⬜ Integration tests with mock Dispatcher
9. ⬜ End-to-end test with running Router
10. ⬜ Add streaming support (SSE for `stream_dispatcher`)
11. ⬜ Add ContextToken forwarding from OpenFang metadata
12. ⬜ Add rate limiting / request validation middleware
13. ⬜ Documentation in contextrouter-fulldoc.md

## done criteria

- Plugin loads successfully when Router starts with the plugins path configured
- Health endpoint returns `200 OK`
- Invoke endpoint correctly wraps payload in ContextUnit and returns Dispatcher output
- `provenance=["connector:openfang"]` is visible in Langfuse traces
- All tests pass (`pytest plugins/openfang-bridge/tests/`)
- No messenger secrets or external API keys exist within the Router process


# ==========================================================================
# FILE: docs/plans/_platform/mid_deployment_orchestration.md
# ==========================================================================

# Deployment Orchestration & Auto-Registration

> **Status**: PLAN
> **Created**: 2026-02-16
> **Updated**: 2026-04-01
> **Scope**: Infrastructure — all services (Brain, Router, Worker, View, Commerce)
> **Depends on**: `infra/mid_graceful_shutdown_systemd.md`

---

## 1. Auto-Registration of Backend Services (Redis)

ContextUnity relies on **Redis-based service discovery** for internal load balancing across stateless components to avoid hardcoding VM IPs.

- **ServiceInfo**: Contains `service` name, `instance` ID, and `endpoint` (IP:Port).
- **Graceful degradation**: If `redis` is unavailable during startup, services fallback to environment variable definitions, though this is heavily discouraged for production.
- **Project Auto-Connection**: Sub-projects (Project A, Project B) utilize the internal SDK to locate services dynamically by querying Redis.

*Notice*: The **ContextWorker** does NOT participate in custom Redis capability advertisement or tool discovery registries. 

---

## 2. Stateless Temporal Operations (ContextWorker)

ContextWorker acts as a **dumb thin execution node**.
- **No Custom Registry**: The Router does not "search" Redis to see which worker supports what features.
- **Queue-Based Routing**: The Router serves as the origin edge and issues commands natively: `temporal_client.execute_workflow("ExtractionTask", task_queue="harvesting")`. Temporal's underlying architecture inherently provisions and routes tasks to whichever `ContextWorker` is active and polling that particular task queue.
- **Tool Ownership**: All sophisticated custom agent *Tools* and *Plugins* reside fully within the **Router's** domain. The Worker is oblivious to agent architecture; it merely computes opaque functions reliably.

---

## 3. Parallel Instances & Load Balancing

For heavy-lifting nodes like Brain and Router, components scale horizontally naturally.

### Load Balancing Strategies
- **Client-Side Round-Robin**: For direct operations, the ContextCore SDK implements gRPC client-side load balancing by dynamically constructing the channel target list from Redis discovery results.

### Instance Naming Convention
Services run with an environment variable instance name: `SERVICE_INSTANCE_NAME=<purpose>-<ordinal>`.
Examples:
- `brain-production-0`
- `router-production-1`
- `worker-harvest-0` (purely for observability semantics)

---

## 4. State Persistence (Survive Restarts)

ContextUnity architectures expect frequent `systemd` reloading. All logic must be strictly crash-only.
- **Workflow State**: Handled robustly by PostgreSQL (via Temporal Server DB).
- **Knowledge Graph**: Safely stored in PostgreSQL (ContextBrain).
- **Agent Session Context & LRU Prompt Cache**: Exclusively stored in Redis keys (`contextunity:sessions:` and `contextunity:cache:`).


# ==========================================================================
# FILE: docs/plans/_platform/mid_ecosystem_integration_tests.md
# ==========================================================================

# Ecosystem Integration and E2E Testing

> **Status**: PLANNED (Extracted from Core Backlog)
> **Updated**: 2026-04-02
> **Scope**: Root Monorepo, ContextRouter, ContextBrain, ContextWorker

---

## 1. The ContextUnit Paradigm Test Debt

With the massive structural refactoring into the unified `ContextUnit` protocol and capability-based tokens (`ContextToken`), unit tests alone are insufficient. While individual components correctly implement token validation and protobuf serialization, we lack comprehensive end-to-end verification that the system survives across inter-process gRPC boundaries and dynamic manifest federation.

## 2. Testing Matrices

### 2.1 Router ↔ Brain Integration
**Objective**: Guarantee that Router agents read, write, and trace effectively while preserving identity isolation.
**Test Cases**:
1. `test_rag_pipeline_brain_sync`: Trigger a Router Dispatcher event that executes a Vector Search against the Brain node over an active channel. Validate that the token's permissions are accepted by `BrainPermissionInterceptor` and the RAG response builds correctly.
2. `test_episodic_memory_write`: Test that the Dispatcher successfully extracts facts from a conversation and commits them to the `AddEpisode` Brain RPC, ensuring the `user_namespace` identity propagates.

### 2.2 Worker ↔ Brain Integration
**Objective**: Ensure thin Temporal clients can write artifacts to Brain securely.
**Test Cases**:
1. `test_temporal_worker_brain_write`: Run a local Temporal orchestrator that kicks off a ContextWorker activity. Have the activity authenticate via its Root Token and store a result trace into ContextBrain seamlessly.

### 2.3 Local E2E Sandbox (The "Pink Pony" Test)
**Objective**: Validate the full stack (Project SDK -> Router -> Brain -> Worker(Harvester)) without external side effects.
**Implementation**:
1. A specialized `pytest` fixture that spins up in-memory instances (or isolated Testcontainers for Postgres/Redis) of Router, Brain, and Worker.
2. The exact project manifest for `Pink Pony News` is compiled and registered via `bootstrap_standalone`.
3. A mock incoming webhook mimics a user message requesting a news digest.
4. The test asserts that:
   - The Dispatcher invokes the right tool.
   - Provenance tracking correctly logs the operation.
   - The trace appears in ContextBrain.

## 3. Implementation Steps

- [ ] Combine local standalone servers into a robust `pytest` local testing environment (`tests/integration/conftest.py`).
- [ ] Implement the Router-Brain integration cases.
- [ ] Implement the Worker-Brain activity test case.
- [ ] Design and map out the Pink Pony full E2E traversal.
- [ ] Verify that provenance tracking creates a comprehensive, unbroken chain of events for all integration paths.


# ==========================================================================
# FILE: docs/plans/_platform/mid_git_culture.md
# ==========================================================================

# Git History Review & Interaction Culture

**Initiative**: Infrastructure & Operations (`_infra`)
**Priority**: Mid  
**Status**: 📋 Planning  

## 1. Context & Goal
The ContextUnity `main` branch has accumulated unstructured history (the "broken windows" effect). Commits often bundle unrelated changes, lack semantic meaning, or are collapsed into monolithic squashes. Given the strict architectural boundaries of ContextUnity (`ContextRouter`, `ContextBrain`, `ContextCore`), a messy Git history makes tracing bugs across gRPC boundaries and reverting failed platform updates unnecessarily risky.

**Rationale & Impact (MANDATORY)**: WHY are we doing this?
- **Impact**: This drastically reduces cognitive load when investigating systemic bugs (`git bisect` becomes actually useful). Reverts become safe, surgical operations rather than "pray it doesn't break dependencies" gambles.
- **Rationale**: Setting automated tooling (`commitlint`) and teaching AI Agents a strict checklist eliminates human/agent error, forcing compliance with architecture over speed. This pays off immediately in technical debt reduction.

## 2. Boundaries & Invariants
- Modifies `.pre-commit-config.yaml` affecting all developers.
- Modifies `AGENTS.md` to enforce behavior on LLMs.
- Introduces new `.agents/skills/git_hygiene/SKILL.md` that must align with the global rule of "NEVER COMMIT WITHOUT APPROVAL".

## 3. The New Culture: Core Principles
### 1. Enforce Semantic Commits (Conventional Commits)
Every commit must declare its intent and domain.
**Format**: `<type>(<scope>): <description>`

### 2. Atomic Commits
One commit = one logical change. Do not bundle a CI path fix with a domain logic update.

### 3. Boundary Traceability
Changes to `packages/core` (ContextUnit protocols, gRPC schemas) must NEVER be in the same commit as a downstream refactoring in `services/router` or `projects/`. This guarantees that platform evolution is isolated from consumer adaptation.

## 4. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Pre-commit Enforcement**
  - *Action*: Add `commitlint` (or equivalent) to `.pre-commit-config.yaml`. Provide a basic config allowing standard semantic types (`feat`, `fix`, `docs`, `chore`, `ci`).
  - *Rationale*: Automated gating prevents any poorly named commits from entering the local git graph, completely shutting down the "I'll just squash it later" antipattern.
- [ ] **Phase 2: Agent Protocol Updates**
  - *Action*: Update `AGENTS.md` and create `.agents/skills/git_hygiene/SKILL.md`.
  - *Rationale*: AI Agents write a significant portion of ContextUnity code. If they natively understand atomic grouping (e.g., separating doc updates from core patches), the PR review process accelerates massively.
- [ ] **Phase 3: Repository Settings & Audit**
  - *Action*: Ensure repository rules enforce linear history. Instruct the user to audit the last 50 commits for retrospective learning.
  - *Rationale*: Ensures the server rejects anything that bypassed local hooks.

## 5. User Review Required
> [!IMPORTANT]
> Summarize any high-risk changes or boundary crossings here.
> Please review this plan, particularly the scope of `.pre-commit-config.yaml` changes. Shall we enforce strict conventional commits locally right now?


# ==========================================================================
# FILE: docs/plans/_platform/mid_graceful_degradation.md
# ==========================================================================

# Graceful Degradation: In-Process Mesh

> Created: 2026-04-13
> Priority: HIGH
> Status: PLANNED
> Supersedes: [`local_execution_mode.md`](./local_execution_mode.md), [`mid_sqlite_vec_local_dev.md`](./mid_sqlite_vec_local_dev.md), [`unified_cli.md`](./unified_cli.md)
> Related: [Flat Memory Architecture](../brain/high_flat_memory_architecture.md), [Graph Compiler](../router/high_graph_compiler.md), [Shield Vault & Encryption](../shield/high_secrets_vault_and_encryption.md)

---

## 1. Problem

ContextUnity's production topology requires **8+ services** across **7+ LXC containers**: PostgreSQL, Redis, Temporal, Brain, Router, Worker, Shield, Zero, View. This creates three real pain points:

1. **Onboarding friction**: A new developer or AI agent (Codex, Claude Code, Cursor) cannot start working without provisioning the full stack.
2. **Dev-agent memory gap**: Development agents need persistent cross-session memory (architecture decisions, lessons, TODOs) but MemPalace (ChromaDB) is disconnected from the Brain ecosystem — no Q-values, no lifecycle states, no spatial scoping.
3. **Distribution complexity**: Shipping a ContextUnity-powered agent as a product requires the user to install PostgreSQL, Redis, Temporal — making adoption impractical.

## 2. Concept: Градієнтне Спрощення

**Graceful Degradation** means a single ContextUnity process can run at any point on the complexity gradient:

```
 ← simpler                                                      complex →

 ┌──────────────┐    ┌────────────────┐    ┌──────────────────────────────┐
 │   CU Nano    │    │  CU Local Dev  │    │     CU Production Mesh       │
 │              │    │                │    │                              │
 │  Single bin  │    │  contextunity  │    │  Brain   Router  Worker      │
 │  SQLite-vec  │    │  up --local    │    │  Shield  Zero   View         │
 │  No gRPC     │    │  SQLite→PG     │    │  PostgreSQL Redis Temporal   │
 │  No Redis    │    │  In-process    │    │  gRPC mesh, Shield FLE       │
 │  No Shield   │    │  Dict registry │    │  Tailscale, systemd, Ansible │
 │              │    │  asyncio.Queue │    │                              │
 │  MCP server  │    │  MCP server    │    │  View MCP (admin)            │
 │  for agents  │    │  + Brain gRPC  │    │  Brain gRPC (full)           │
 └──────┬───────┘    └───────┬────────┘    └──────────────┬───────────────┘
        │                    │                            │
        └────────────────────┴────────────────────────────┘
                   Same Python packages
                   Same manifest format
                   Same MCP tool interface
```

**Ключовий інваріант**: код бізнес-логіки (графи, маніфести, tools) не змінюється між режимами. Змінюється тільки інфраструктурний бекенд.

## 3. Architecture

### 3.1 Storage Backend Abstraction

```python
# packages/core/src/contextunity/core/storage/backend.py
class StorageBackend(Protocol):
    """Pluggable storage for Brain data (vectors, facts, experiences, blackboard)."""

    async def upsert_knowledge(self, tenant_id: str, nodes: list[KnowledgeNode]) -> list[str]: ...
    async def search_knowledge(self, tenant_id: str, query_vec: list[float], limit: int) -> list[SearchResult]: ...
    async def write_fact(self, tenant_id: str, user_id: str, key: str, value: str, **kwargs) -> str: ...
    async def query_facts(self, tenant_id: str, user_id: str) -> list[Fact]: ...
    async def record_experience(self, tenant_id: str, experience: Experience) -> str: ...
    async def query_experiences(self, tenant_id: str, filters: ExperienceFilter) -> list[Experience]: ...
    async def write_blackboard(self, tenant_id: str, record: BlackboardRecord) -> str: ...
    async def read_blackboard(self, tenant_id: str, ids: list[str]) -> list[BlackboardRecord]: ...


def create_storage_backend(mode: str, **kwargs) -> StorageBackend:
    match mode:
        case "postgres":
            return PostgresBackend(dsn=kwargs["dsn"])        # Production
        case "sqlite":
            return SqliteVecBackend(path=kwargs["path"])      # Local dev
        case "memory":
            return InMemoryBackend()                          # Tests / Nano
        case _:
            raise ValueError(f"Unknown storage mode: {mode}")
```

### 3.2 Service Registry Abstraction

```python
# packages/core/src/contextunity/core/registry/backend.py
class ServiceRegistry(Protocol):
    """Service discovery: find where Brain/Shield/Worker live."""

    async def register(self, service: str, endpoint: str) -> None: ...
    async def resolve(self, service: str) -> str | None: ...
    async def health_check(self, service: str) -> bool: ...


class RedisRegistry(ServiceRegistry):
    """Production: Redis hash + Tailscale DNS."""
    ...

class InProcessRegistry(ServiceRegistry):
    """Local: dict in memory. All services share the process."""
    _services: dict[str, Any] = {}

    async def resolve(self, service: str) -> str | None:
        return self._services.get(service)  # Direct object reference, no gRPC
```

### 3.3 Worker Abstraction

```python
# packages/core/src/contextunity/core/worker/backend.py
class WorkerBackend(Protocol):
    """Task execution: schedule, run, observe."""

    async def submit(self, workflow_id: str, args: dict) -> str: ...
    async def get_status(self, run_id: str) -> WorkflowStatus: ...
    async def schedule(self, workflow_id: str, cron: str) -> str: ...


class TemporalWorkerBackend(WorkerBackend):
    """Production: Temporal Cloud / self-hosted."""
    ...

class AsyncioWorkerBackend(WorkerBackend):
    """Local: asyncio.Queue + asyncio.Task. No Temporal needed."""
    _queue: asyncio.Queue
    _results: dict[str, WorkflowStatus]

    async def submit(self, workflow_id: str, args: dict) -> str:
        run_id = str(uuid4())
        await self._queue.put((run_id, workflow_id, args))
        return run_id
```

### 3.4 Local Supervisor (`contextunity up --local`)

**One process, one port.** Internal services (Brain, Worker, Shield) are Python objects in Router's process — no gRPC between them. Only Router exposes gRPC `:50050` for external project connections.

```
┌─────────────────────────────────────────────────────┐
│  contextunity up --local  (ONE process)             │
│                                                     │
│  ┌──────────┐  Python  ┌─────────┐  Python  ┌─────┐│
│  │  Brain    │◄────────►│ Router  │◄────────►│Work ││
│  │ (SQLite)  │ direct   │         │ direct   │(Q)  ││
│  └──────────┘          │         │          └─────┘│
│                        │         │                  │
│  ┌──────────┐  Python  │         │                  │
│  │  Shield   │◄────────►│         │                  │
│  │ (HmacBack)│ direct   │         │                  │
│  └──────────┘          └────┬────┘                  │
│                             │ gRPC :50050            │
│                             │ (ONE port, external)   │
└─────────────────────────────┼───────────────────────┘
                              │
               Project A ─────┘───── Project B
               (separate process)    (separate process)
               register_and_start()  register_and_start()
```

**Key principles**:
- For projects → **no difference** between local and production. Same gRPC, same manifest, same `register_and_start()` flow.
- For internal services → **no gRPC overhead**. Brain, Worker, Shield are Python objects. Router calls `self.brain.store(...)` directly, no protobuf serialization.
- Manifest says `shield: { enabled: true }` → Router uses `HmacBackend` in-process. No separate Shield process. Token validation works, just with HMAC instead of Ed25519.

```python
# packages/cli/src/contextunity/cli/supervisor.py
class LocalSupervisor:
    """One process, one port.

    Internal: Brain, Worker, Shield are Python objects (no gRPC).
    External: Router gRPC on :50050 for project connections.
    """

    def __init__(self, config: LocalConfig):
        self.config = config

    async def start(self):
        local_secret = derive_local_secret()

        # ── Internal services (in-process, no gRPC ports) ──────────
        self.brain = BrainService(
            storage=SqliteVecBackend(path=self.config.db_path),
        )
        await self.brain.initialize()

        self.shield = HmacBackend(secret=local_secret)

        self.worker = AsyncioWorkerBackend()

        # ── Router (the ONLY gRPC server) ──────────────────────────
        self.router = RouterService(
            brain=self.brain,       # direct Python, not BrainGrpcClient
            shield=self.shield,     # direct Python, not ShieldGrpcClient
            worker=self.worker,     # direct Python, not TemporalClient
        )

        self.grpc_server = grpc.aio.server()
        router_pb2_grpc.add_RouterServiceServicer_to_server(
            self.router, self.grpc_server,
        )
        self.grpc_server.add_insecure_port(f"[::]:{self.config.router_port}")
        await self.grpc_server.start()

        logger.info(
            "Local supervisor ready: Router=:%d, Storage=SQLite, "
            "Brain=in-process, Worker=asyncio, Shield=HMAC",
            self.config.router_port,
        )

    async def stop(self):
        await self.grpc_server.stop(grace=5)
        await self.brain.close()
```

#### Usage Scenarios

**Scenario 1: Project development (Django/FastAPI)**

```bash
# Terminal 1 — platform
contextunity up --local
# ✅ Brain    ready (SQLite-vec, in-process)
# ✅ Shield   ready (HMAC, in-process)
# ✅ Worker   ready (asyncio, in-process)
# ✅ Router   ready (gRPC :50050)
# ⏳ Waiting for project connections...

# Terminal 2 — project
cd ~/Projects/cu-projects/nszu
python manage.py runserver
# → register_and_start() → gRPC RegisterManifest to localhost:50050
# Connected: nszu (template: sql_analytics, 1 federated tool)
```

**Scenario 2: Multiple projects simultaneously**

```bash
# Terminal 1: platform
contextunity up --local

# Terminal 2: project A
cd ~/Projects/cu-projects/nszu && python manage.py runserver      # :8000

# Terminal 3: project B
cd ~/Projects/cu-projects/traverse && python manage.py runserver  # :8001

# Both connected to same Router :50050, isolated by tenant_id
```

**Scenario 3: Quick start (platform + manifests in one command)**

```bash
contextunity run \
    ~/Projects/cu-projects/nszu/contextunity.project.yaml \
    ~/Projects/cu-projects/traverse/contextunity.project.yaml

# ✅ Platform started (one process)
# ✅ Registered: nszu (sql_analytics)
# ✅ Registered: traverse (commerce)
# ⏳ Graphs loaded, waiting for requests...
```

**Scenario 4: MCP server only (no Router, no projects)**

```bash
# In Cursor/Claude mcp.json:
{ "command": "contextunity", "args": ["mcp", "--stdio"] }

# Starts Brain (SQLite) in-process. No Router, no gRPC.
# Tools: remember, recall, kg_*, diary_*, ingest_*
```

**Scenario 5: Interactive REPL**

```bash
# With manifest: start platform + graph, open chat REPL
contextunity run my_agent/contextunity.project.yaml --interactive
# ✅ Platform started
# ✅ Agent graph loaded (template: sql_analytics)
# > Type your query: _

# Without manifest: platform + default graph (meta-planner creates agents per query)
contextunity run --interactive
# ✅ Platform started
# ✅ Using default graph (Brain knowledge + dynamic tool routing)
# > What do we know about Shield architecture?
# → Brain recall → LLM → answer
```

> **Future**: `--interactive` without manifest uses a default graph compiled by the
> [Graph Compiler](../router/high_graph_compiler.md). This connects to
> [Autonomous Graph Generation](../router/high_autonomous_graph_generation.md) Phase 7—
> where a meta-planner dynamically composes sub-agents per task.
> For MVP, `--interactive` requires a manifest.

#### Command Comparison

| Command | What starts | gRPC port | Internal services | For whom |
|:--------|:-----------|:----------|:-----------------|:---------|
| `contextunity mcp --stdio` | Brain only | None | Brain in-process | Dev agents (Cursor, Claude) |
| `contextunity up --local` | Full platform | :50050 | All in-process | Project development |
| `contextunity run <manifest...>` | `up --local` + manifests | :50050 | All in-process | Quick start |
| `contextunity run <manifest> --interactive` | `run` + chat REPL | :50050 | All in-process | Standalone agents |
| `contextunity run --interactive` | `up --local` + default graph | :50050 | All in-process | Ad-hoc chat (future) |
| `contextunity up` (no `--local`) | All services, separate gRPC | :50050-54 | Separate processes | Production / staging |

### 3.5 Local Token Signing (`derive_local_secret`)

HMAC token validation is **always on** — even locally. No "skip validation" option. The signing key is derived deterministically from the machine identity, so both Router and SDK compute the same key independently without file sharing.

```python
# packages/core/src/contextunity/core/token_utils.py
import hashlib
import platform
from pathlib import Path


def derive_local_secret() -> bytes:
    """Deterministic local HMAC secret derived from machine identity.

    Both Router and project SDK compute the same key independently.
    No shared files, no well-known paths, no attack surface.

    On Linux:  /etc/machine-id (unique per OS install, stable across reboots)
    On macOS:  IOPlatformUUID via ioreg
    Fallback:  platform.node() (hostname)
    """
    try:
        machine_id = Path("/etc/machine-id").read_text().strip()
    except FileNotFoundError:
        machine_id = platform.node()

    return hashlib.sha256(
        f"contextunity-local-dev:{machine_id}".encode()
    ).digest()


def resolve_project_secret() -> bytes:
    """Resolve HMAC signing secret. Production env takes priority.

    Priority:
    1. CU_PROJECT_SECRET env (production — always set via vault/systemd-creds)
    2. derive_local_secret() (local dev — automatic, zero-config)

    Why this is safe in production:
    - CU_PROJECT_SECRET is always set → branch 1, derive never runs
    - Even if it runs: different machine-id → different key → token rejected
    - No file to "plant" on the server
    """
    import base64
    import os

    if secret := os.environ.get("CU_PROJECT_SECRET"):
        return base64.b64decode(secret)

    return derive_local_secret()
```

### 3.6 Encryption Policy by Mode

| Mode | Shield | FLE (§6.2 Flat Memory) | PII (Zero) | Why |
|:-----|:-------|:----------------------|:-----------|:----|
| **Nano** (single binary) | `HmacBackend` (local signing) | ❌ Off | ❌ Off | Single user, local machine. DBA = user. No threat model to protect against. |
| **Local Dev** (`contextunity up`) | `HmacBackend` (`derive_local_secret()`) | ❌ Off | Optional | Developer's own machine. Encrypt disk via OS-level FDE if needed. |
| **Production** (full mesh) | `SessionTokenBackend` (Ed25519) | ✅ Shield.Encrypt() per-tenant | ✅ Mandatory | Multi-tenant, multiple DBAs, compliance requirements. |

> **Design decision**: Encryption is a **deployment concern**, not a code concern. The same `RecordExperience()` code path runs in all modes. In production, the storage backend calls `Shield.Encrypt()` before INSERT. In local mode, it writes plaintext. The Brain code doesn't know or care.

```python
# Brain storage — encryption is injected, not hardcoded
class PostgresBackend(StorageBackend):
    def __init__(self, dsn: str, encryption: ShieldClient | None = None):
        self._encrypt = encryption  # None in local mode

    async def record_experience(self, tenant_id, experience):
        action_data = experience.action_data
        if self._encrypt:
            blob = await self._encrypt.encrypt(json.dumps(action_data), tenant_id)
            await self._insert(action_data_encrypted=blob, action_data=None)
        else:
            await self._insert(action_data=action_data)
```

## 4. Unified Platform MCP Server (`contextunity mcp`)

`contextunity mcp` is the **single MCP entry point** for the entire ContextUnity ecosystem. It is **not** "Brain MCP" — it is "ContextUnity MCP": one server that adapts its capabilities based on what's available in the current mode.

### 4.1 Why Unified (Not Per-Service)

| Approach | Problem |
|:---------|:--------|
| Separate MCP per service (Brain MCP, View MCP, Router MCP) | Agent needs to configure 3+ MCP servers. Tool naming conflicts. Session context splits across servers. |
| View MCP only (current `contextview`) | Only observability — no memory writes, no graph execution, no knowledge ingest. |
| MemPalace (current) | Disconnected from Brain ecosystem. No Q-values, no lifecycle states, no type-aware memory, no sync. |

**Solution**: One MCP server, capability-gated by what's installed in the current environment.

### 4.2 Capability Modules

```python
# packages/cli/src/contextunity/cli/mcp/server.py
from fastmcp import FastMCP

mcp = FastMCP(
    "contextunity",  # NOT "contextbrain" — this is the platform MCP
    instructions=(
        "ContextUnity — Unified AI Agent Platform MCP Server.\n\n"
        "Capabilities depend on deployment mode:\n"
        "- **Local (SQLite)**: Memory, Knowledge Graph, Diary, Ingest\n"
        "- **Full (gRPC)**: + Observability, Graph Execution, Agent Management\n\n"
        "## Tool Categories\n"
        "### 🧠 Memory (always available)\n"
        "Facts, experiences, episodes, blackboard, diary, knowledge graph\n"
        "### 📥 Ingest (always available)\n"
        "Import documents, code, MemPalace data into Brain knowledge\n"
        "### 🔍 Observability (requires View)\n"
        "Traces, agent activity, service health\n"
        "### ⚡ Execution (requires Router)\n"
        "Run graphs, invoke agents, execute tools\n"
    ),
)
```

Tool surface by mode:

| Category | Tool | Local (SQLite) | Full (gRPC) |
|:---------|:-----|:---------------|:------------|
| **Memory** | `remember(content, room, wing)` | ✅ | ✅ |
| | `recall(query, limit, wing?, room?)` | ✅ | ✅ |
| | `record_experience(action, outcome, q_action)` | ✅ | ✅ |
| | `get_experiences(agent_id, min_q?)` | ✅ | ✅ |
| | `get_facts(user_id?)` | ✅ | ✅ |
| | `blackboard_write(scope, content, ttl?)` | ✅ | ✅ |
| | `blackboard_read(scope)` | ✅ | ✅ |
| **KG** | `kg_add(subject, predicate, object)` | ✅ | ✅ |
| | `kg_query(entity)` | ✅ | ✅ |
| | `kg_timeline(entity?)` | ✅ | ✅ |
| | `kg_invalidate(subject, predicate, object)` | ✅ | ✅ |
| **Diary** | `diary_write(agent_name, entry)` | ✅ | ✅ |
| | `diary_read(agent_name, last_n?)` | ✅ | ✅ |
| **Ingest** | `ingest_file(path, wing?, room?)` | ✅ | ✅ |
| | `ingest_directory(path, glob?, recursive?)` | ✅ | ✅ |
| | `ingest_url(url, wing?, room?)` | ✅ | ✅ |
| **Observability** | `get_traces(tenant_id?, agent_id?, limit?)` | ❌ | ✅ |
| | `get_trace_stats(tenant_id?)` | ❌ | ✅ |
| | `list_agents()` | ❌ | ✅ |
| | `service_health()` | ❌ | ✅ |
| **Execution** | `run_graph(graph_name, input, tenant_id?)` | ❌ | ✅ |
| | `invoke_tool(tool_name, args)` | ❌ | ✅ |

Tools unavailable in the current mode return a clear error: `"Not available in local mode. Start with: contextunity up --full"`.

### 4.3 Knowledge Ingest Pipeline

The MCP server includes a built-in ingest pipeline for loading documents, code, and MemPalace data into Brain's knowledge store:

```python
# packages/cli/src/contextunity/cli/mcp/ingest.py
class IngestPipeline:
    """Load documents into Brain knowledge nodes with embedding + metadata extraction."""

    SUPPORTED_FORMATS = {
        ".md": MarkdownSplitter,       # Split by headers → chunks
        ".py": PythonSplitter,         # Split by class/function → chunks
        ".txt": SentenceSplitter,      # Split by sentences → chunks
        ".toml": WholeFileSplitter,    # Small config files → single chunk
        ".yaml": WholeFileSplitter,
        ".json": WholeFileSplitter,
    }

    async def ingest_file(
        self,
        path: Path,
        wing: str = "default",
        room: str | None = None,
        tenant_id: str = "local",
    ) -> IngestResult:
        """Ingest a single file into knowledge nodes.

        Steps:
        1. Read file content
        2. Split into chunks (format-aware)
        3. Extract metadata (filename, language, section headers)
        4. Generate embeddings (MiniLM local / API remote)
        5. Upsert into StorageBackend
        6. Return statistics
        """
        ext = path.suffix.lower()
        splitter = self.SUPPORTED_FORMATS.get(ext, SentenceSplitter)()
        chunks = splitter.split(path.read_text())

        nodes = []
        for i, chunk in enumerate(chunks):
            node = KnowledgeNode(
                content=chunk.text,
                metadata={
                    "source_file": str(path),
                    "wing": wing,
                    "room": room or path.stem,
                    "chunk_index": i,
                    "language": ext.lstrip("."),
                    "section": chunk.section_header,
                },
                taxonomy_path=f"{wing}.{room or path.stem}",
            )
            nodes.append(node)

        ids = await self.storage.upsert_knowledge(tenant_id, nodes)
        return IngestResult(file=str(path), chunks=len(nodes), ids=ids)

    async def ingest_directory(
        self,
        path: Path,
        glob: str = "**/*.md",
        recursive: bool = True,
        wing: str = "default",
    ) -> list[IngestResult]:
        """Ingest all matching files in a directory."""
        results = []
        for file_path in path.glob(glob if recursive else f"*.{glob.split('.')[-1]}"):
            if file_path.is_file() and file_path.suffix.lower() in self.SUPPORTED_FORMATS:
                result = await self.ingest_file(file_path, wing=wing)
                results.append(result)
        return results
```

MCP tool wiring:

```python
@mcp.tool(tags={"ingest"})
async def ingest_file(path: str, wing: str = "default", room: str | None = None) -> dict:
    """Ingest a file into Brain knowledge store.

    Splits the file into semantic chunks, generates embeddings,
    and stores in the local (SQLite) or remote (PostgreSQL) Brain.

    Args:
        path: Absolute or relative path to the file
        wing: Spatial scope (project/domain name)
        room: Sub-scope (topic/module name). Auto-detected from filename if not given.

    Returns:
        Dict with file path, chunk count, and node IDs.
    """
    result = await pipeline.ingest_file(Path(path), wing=wing, room=room)
    return {"file": result.file, "chunks": result.chunks, "node_ids": result.ids}


@mcp.tool(tags={"ingest"})
async def ingest_directory(
    path: str, glob: str = "**/*.md", wing: str = "default"
) -> dict:
    """Ingest all matching files in a directory into Brain knowledge.

    Args:
        path: Directory path to scan
        glob: File pattern (default: all markdown files recursively)
        wing: Spatial scope for all ingested files

    Returns:
        Dict with total files processed and total chunks created.
    """
    results = await pipeline.ingest_directory(Path(path), glob=glob, wing=wing)
    return {
        "files_processed": len(results),
        "total_chunks": sum(r.chunks for r in results),
    }
```

### 4.4 MCP Server Modes

```bash
# Mode 1: Standalone MCP (for Cursor/Claude Desktop config)
contextunity mcp --stdio                    # SQLite-vec, fully local, Memory + Ingest
contextunity mcp --stdio --db brain.sqlite  # Custom DB path

# Mode 2: MCP + active development server
contextunity up --local --mcp              # In-process mesh + MCP endpoint

# Mode 3: MCP pointing to production services
contextunity mcp --stdio --brain grpc://cu-brain:50051  # Full capabilities

# Mode 4: SSE/HTTP for web clients
contextunity mcp --sse --port 8301
```

**Cursor `mcp.json` (replaces MemPalace)**:
```json
{
  "mcpServers": {
    "contextunity": {
      "command": "contextunity",
      "args": ["mcp", "--stdio"],
      "env": {
        "BRAIN_DB": ".contextunity/brain.sqlite"
      }
    }
  }
}
```

**Claude Desktop / Gemini**:
```json
{
  "mcpServers": {
    "contextunity": {
      "command": "contextunity",
      "args": ["mcp", "--stdio"]
    }
  }
}
```

### 4.5 MemPalace → Brain Ingest

A one-time migration tool that reads all MemPalace data structures and converts them to Brain Flat Memory records.

#### Source Data Model (MemPalace)

MemPalace stores three separate datasets:

1. **Drawers** (`~/.mempalace/palace/` — ChromaDB `mempalace_drawers` collection)
   - `document`: verbatim content text
   - `metadata.wing`: project/domain (e.g. `contextunity`, `traverse`)
   - `metadata.room`: topic (e.g. `backend`, `decisions`)
   - `metadata.source_file`: original file path
   - `metadata.added_by`: agent name
   - `metadata.importance` / `metadata.emotional_weight`: scoring
   - `embedding`: ChromaDB default embedding (all-MiniLM-L6-v2, 384 dims)

2. **Knowledge Graph** (`~/.mempalace/knowledge_graph.sqlite3` — SQLite)
   - `entities` table: `id, name, type, properties, created_at`
   - `triples` table: `id, subject, predicate, object, valid_from, valid_to, confidence, source_closet`

3. **Diary** (stored inline in ChromaDB with special metadata, or in separate palace structure)
   - `agent_name`, `entry` (AAAK-compressed text), `topic`, `created_at`

#### Mapping: MemPalace → Brain Flat Memory

```
MemPalace Drawer                    →  Brain knowledge_nodes
────────────────────────────────────────────────────────────
drawer.document                     →  knowledge_node.content
drawer.metadata.wing                →  knowledge_node.taxonomy_path (wing.room)
drawer.metadata.room                →  knowledge_node.taxonomy_path (wing.room)
drawer.embedding (384d)             →  knowledge_node.embedding (re-embed if dim mismatch)
drawer.metadata.source_file         →  knowledge_node.metadata.source_file
drawer.metadata.importance          →  knowledge_node.metadata.importance

MemPalace KG Triple                 →  Brain knowledge_graph
────────────────────────────────────────────────────────────
triple.subject   (entity name)      →  knowledge_graph.subject
triple.predicate                    →  knowledge_graph.predicate
triple.object    (entity name)      →  knowledge_graph.object
triple.valid_from                   →  knowledge_graph.valid_from
triple.valid_to                     →  knowledge_graph.valid_until
triple.confidence                   →  (stored in metadata, not a native field)
triple.source_closet                →  knowledge_graph.source_id

MemPalace Diary Entry               →  Brain agent_diary
────────────────────────────────────────────────────────────
diary.agent_name                    →  agent_diary.agent_name
diary.entry                         →  agent_diary.entry
diary.topic                         →  agent_diary.topic
diary.created_at                    →  agent_diary.created_at

MemPalace Companion Graph           →  Brain knowledge_graph (derived)
────────────────────────────────────────────────────────────
room_a ↔ room_b (shared wings)      →  knowledge_graph triple: (room_a, "connects_to", room_b)
wing → room (containment)           →  knowledge_graph triple: (room, "belongs_to", wing)
```

#### Import Implementation

```python
# packages/cli/src/contextunity/cli/commands/import_mempalace.py
class MemPalaceImporter:
    """Import MemPalace data into Brain Flat Memory.

    Reads from:
    - ~/.mempalace/palace/          (ChromaDB drawers + embeddings)
    - ~/.mempalace/knowledge_graph.sqlite3  (KG triples + entities)
    - agent diary entries (from ChromaDB metadata)

    Writes to:
    - brain.knowledge_nodes         (drawers → knowledge with vectors)
    - brain.knowledge_graph         (triples → temporal KG)
    - brain.agent_diary             (diary → cross-session journal)
    """

    def __init__(
        self,
        palace_path: str = "~/.mempalace/palace",
        kg_path: str = "~/.mempalace/knowledge_graph.sqlite3",
        storage: StorageBackend = None,
        embedder: Embedder = None,
    ):
        self.palace_path = os.path.expanduser(palace_path)
        self.kg_path = os.path.expanduser(kg_path)
        self.storage = storage
        self.embedder = embedder
        self.stats = ImportStats()

    async def import_all(self, tenant_id: str = "local") -> ImportStats:
        """Run full import: drawers → knowledge, KG → KG, diary → diary."""
        await self._import_drawers(tenant_id)
        await self._import_knowledge_graph(tenant_id)
        await self._import_diary()
        await self._import_companion_graph(tenant_id)
        return self.stats

    async def _import_drawers(self, tenant_id: str):
        """Import ChromaDB drawers as knowledge_nodes."""
        import chromadb

        client = chromadb.PersistentClient(path=self.palace_path)
        try:
            collection = client.get_collection("mempalace_drawers")
        except Exception:
            logger.warning("No mempalace_drawers collection found at %s", self.palace_path)
            return

        # Fetch all drawers with embeddings
        results = collection.get(include=["documents", "metadatas", "embeddings"])
        docs = results.get("documents", [])
        metas = results.get("metadatas", [])
        embeddings = results.get("embeddings", [])

        nodes = []
        for i, (doc, meta) in enumerate(zip(docs, metas)):
            wing = meta.get("wing", "imported")
            room = meta.get("room", "general")

            # Re-use existing embedding if same dimension, else re-embed
            existing_emb = embeddings[i] if embeddings and i < len(embeddings) else None
            if existing_emb and len(existing_emb) == self.embedder.dimension:
                embedding = existing_emb
            else:
                embedding = await self.embedder.embed(doc)

            node = KnowledgeNode(
                content=doc,
                embedding=embedding,
                metadata={
                    "source_file": meta.get("source_file", ""),
                    "wing": wing,
                    "room": room,
                    "importance": meta.get("importance", meta.get("emotional_weight", 3)),
                    "added_by": meta.get("added_by", "mempalace"),
                    "migrated_from": "mempalace",
                },
                taxonomy_path=f"{wing}.{room}",
            )
            nodes.append(node)

        if nodes:
            await self.storage.upsert_knowledge(tenant_id, nodes)
            self.stats.drawers_imported = len(nodes)

    async def _import_knowledge_graph(self, tenant_id: str):
        """Import SQLite KG triples as knowledge_graph records."""
        if not os.path.exists(self.kg_path):
            logger.warning("No knowledge graph found at %s", self.kg_path)
            return

        import sqlite3
        conn = sqlite3.connect(self.kg_path)

        # Import entities (as facts about entity types)
        entities = conn.execute(
            "SELECT id, name, type, properties FROM entities"
        ).fetchall()
        for eid, name, etype, props in entities:
            await self.storage.write_fact(
                tenant_id=tenant_id,
                user_id="system",
                key=f"entity_type:{name}",
                value=etype,
                metadata={"properties": props, "migrated_from": "mempalace"},
            )
            self.stats.entities_imported += 1

        # Import triples
        triples = conn.execute("""
            SELECT t.subject, t.predicate, t.object,
                   t.valid_from, t.valid_to, t.confidence, t.source_closet,
                   s.name as sub_name, o.name as obj_name
            FROM triples t
            JOIN entities s ON t.subject = s.id
            JOIN entities o ON t.object = o.id
        """).fetchall()
        for row in triples:
            sub_name, pred, obj_name = row[7], row[1], row[8]
            valid_from, valid_to = row[3], row[4]

            await self.storage.write_kg_triple(
                tenant_id=tenant_id,
                subject=sub_name,
                predicate=pred,
                object=obj_name,
                valid_from=valid_from,
                valid_until=valid_to,
                source_id=row[6],  # source_closet
            )
            self.stats.triples_imported += 1

        conn.close()

    async def _import_diary(self):
        """Import diary entries from MemPalace diary storage."""
        diary_path = os.path.expanduser("~/.mempalace/diaries")
        if not os.path.exists(diary_path):
            return

        for diary_file in Path(diary_path).glob("*.jsonl"):
            agent_name = diary_file.stem
            with open(diary_file) as f:
                for line in f:
                    entry = json.loads(line)
                    await self.storage.write_diary(
                        agent_name=agent_name,
                        entry=entry.get("entry", ""),
                        topic=entry.get("topic", "general"),
                    )
                    self.stats.diary_entries_imported += 1

    async def _import_companion_graph(self, tenant_id: str):
        """Derive structural relationships from MemPalace wing/room taxonomy."""
        import chromadb

        client = chromadb.PersistentClient(path=self.palace_path)
        try:
            collection = client.get_collection("mempalace_drawers")
        except Exception:
            return

        results = collection.get(include=["metadatas"])
        metas = results.get("metadatas", [])

        # Build wing → rooms mapping
        wing_rooms: dict[str, set[str]] = defaultdict(set)
        for meta in metas:
            wing = meta.get("wing", "unknown")
            room = meta.get("room", "general")
            wing_rooms[wing].add(room)

        # Create structural triples
        for wing, rooms in wing_rooms.items():
            for room in rooms:
                await self.storage.write_kg_triple(
                    tenant_id=tenant_id,
                    subject=room,
                    predicate="belongs_to",
                    object=wing,
                )
                self.stats.structural_triples += 1

            # Cross-link rooms within same wing
            room_list = sorted(rooms)
            for i, room_a in enumerate(room_list):
                for room_b in room_list[i + 1:]:
                    await self.storage.write_kg_triple(
                        tenant_id=tenant_id,
                        subject=room_a,
                        predicate="shares_wing_with",
                        object=room_b,
                        source_id=wing,
                    )
                    self.stats.structural_triples += 1


@dataclass
class ImportStats:
    drawers_imported: int = 0
    entities_imported: int = 0
    triples_imported: int = 0
    diary_entries_imported: int = 0
    structural_triples: int = 0

    def summary(self) -> str:
        return (
            f"MemPalace import complete:\n"
            f"  📄 {self.drawers_imported} drawers → knowledge_nodes\n"
            f"  🔗 {self.triples_imported} triples → knowledge_graph\n"
            f"  👤 {self.entities_imported} entities → user_facts\n"
            f"  📓 {self.diary_entries_imported} diary entries → agent_diary\n"
            f"  🏗️  {self.structural_triples} structural triples (wing/room taxonomy)"
        )
```

#### CLI Command

```bash
# Full import (auto-detects paths)
contextunity brain import-mempalace

# Custom paths
contextunity brain import-mempalace \
    --palace ~/.mempalace/palace \
    --kg ~/.mempalace/knowledge_graph.sqlite3 \
    --tenant-id local

# Dry run (show what would be imported)
contextunity brain import-mempalace --dry-run

# Output:
# MemPalace import complete:
#   📄 847 drawers → knowledge_nodes
#   🔗 234 triples → knowledge_graph
#   👤 67 entities → user_facts
#   📓 42 diary entries → agent_diary
#   🏗️  128 structural triples (wing/room taxonomy)
```

### 4.6 Migration Path: MemPalace → ContextUnity MCP

```
Phase 1: Run both MemPalace + ContextUnity MCP in parallel (both in mcp.json)
         ContextUnity MCP is read-only initially — agents learn the new tool names

Phase 2: Run import:
         contextunity brain import-mempalace
         → All MemPalace data now available through recall(), kg_query(), diary_read()

Phase 3: Remove MemPalace from mcp.json:
         Agents use contextunity MCP exclusively
         MemPalace palace files kept as backup archive

Phase 4: (Optional) Use ingest tools to keep Brain fresh:
         Agent calls ingest_file() on code changes
         Agent calls ingest_directory() on documentation updates
```

## 5. SQLite-Vec Storage Backend

### 5.1 Schema (mirrors PostgreSQL production schema)

```sql
-- knowledge_nodes (vector search)
CREATE TABLE knowledge_nodes (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'local',
    content TEXT NOT NULL,
    embedding BLOB,                          -- sqlite-vec float32 array
    metadata JSON NOT NULL DEFAULT '{}',
    taxonomy_path TEXT,                      -- ltree equivalent as TEXT
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE VIRTUAL TABLE knowledge_vec USING vec0(
    id TEXT PRIMARY KEY,
    embedding float[384]                     -- MiniLM dimension
);

-- user_facts (semantic memory)
CREATE TABLE user_facts (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'local',
    user_id TEXT NOT NULL DEFAULT 'default',
    fact_key TEXT NOT NULL,
    fact_value TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0.7,
    source_id TEXT,
    scope_path TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (tenant_id, user_id, fact_key)
);

-- agent_experiences (procedural memory)
CREATE TABLE agent_experiences (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'local',
    agent_id TEXT NOT NULL,
    graph_name TEXT,
    action_type TEXT NOT NULL,
    action_data JSON NOT NULL,              -- plaintext in local mode (no Shield FLE)
    context_summary TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    q_action REAL NOT NULL DEFAULT 0.5,
    q_hypothesis REAL NOT NULL DEFAULT 0.5,
    q_relevance REAL NOT NULL DEFAULT 0.5,
    scope_path TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- blackboard_records (working memory)
CREATE TABLE blackboard_records (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'local',
    scope_path TEXT NOT NULL,
    content JSON NOT NULL,
    metadata JSON NOT NULL DEFAULT '{}',
    ttl_until TEXT,                          -- ISO8601 datetime
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- agent_diary (cross-session journal)
CREATE TABLE agent_diary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_name TEXT NOT NULL,
    entry TEXT NOT NULL,
    topic TEXT DEFAULT 'general',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- knowledge_graph (entity triples)
CREATE TABLE knowledge_graph (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject TEXT NOT NULL,
    predicate TEXT NOT NULL,
    object TEXT NOT NULL,
    valid_from TEXT,
    valid_until TEXT,
    source_id TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

### 5.2 Vector Search

```python
# packages/core/src/contextunity/core/storage/sqlite_vec_backend.py
class SqliteVecBackend(StorageBackend):
    """SQLite + sqlite-vec storage backend for local development."""

    def __init__(self, path: str = ".contextunity/brain.sqlite"):
        self._path = path

    async def search_knowledge(
        self, tenant_id: str, query_vec: list[float], limit: int = 5
    ) -> list[SearchResult]:
        """Hybrid search: sqlite-vec cosine + FTS5 BM25."""
        # 1. Vector search via sqlite-vec
        vec_results = await self._execute(
            """
            SELECT kn.id, kn.content, kn.metadata, vec_distance_cosine(kv.embedding, ?) AS distance
            FROM knowledge_vec kv
            JOIN knowledge_nodes kn ON kn.id = kv.id
            WHERE kn.tenant_id = ?
            ORDER BY distance ASC
            LIMIT ?
            """,
            (serialize_vec(query_vec), tenant_id, limit * 2),
        )
        # 2. Optionally: FTS5 BM25 for text matching (if FTS index exists)
        # 3. Merge results (RRF or simple interleave)
        return [SearchResult(id=r[0], content=r[1], score=1.0 - r[3]) for r in vec_results[:limit]]
```

### 5.3 Export to Production

```bash
# Export local SQLite brain data to production PostgreSQL
contextunity brain export --target postgresql://brain:pass@cu-brain:5432/brain --tenant-id traverse

# This:
# 1. Reads all tables from local SQLite
# 2. Re-embeds if embedding dimensions differ (local MiniLM 384 → production 1024)
# 3. Inserts via Brain gRPC (RecordExperience, UpdateUserFact, etc.)
# 4. Prints summary: "Exported 342 facts, 128 experiences, 1,204 knowledge nodes"
```

## 6. CLI Entry Point

### 6.1 ContextUnity Metapackage

```toml
# packages/cli/pyproject.toml
[project]
name = "contextunity"
version = "0.1.0"
description = "ContextUnity — Unified AI Agent Platform"

[project.scripts]
contextunity = "contextunity.cli.main:app"

[project.optional-dependencies]
full = [
    "contextunity-brain",
    "contextunity-router",
    "contextunity-worker",
    "contextunity-shield",
    "contextunity-zero",
]
nano = [
    "contextunity-core",
    "sqlite-vec",
    "sentence-transformers",
    "fastmcp",
]
```

### 6.2 CLI Commands

```
contextunity                             # Show help
├── up [--local] [--mcp] [--only ...]   # Start services (gRPC on localhost)
│     --local                            # SQLite storage, HMAC from machine-id
│     --only brain,router                # Selective services
│     --mcp                              # Also start MCP server
├── stop                                 # Graceful shutdown (via PID file)
├── status                               # Health check all services (gRPC health)
├── mcp [--stdio|--sse|--http]          # MCP server for dev agents
├── run <manifest.yaml> [manifest2...]   # Start supervisor + register manifests
├── brain
│   ├── export                           # Export local → production
│   ├── import-mempalace                 # One-time MemPalace import
│   └── stats                            # Memory statistics
├── config                               # Show resolved configuration
├── init                                 # Scaffold new project
├── connect <project>                    # Register project manifest with running Router
└── version                              # Show component versions
```

> **Router CLI** (separate, for Router-specific operations):
> `contextrouter serve | models generate | models test-multimodal`
>
> **Swarm execution** is not a CLI group — it is a graph template (`swarm_simulation`)
> declared in [`router/high_autonomous_graph_generation.md`](../router/high_autonomous_graph_generation.md)
> Phase 7.5. Projects use it via manifest: `router.graph.template: swarm_simulation`.

### 6.3 `contextunity run` Example

```bash
# Start local supervisor + register one manifest
contextunity run contextunity.project.yaml

# Register multiple project manifests on one local Router
contextunity run \
    ~/Projects/cu-projects/nszu/contextunity.project.yaml \
    ~/Projects/cu-projects/traverse/contextunity.project.yaml

# Discover manifests in a directory
contextunity run --discover ~/Projects/cu-projects/
```

What happens internally:
1. Start `LocalSupervisor` (§3.4): Brain + Shield + Worker in-process, Router gRPC on `:50050`
2. Token signing via `derive_local_secret()` from machine-id (§3.5)
3. For each manifest: parse → compile bundle → `RegisterManifest` gRPC to `localhost:50050`
4. Open BiDi `ToolExecutorStream` for federated tools
5. Start MCP server (if `--mcp` flag)
6. Ready — projects can also connect independently via `register_and_start()`

## 7. ContextUnity Nano (Single Binary)

For distribution as a standalone product:

```bash
# Build single binary via Nuitka
nuitka --standalone --onefile \
    --include-package=contextunity \
    --include-data-dir=manifests=manifests \
    --output-filename=cu-agent \
    packages/cli/src/contextunity/cli/main.py

# Result: single 50-100MB binary
./cu-agent run project.yaml              # Just works — SQLite, no infra
./cu-agent mcp --stdio                   # Dev agent memory
```

**What's inside**: Core + Brain (SQLite-vec) + Router (LangGraph) + local Worker (asyncio). No gRPC, no Redis, no Temporal.

**What's NOT inside**: Shield (crypto), Zero (PII), View (admin UI) — these are production-only concerns.

## 8. Implementation Phases

### Phase 1: Storage Abstraction (~5 days)
*Depends on: existing Brain PostgresBackend*
- [ ] **1.1** Extract `StorageBackend` Protocol from existing `PostgresVectorStore`
- [ ] **1.2** Implement `SqliteVecBackend` (schema §5.1, vector search §5.2)
- [ ] **1.3** Implement `InMemoryBackend` (for tests)
- [ ] **1.4** Factory function `create_storage_backend(mode, **kwargs)`
- [ ] **1.5** Tests: parity between SQLite and Postgres results on identical datasets

### Phase 2: Service Backend Abstractions (~3 days)
- [ ] **2.1** Extract `WorkerBackend` Protocol from existing `BaseTaskEngine`
- [ ] **2.2** Implement `AsyncioEngine(BaseTaskEngine)` — pure asyncio, no Redis/Temporal
- [ ] **2.3** Add `worker_engine: asyncio` option to Worker config dispatch
- [ ] **2.4** Extract `BrainClient` Protocol (used by Router to call Brain)
- [ ] **2.5** Implement `InProcessBrainClient` (direct Python, wraps `BrainService`)
- [ ] **2.6** Extract `ShieldClient` Protocol (used by Router for token + encrypt)
- [ ] **2.7** Implement `InProcessShieldClient` (wraps `HmacBackend`, encrypt = noop)
- [ ] **2.8** Tests: all backends pass same contract tests

### Phase 3: Local Supervisor (~3 days)
*Depends on: Phase 1 + Phase 2*
- [ ] **3.1** Implement `derive_local_secret()` in `packages/core/token_utils.py` (§3.5)
- [ ] **3.2** Add `resolve_project_secret()` fallback chain to SDK (env → derive)
- [ ] **3.3** Implement `LocalSupervisor` class (§3.4): inject in-process backends into RouterService
- [ ] **3.4** `contextunity up --local` command
- [ ] **3.5** `contextunity run <manifest...>` command with `--discover`
- [ ] **3.6** Integration test: register manifest → execute graph → verify Brain traces

### Phase 4: Unified Platform MCP Server (~5 days)
*Depends on: Phase 1*
- [ ] **4.1** FastMCP server `contextunity` with capability-gated tool modules (§4.2)
- [ ] **4.2** Memory tools: `remember`, `recall`, `record_experience`, `get_experiences`, `get_facts`, `blackboard_*`
- [ ] **4.3** KG tools: `kg_add`, `kg_query`, `kg_timeline`, `kg_invalidate`
- [ ] **4.4** Diary tools: `diary_write`, `diary_read`
- [ ] **4.5** Ingest pipeline: `IngestPipeline` with format-aware splitters (§4.3)
- [ ] **4.6** Ingest MCP tools: `ingest_file`, `ingest_directory`, `ingest_url`
- [ ] **4.7** Observability tools (gRPC-only): `get_traces`, `get_trace_stats`, `list_agents`, `service_health`
- [ ] **4.8** Mode detection: auto-register tools based on available backends
- [ ] **4.9** `contextunity mcp --stdio` / `--sse` / `--http` transport commands
- [ ] **4.10** MemPalace importer: `MemPalaceImporter` (§4.5) — drawers, KG, diary, companion graph
- [ ] **4.11** CLI command: `contextunity brain import-mempalace` with `--dry-run`
- [ ] **4.12** Test with Cursor, Claude Desktop, Gemini

### Phase 5: CLI Metapackage (~2 days)
*Depends on: Phase 3 + Phase 4*
- [ ] **5.1** Create `packages/cli/` with `pyproject.toml` (§6.1)
- [ ] **5.2** Implement all CLI commands (§6.2)
- [ ] **5.3** `contextunity run <manifest>` command
- [ ] **5.4** Auto-detection of infrastructure (postgres vs sqlite)
- [ ] **5.5** Documentation

### Phase 6: Export & Sync (~2 days)
*Depends on: Phase 1*
- [ ] **6.1** `contextunity brain export --target <dsn>` command (§5.3)
- [ ] **6.2** Embedding dimension re-mapping (384 → 1024 if needed)
- [ ] **6.3** Incremental sync (export only new records since last export)

### Phase 7: Nuitka Binary (Optional, ~2 days)
*Depends on: Phase 5*
- [ ] **7.1** Nuitka build configuration
- [ ] **7.2** CI/CD pipeline for Linux/Mac/Windows binaries
- [ ] **7.3** Test: binary runs `contextunity run` with zero pre-installed dependencies

---

## 9. Dependency Matrix

| Component | Nano | Local Dev | Production |
|:----------|:-----|:----------|:-----------|
| `contextunity-core` | ✅ | ✅ | ✅ |
| `sqlite-vec` | ✅ | ✅ | ❌ |
| `sentence-transformers` | ✅ (MiniLM) | ✅ | Optional |
| `fastmcp` | ✅ | ✅ | ✅ (View) |
| `contextunity-brain` | ❌ (embedded) | ✅ | ✅ |
| `contextunity-router` | ❌ (embedded) | ✅ | ✅ |
| `contextunity-worker` | ❌ (embedded) | ✅ | ✅ |
| `contextunity-shield` | ❌ | Optional | ✅ |
| `contextunity-zero` | ❌ | Optional | ✅ |
| `contextunity-view` | ❌ | ❌ | ✅ |
| PostgreSQL + pgvector | ❌ | Optional | ✅ |
| Redis | ❌ | Optional | ✅ |
| Temporal | ❌ | ❌ | ✅ |

---

## 10. Success Metrics

| Metric | Target |
|:-------|:-------|
| Time from `git clone` to first agent response | < 5 minutes |
| `contextunity mcp` startup time | < 3 seconds |
| MCP tool latency (local SQLite) | < 10ms per call |
| MCP tool latency (remote Brain gRPC) | < 100ms per call |
| Vector search parity (SQLite vs Postgres) | Top-5 overlap ≥ 80% |
| Memory footprint (Nano mode) | < 500MB RAM |
| Binary size (Nuitka) | < 150MB |
| Export: 10K records local → production | < 60 seconds |


# ==========================================================================
# FILE: docs/plans/_platform/mid_sqlite_vec_local_dev.md
# ==========================================================================

# Local Vector Storage with SQLite-Vec & Postgres Export

A feature implementation plan to add local development vector storage using `sqlite-vec` (replacing the need to always run PostgreSQL + pgvector locally) and a CLI utility to seamlessly export local knowledge bases to a production PostgreSQL database.

## Objective
1. Make the ContextUnity local developer experience frictionless by enabling vector search natively through SQLite.
2. Abstract the Brain service's vector logic so it can transparently switch between `pgvector` (production) and `sqlite-vec` (local dev).
3. Provide a robust CLI tool (`python -m contextunity.brain.cli export-vectors`) to migrate successfully embedded knowledge graphs and vectors from a local developer's machine to the staging/production PostgreSQL cluster.

---

## Architectural Context
Currently, `ContextBrain` requires PostgreSQL with the `pgvector` extension. To improve the local developer experience, we need to allow falling back to `sqlite-vec` when a development connection string (`sqlite:///`) is provided. This task abstracts `PostgresVectorStore` into a base interface and implements `SqliteVecStore`. 

The `sqlite-vec` library provides a C-extension for SQLite that is highly compatible with the cosine-distance querying we do in Postgres.

---

## Proposed Changes

### Phase 1: Vector Store Abstraction
Currently, the ContextBrain assumes a PostgreSQL connection string.
1. **[MODIFY] `services/brain/src/contextunity/brain/config.py`**:
   - Update database validation to allow `sqlite:///` connection strings without throwing setup errors.
   - Introduce `VECTOR_BACKEND` config flag (auto-detected from the DSN).
2. **[NEW] `services/brain/src/contextunity/brain/storage/base.py`**:
   - Extract a `BaseVectorStore` interface defining the generic methods (`add_embeddings`, `similarity_search`).
3. **[NEW] `services/brain/src/contextunity/brain/storage/sqlite_vec.py`**:
   - Implement `SqliteVecStore` utilizing the `sqlite-vec` Python library. It must support the exact same hybrid search/distance metric contracts as `pgvector`.
4. **[MODIFY] `services/brain/pyproject.toml`**:
   - Add `sqlite-vec` as a core dependency for the brain service.

### Phase 2: Typer CLI Enhancements (`contextunity.brain.cli`)
1. **[MODIFY] `services/brain/src/contextunity/brain/cli/server.py` (start command)**:
   - Handle the case where `POSTGRES_URL` is omitted and automatically spin up the `sqlite-vec` engine into `brain.sqlite3`.
   - On startup, log clearly: `[Brain] Running in Local Development mode (SQLite-Vec)`.

### Phase 3: Export Utility (`python -m contextunity.brain.cli export-vectors`)
1. **[NEW] `services/brain/src/contextunity/brain/cli/export.py`**:
   - Create a new CLI command: `python -m contextunity.brain.cli export-vectors`.
   - **Arguments**: 
     - `--target` (DSN to the production Postgres database, required).
     - `--tenant-id` (Optional, to export a specific tenant's knowledge).
2. **Execution Flow**:
   - **Extract**: Connect to the local `sqlite.db` using `sqlite-vec` and fetch all embeddings, metadata payloads, and taxonomy mappings.
   - **Transform**: Map the SQLite schema into the SQLAlchemy/pgvector models expected by production.
   - **Load (Batch)**: Use chunked inserts (`bulk_save_objects` or `execute_values`) into the target Postgres database.

---

## Verification Plan

### Automated Tests
1. **Distance Metric Alignment**: 
   - A unit test matching `SqliteVecStore` output against `PostgresVectorStore` on an identical dummy dataset. The top-K returned results must match, with the cosine distance score identical up to floating-point tolerance.
2. **Export Logic**:
   - A unit test for the `export-vectors` command logic mapping data properly to a mocked SQLAlchemy postgres session.

### Manual Verification
1. Run `python -m contextunity.brain` with an empty `.env` and verify the RAG pipeline stores vectors locally in `brain.sqlite3`.
2. Run `python -m contextunity.brain.cli export-vectors --target postgresql://...` and verify the remote database correctly inserts the embeddings without duplication errors.


# ==========================================================================
# FILE: docs/plans/_platform/unified_cli.md
# ==========================================================================

# Unified CLI — `contextunity` metapackage

**Status**: 🚧 Planned  
**Package**: `packages/cli/` → PyPI: `contextunity`  
**Command**: `contextunity`  
**Master plan**: [`_platform/high_graceful_degradation.md`](./high_graceful_degradation.md) §3.4, §6

## Goal

Single CLI that starts the ContextUnity platform locally in **one process, one port**. Internal services (Brain, Worker, Shield) are Python objects — no gRPC between them. Only Router exposes gRPC `:50050` for project connections.

## Architecture

```
contextunity up --local  (ONE process)

  Brain(SQLite) ──direct──► Router ──direct──► Worker(asyncio)
  Shield(HMAC)  ──direct──┘        │
                                   │ gRPC :50050 (one port)
                                   │
              Project A ───────────┘── Project B
              (separate process)       (separate process)
```

- **Internal**: Brain, Worker, Shield = Python objects, direct method calls
- **External**: Projects connect via standard `CU_ROUTER_GRPC_URL=localhost:50050`
- **For projects**: identical to production — same gRPC, same manifest, same `register_and_start()`

## Planned Commands

| Command | Description |
|---------|-------------|
| `contextunity up --local` | Start platform: all services in-process, Router gRPC on :50050 |
| `contextunity up --local --only brain,router` | Start specific services |
| `contextunity up --local --mcp` | Also start MCP server |
| `contextunity stop` | Graceful shutdown (via PID file) |
| `contextunity status` | gRPC health check of all services |
| `contextunity run <manifest...>` | Start platform + register manifests |
| `contextunity run --discover <dir>` | Find & register all manifests in directory |
| `contextunity run <manifest> --interactive` | Start platform + graph + chat REPL |
| `contextunity run --interactive` | Start platform + default graph chat (future) |
| `contextunity mcp --stdio` | MCP server for dev agents (Brain only, no Router) |
| `contextunity brain export` | Export local SQLite → production PostgreSQL |
| `contextunity brain import-mempalace` | One-time MemPalace migration |
| `contextunity brain stats` | Memory statistics |
| `contextunity connect <project>` | Register manifest with running Router |
| `contextunity init` | Scaffold new project |
| `contextunity config` | Show resolved configuration |
| `contextunity version` | Show component versions |

## Implementation Details

See [`_platform/high_graceful_degradation.md`](./high_graceful_degradation.md):
- §3.4 — `LocalSupervisor` (one process, one port, in-process services)
- §3.5 — `derive_local_secret()` (zero-config HMAC from machine-id)
- §4 — Unified Platform MCP Server
- §6 — CLI Entry Point
- Phase 2 — Service backend abstractions (InProcessBrainClient, AsyncioEngine, etc.)
- Phase 3 — LocalSupervisor implementation
- Phase 5 — CLI metapackage

## Key Design Decisions

1. **In-process services, gRPC only for projects** — Brain, Worker, Shield are Python objects in the same process as Router. Only Router gRPC `:50050` is exposed. No serialization overhead between services.
2. **HMAC always on** — `derive_local_secret()` from `/etc/machine-id`. No "skip validation" option. Production uses explicit `CU_PROJECT_SECRET` from vault.
3. **Multiple manifests** — `contextunity run` accepts N manifest files or `--discover` for directory scan. All registered on the same local Router.
4. **`--interactive`** — with manifest: chat REPL for that graph. Without manifest: default graph from Graph Compiler (future, ties to Autonomous Graph Generation Phase 7 — meta-planner creates agents per task).
5. **Typer + Rich** — consistent with `contextrouter` CLI.
6. **Config from environment** — same `SharedConfig` / `.env.services` mechanism.

## Dependencies

```toml
dependencies = [
    "contextunity-core",    # always
    "contextunity-brain",   # Brain service (in-process)
    "contextunity-router",  # Router gRPC server  
    "contextunity-worker",  # Worker (asyncio backend)
    "typer>=0.12.0",
    "rich>=13.7.0",
]

[project.optional-dependencies]
full = ["contextunity-shield", "contextunity-zero"]
nano = ["sqlite-vec", "sentence-transformers", "fastmcp"]
```


# ==========================================================================
# FILE: docs/plans/roadmap.md
# ==========================================================================

# ContextUnity Master Roadmap

> **Status**: ACTIVE
> **Purpose**: Global roadmap mapping all architectural plans by execution phases.
> **Last Updated**: 2026-04-28
> **Current Focus**: Brain Flat Memory + Commerce Worker Integration + Router Tool Binding Cleanup
> **Schema**: `contextunity/v1alpha6` — manifest tools contract complete

---

## Phase 1: Router Graph Compiler — ✅ COMPLETE

**Branch**: `feature/manifest-tools-contract` (merged to `main`)
**Status**: ✅ ALL 8 PHASES COMPLETE

All compiler phases delivered. Router is fully manifest-driven with 8 YAML templates, 30+ platform tools, and `make_secure_node()` wrapping every compiled node.

### Deliverables

| Phase | Description | Status |
|:------|:------------|:-------|
| Phase 1 | Core Node Executors (llm, federated, platform) | ✅ |
| Phase 2 | PlatformToolRegistry (30+ Brain/Shield/Zero/Worker/Router tools) | ✅ |
| Phase 3 | Config + State Routing | ✅ |
| Phase 4 | Template System (8 YAML templates) | ✅ |
| Phase 5-5e | Internal Graph Migration (RAG + SQL → retrieval_augmented, RLM, content tools) | ✅ |
| Phase 6 | Unified retrieval_augmented template | ✅ |
| Phase 7 | Documentation | ✅ |
| Phase 8 | Multi-Graph Manifest v1alpha6 | ✅ |
| Manifest Tools Contract | Inline graph source, namespaced tool_binding, unified tool_result events | ✅ |

### Related Plans

- [`router/high_unified_graph_architecture.md`](./router/high_unified_graph_architecture.md) — Master coordination, 8-phase plan
- [`router/high_graph_compiler.md`](./router/done/high_graph_compiler.md) — Core spec (COMPLETE)
- [`router/high_manifest_tools_contract.md`](./router/high_manifest_tools_contract.md) — Tool contract (COMPLETE)

---

## Phase 2: Brain Flat Memory Architecture — 🚧 IN PROGRESS

**Status**: Phase A (blackboard infrastructure) partially complete; Phases B-G remaining
**Blast Radius**: High (Brain, Router, Worker, Core)
**Priority**: HIGH

Blackboard records and experience memory that the Graph Compiler's `PlatformToolRegistry` depends on (`brain_blackboard_*`, `brain_experience_*` tools). Q-value credit assignment for agent learning.

### Current State

- **Phase A.1**: ✅ `blackboard_records` UNLOGGED table + ltree scope_path + TTL index created
- **Phase A.2**: ✅ `WriteBlackboard` / `ReadBlackboard` gRPC RPCs implemented
- **Phase A.3**: ✅ `blackboard_records` added to RLS policies
- **Phase A.4-A.6**: ⭕ TTL expiration + tool registration + tests remaining

### Full Plan

- [`brain/high_flat_memory_architecture.md`](./brain/high_flat_memory_architecture.md) — Full architecture
  - Phase A: Blackboard infrastructure ✅ (A.1-A.3 done, A.4-A.6 remaining)
  - Phase B: Experience memory & Q-values ⭕ (B.1-B.12)
  - Phase C: Compiler memory integration ⭕ (C.1-C.9)
  - Phase D: Synthesis workflow ("Sleep") ⭕ (D.1-D.12)
  - Phase E: Spatial query optimization ⭕ (E.1-E.7)
  - Phase F: Context Seeds ⭕ (F.1-F.4) — Deferred
  - Phase G: ContextView admin UI ⭕ (G.1-G.5)
  - Phase H: Field-level encryption (Shield) ⭕ (H.1-H.11)

### Related Plans

- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Phase 1-3 implementation details (Letta/Mem0/Hindsight patterns)
- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — OLAP layer for cold memory analytics

---

## Phase 3: Worker & Sandboxes — 🚧 IN PROGRESS

**Priority**: HIGH
**Status**: Sandbox architecture defined; implementation pending

- [`worker/high_worker_sandboxes.md`](./worker/high_worker_sandboxes.md) — `ExecuteCode` sandbox (nsjail/bubblewrap) for safe code execution
- [`worker/high_project_migration_overlay.md`](./worker/high_project_migration_overlay.md) — Cross-version migration tooling

### Done

- [`worker/done/implementation.md`](./worker/done/implementation.md) — Core worker implementation ✅

---

## Phase 4: Commerce Extension — 🚧 PHASES 1-3 COMPLETE, PHASE 4 REMAINING

**Status**: Phases 1–3 ✅ COMPLETE; Phase 4 (Worker integration) remaining
**Priority**: HIGH

### Completed Work

- **Phase 1**: Multi-Graph Manifest Migration ✅
- **Phase 2**: Commerce Federated Tool Handlers ✅
- **Phase 3**: Cleanup commerce package (removed `contextunity-router`, `langgraph`, `langchain`) ✅
- **News Engine**: Removed from monorepo (Option B), content tools wired as platform tools ✅

### Related Plans

- [`_extensions/commerce/high_manifest_integration.md`](./_extensions/commerce/high_manifest_integration.md) — Phase 4 remaining: Worker workflows via manifest
- [`extensions/high_commerce_analytics_engine.md`](./extensions/high_commerce_analytics_engine.md) — Parquet archival, backup strategy, data migration (IN PROGRESS)
- [`extensions/high_harvester_connector_architecture.md`](./extensions/high_harvester_connector_architecture.md) — Architectural separation (PLANNING)
- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md) — Price list management
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md) — Product creation workflow
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md) — Content generation
- [`_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md`](./_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md) — Taxonomy crosslinks

---

## Phase 5: Router Tool Binding + Auth Contract — 🚧 IMPLEMENTED, VERIFICATION PENDING

**Status**: Code implemented; tests passing (485 passed)
**Priority**: CRITICAL

- Router clean graph contract refactor complete
- Platform tool attenuation restored
- HMAC (open-source) vs Ed25519 (enterprise) token flows separated
- `RegisterManifest` scoped auth restored

### Remaining

- View dashboard auth route test requires Django settings in shell
- Final verification and cleanup

---

## Phase 6: Core Platform & Infrastructure Hardening

**Focus**: Deployment stability, testing, configuration pipelines. Can proceed in parallel.

### Planned

- [`_platform/high_systemd_deployment_architecture.md`](./_platform/high_systemd_deployment_architecture.md) — Unified 3-Tier Configuration, Idempotent Deploys
- [`_platform/mid_git_culture.md`](./_platform/mid_git_culture.md) — Git culture & conventions
- [`_platform/mid_ecosystem_integration_tests.md`](./_platform/mid_ecosystem_integration_tests.md) — Integration test suite
- [`_platform/high_service_mesh_tailscale.md`](./_platform/high_service_mesh_tailscale.md) — Service mesh with Tailscale
- [`_platform/high_gdpr_compliance_hardening.md`](./_platform/high_gdpr_compliance_hardening.md) — GDPR compliance

### Completed

- [`_platform/done/access_authorization_unification.plan.md`](./_platform/done/access_authorization_unification.plan.md) ✅
- [`_platform/done/audit_contextunit_conformance.md`](./_platform/done/audit_contextunit_conformance.md) ✅
- [`_platform/done/high_manifest_federated_execution.md`](./_platform/done/high_manifest_federated_execution.md) ✅
- [`_platform/done/high_public_upstream_sync.md`](./_platform/done/high_public_upstream_sync.md) ✅
- [`_platform/done/high_strix_security_report.md`](./_platform/done/high_strix_security_report.md) ✅
- [`_platform/done/medium_mtls_grpc.md`](./_platform/done/medium_mtls_grpc.md) ✅
- [`_platform/done/mid_grpc_ci_automation.md`](./_platform/done/mid_grpc_ci_automation.md) ✅
- [`_platform/done/security_asymmetric_isolation.plan.md`](./_platform/done/security_asymmetric_isolation.plan.md) ✅
- [`_platform/done/token-enforcement-plan.md`](./_platform/done/token-enforcement-plan.md) ✅
- [`_platform/done/unified_project_manifest.md`](./_platform/done/unified_project_manifest.md) ✅

---

## Phase 7: Independent Enhancement Tracks

Can be executed in parallel — no blocking dependencies.

### Router Enhancements (Independent)

- [`router/high_drop_langchain.md`](./router/high_drop_langchain.md) — Remove langchain-core, keep langgraph. **No blocking dependencies** — can ship anytime.
- [`router/high_search_data_source.md`](./router/high_search_data_source.md) — Search as a data source
- [`router/high_security_hardening.md`](./router/high_security_hardening.md) — Router security hardening
- [`router/high_tool_binding_auth_contract_cleanup.md`](./router/high_tool_binding_auth_contract_cleanup.md) — Auth contract cleanup

### Brain Enhancements

- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — Embedded columnar analytics via DuckDB. Offloads OLAP from hot Postgres.
- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Implementation reference for Flat Memory phases

### RAG Extension

- [`_extensions/rag/high_agnostic_upload_pipeline.md`](./_extensions/rag/high_agnostic_upload_pipeline.md) — Agnostic upload pipeline
- [`_extensions/rag/high_dynamic_content_types.md`](./_extensions/rag/high_dynamic_content_types.md) — Dynamic content types
- [`extensions/rag/high_agui_security_hardening.md`](./extensions/rag/high_agui_security_hardening.md) — AGUI security hardening

---

## Phase 8: Security Hardening (Shield, Zero, View)

**Priority**: HIGH

### Shield (All Plans)

- [`shield/high_security_mitigation.md`](./shield/high_security_mitigation.md) — Core token, secret, and policy mitigations
- [`shield/high_rust_pyo3_performance_core.md`](./shield/high_rust_pyo3_performance_core.md) — Replacing bottlenecks with Rust extensions
- [`shield/high_secrets_vault_and_encryption.md`](./shield/high_secrets_vault_and_encryption.md) — Centralized secrets proxy
- [`shield/high_service_hardening.md`](./shield/high_service_hardening.md) — Shield service hardening
- [`shield/low_future_enterprise_rpcs.md`](./shield/low_future_enterprise_rpcs.md) — Future enterprise RPCs
- [`shield/low_on_premise_file_scanner.md`](./shield/low_on_premise_file_scanner.md) — On-premise file scanner

### Shield Done

- [`shield/done/core_shield_split.md`](./shield/done/core_shield_split.md) ✅
- [`shield/done/create_project_admin_shield.md`](./shield/done/create_project_admin_shield.md) ✅
- [`shield/done/high_enterprise_compliance_suite.md`](./shield/done/high_enterprise_compliance_suite.md) ✅
- [`shield/done/high_enterprise_security_controls.md`](./shield/done/high_enterprise_security_controls.md) ✅
- [`shield/done/high_kms_hsm_signing_rotation.md`](./shield/done/high_kms_hsm_signing_rotation.md) ✅
- [`shield/done/high_rag_chatbot_security_hardening.md`](./shield/done/high_rag_chatbot_security_hardening.md) ✅
- [`shield/done/high_rag_security_hardening.md`](./shield/done/high_rag_security_hardening.md) ✅
- [`shield/done/high_secrets_encryption_posture.md`](./shield/done/high_secrets_encryption_posture.md) ✅
- [`shield/done/high_secrets_vault_and_encryption.md`](./shield/done/high_secrets_vault_and_encryption.md) ✅
- [`shield/done/high_secrets_vault_phase1_env.md`](./shield/done/high_secrets_vault_phase1_env.md) ✅
- [`shield/done/mid_grpc_tls_implementation.md`](./shield/done/mid_grpc_tls_implementation.md) ✅
- [`shield/done/mid_grpc_tls_security.md`](./shield/done/mid_grpc_tls_security.md) ✅
- [`shield/done/security_mitigation_closed.md`](./shield/done/security_mitigation_closed.md) ✅

### Zero (All Plans)

- [`zero/high_security_mitigation.md`](./zero/high_security_mitigation.md) — Data masking and privacy
- [`zero/high_zero_trust_egress_proxy.md`](./zero/high_zero_trust_egress_proxy.md) — Agent egress isolation

### Zero Done

- [`zero/done/high_pii_masking_gateway.md`](./zero/done/high_pii_masking_gateway.md) ✅
- [`zero/done/high_privacy_proxy_persona_engine.md`](./zero/done/high_privacy_proxy_persona_engine.md) ✅
- [`zero/done/mid_echo_framework_capabilities.md`](./zero/done/mid_echo_framework_capabilities.md) ✅
- [`zero/done/permission_scopes_audit.md`](./zero/done/permission_scopes_audit.md) ✅

### View

- [`view/high_view_security_mitigation.md`](./view/high_view_security_mitigation.md) — Dashboard authentication
- [`view/high_mcp_security_hardening.md`](./view/high_mcp_security_hardening.md) — MCP server security
- [`view/mid_agent_profile_management.md`](./view/mid_agent_profile_management.md) — Agent profile management

### View Done

- [`view/done/gap2_admin_client_auth.md`](./view/done/gap2_admin_client_auth.md) ✅

### Platform Security

- [`_platform/high_postgres_production_hardening.md`](./_platform/high_postgres_production_hardening.md)
- [`_platform/high_platform_security_and_licensing.md`](./_platform/high_platform_security_and_licensing.md)
- [`_platform/high_test_suite_budget_architecture.md`](./_platform/high_test_suite_budget_architecture.md)

---

## Phase 9: Deferred (Blocked by Brain Flat Memory)

These require working Flat Memory before they can start.

- [`router/high_autonomous_graph_generation.md`](./router/high_autonomous_graph_generation.md) — Self-evolving agents. **Blocked by**: Brain Flat Memory Phase B
- [`router/high_autonomous_model_distillation.md`](./router/high_autonomous_model_distillation.md) — Teacher-Student LoRA pipeline. **Blocked by**: Flat Memory Phase B (Q-values as training signal)

---

## Phase 10: Developer Experience, View & Tooling

### View & Dashboard

- [`view/high_autonomous_control_panel.md`](./view/high_autonomous_control_panel.md) — Control panel
- [`view/high_enterprise_analytics_platform.md`](./view/high_enterprise_analytics_platform.md) — Enterprise analytics
- [`view/mid_agent_profile_management.md`](./view/mid_agent_profile_management.md) — Agent profiles

### Workshop & Tooling

- [`workshop/high_contextdocs_mcp_server.md`](./workshop/high_contextdocs_mcp_server.md) — ContextDocs MCP server
- [`workshop/high_pipeline_factory_and_compiler.md`](./workshop/high_pipeline_factory_and_compiler.md) — Pipeline factory
- [`workshop/high_project_registration_and_sync.md`](./workshop/high_project_registration_and_sync.md) — Project registration
- [`workshop/high_rag_settings_evaluation_framework.md`](./workshop/high_rag_settings_evaluation_framework.md) — RAG evaluation

### Platform DX

- [`_platform/unified_cli.md`](./_platform/unified_cli.md) — Unified CLI (`contextunity`)
- [`_platform/mid_local_execution_mode.md`](./_platform/mid_local_execution_mode.md) — Local execution mode
- [`_platform/mid_sqlite_vec_local_dev.md`](./_platform/mid_sqlite_vec_local_dev.md) — SQLite-vec for local dev
- [`_platform/mid_graceful_degradation.md`](./_platform/mid_graceful_degradation.md) — Graceful degradation
- [`_platform/mid_deployment_orchestration.md`](./_platform/mid_deployment_orchestration.md) — Deployment orchestration

---

## Phase 11: Future Domains & Extended Capabilities

### Spatial

- [`spatial/concept_geospatial_intelligence.md`](./spatial/concept_geospatial_intelligence.md) — Geospatial intelligence
- [`spatial/high_google_voice_personal_assistant.md`](./spatial/high_google_voice_personal_assistant.md) — Google voice assistant
- [`spatial/high_voice_ai_livekit_telephony.md`](./spatial/high_voice_ai_livekit_telephony.md) — Voice AI / LiveKit telephony
- [`spatial/mid_spatial_indexing.md`](./spatial/mid_spatial_indexing.md) — Spatial indexing

### Commerce Extensions

- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md) — Price list management
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md) — Product creation graph
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md) — Content generation
- [`_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md`](./_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md) — Wiki taxonomy crosslinks
- [`extensions/med_commerce_demand_intelligence.md`](./extensions/med_commerce_demand_intelligence.md) — Demand intelligence

### Platform Future

- [`_platform/low_openfang_a2a_bridge.md`](./_platform/low_openfang_a2a_bridge.md) — OpenFang A2A Bridge

---

## Completed Plans Summary

### Brain Done (11 plans)
- agent_memory_system.md, graph-search-rpc.md, grpc_integration_fixes.md, high_migration_rag_ingest_router_to_brain.md, high_postgres_cognee_transition.md, high_postgres_pgvector_knowledge_store.md, high_postgres_rerank_analysis.md, implementation_order.md, knowledge_architecture.md, mid_vertex_rag_deployment.md, redis-semantic-cache-and-nlp-enrichment.md

### Router Done (27 plans)
- dispatcher_agent_implementation.md, dispatcher_security_improvements.md, gap3_permission_interceptor.md, gardener_architecture.md, high_contextrouter_rag_security.md, high_enterprise_first_architecture.md, high_federated_edge_deployment.md, high_federated_tools_v2.md, high_gardener_brain_grpc_migration.md, high_graph_compiler.md, high_integration_boundaries_extensibility.md, high_memory_cache_transition.md, high_observability_provenance_tracing.md, high_pro_postgres_memory_suite.md, high_pydantic_ai_patterns_adoption.md, high_secure_tool_enforcement.md, high_security_mitigation.md, high_unified_memory_architecture.md, high_websocket_architecture.md, high_yaml_plugins_migration.md, implementation_order.md, low_gcs_fuse_assets.md, mid_manifest_graph_selection.md, mid_multi_instance_safe_state.md, mid_shield_zero_integration.md, retrieval_architecture.md, secure_dispatcher_analysis.md, shield_zero_integration_gap.md, trace_handling_architecture.md

### Shield Done (15 plans)
- core_shield_split.md, create_project_admin_shield.md, high_enterprise_compliance_suite.md, high_enterprise_security_controls.md, high_kms_hsm_signing_rotation.md, high_rag_chatbot_security_hardening.md, high_rag_security_hardening.md, high_secrets_encryption_posture.md, high_secrets_vault_and_encryption.md, high_secrets_vault_phase1_env.md, mid_grpc_tls_implementation.md, mid_grpc_tls_security.md, security_mitigation_closed.md

### Commerce Done (4 plans)
- frontend_client_agents.md, full_dealer_management.md, product_class.md, service_agnostic_roadmap.md

### Platform Done (11 plans)
- access_authorization_unification.plan.md, audit_contextunit_conformance.md, high_manifest_federated_execution.md, high_public_upstream_sync.md, high_strix_security_report.md, medium_mtls_grpc.md, mid_grpc_ci_automation.md, security_asymmetric_isolation.plan.md, token-enforcement-plan.md, unified_project_manifest.md

### Zero Done (4 plans)
- high_pii_masking_gateway.md, high_privacy_proxy_persona_engine.md, mid_echo_framework_capabilities.md, permission_scopes_audit.md

### View Done (1 plan)
- gap2_admin_client_auth.md

### Worker Done (1 plan)
- implementation.md

### News Done (1 plan)
- high_manifest_integration.md (Option B — removed from monorepo)

# ==========================================================================
# FILE: docs/plans/router/high_autonomous_graph_generation.md
# ==========================================================================

# Autonomous Graph Generation & Self-Evolving Agents

> **Status**: PLANNED (research phase)
> **Updated**: 2026-04-13
> **Scope**: Router — cortex/graphs, plugin system, manifest compiler
> **Priority**: Deferred — blocked by [Unified Graph Compiler](./high_graph_compiler.md) Phases 1–3

**Master Plan:** [Unified Graph Architecture](./high_unified_graph_architecture.md) — Phase 7 (post-unification)

**Related Plans:**
- [Router: Graph Compiler](./high_graph_compiler.md) — **MUST** complete first; autonomous generation produces YAML that the compiler ingests
- [Router: Plugin System](./high_router_plugin_system.md) — Plugins provide the building blocks that agents compose
- [Router: Security Overlay](./high_security_mitigation.md) — Critical: LLM-generated graphs require strict sandboxing

**Inspiration:**
- [open-multi-agent](https://github.com/JackChen-me/open-multi-agent) — Goal-driven task DAG decomposition, coordinator pattern, automatic parallelism
- [MiroThinker](https://github.com/MiroMindAI/MiroThinker) — Deep research agent with 600+ tool-call trajectories, interactive scaling, context retention strategy
- [MiroShark](https://github.com/aaronjmars/MiroShark) — Swarm intelligence, entity-driven persona generation, belief-state tracking, cross-platform context bridging

---

## 1. Vision

The Unified Graph Compiler (Phases 1–6) establishes **static** manifest-driven graphs: humans write YAML, the compiler builds `StateGraph`. This plan establishes the next evolution: **agents write the YAML themselves**, compose plugins dynamically, and synthesize missing capabilities at runtime.

### End State

```
User Goal (natural language)
    ↓
Meta-Agent (Planner)
    ├── Decomposes goal into task DAG (open-multi-agent pattern)
    ├── Generates manifest YAML for each sub-graph
    ├── Discovers available tools/plugins from PlatformToolRegistry + PluginRegistry
    ├── If capability missing → synthesizes ephemeral plugin
    ↓
Graph Compiler (existing `build_local_graph()`)
    ├── Validates generated YAML against schema (Pydantic)
    ├── Compiles to LangGraph StateGraph
    ├── Wraps with security nodes (ContextToken enforcement)
    ↓
Execution → Reflection → Re-planning (if needed)
```

### Why This Architecture Works

The planned manifest-driven compiler is **the perfect foundation** for autonomous generation because:

1. **YAML is LLM-friendly** — Structured, constrained, easier to validate than arbitrary Python
2. **Schema validation** — Generated YAML is validated against `ManifestGraphSchema` (Pydantic) before compilation → catches hallucinated node types
3. **Security by construction** — The compiler is physically incapable of producing an unsecured graph. `make_secure_node()` wraps EVERY node unconditionally — this is a structural property of compilation, not a flag. Agent-generated graphs pass through the same pipeline as human-authored ones. Token attenuation, provenance, tenant isolation, and prompt integrity are embedded in the compilation itself.
4. **Plugin registry as tool catalog** — The agent doesn't need to know implementation details; it picks capabilities by name from the registry
5. **Full platform service access** — Agent-generated graphs can use all platform services (Brain search/memory/KG, Shield policy/compliance/crypto, Zero PII/anonymization, Worker workflows/code execution) through the same `internal_tool` and `worker` node types. Each service call is automatically scoped via token attenuation to its minimum required permissions.

---

## 2. Architectural Principles

### 2.1 Dual-Mode Code Generation with Platform-Native Security

LLM agents generate two types of artifacts:

1. **Manifest YAML** — Graph topology (nodes, edges, conditions). Validated against `ManifestGraphSchema` before compilation.
2. **Python code** — Computational logic (data transforms, parsers, integrations). Executed **exclusively** in the Worker sandbox via `ExecuteCode` gRPC.

**Security is enforced by platform-native mechanisms, not by restricting what agents can generate.**

#### Token Attenuation Chain

When the Planner Agent triggers code execution, the ContextToken is attenuated at each boundary:

```
User Request (root token: all project permissions, TTL: 1h)
    ↓
Router → Planner Agent
    attenuate(permissions=["router:execute_node", "worker:execute"], TTL: 10min, agent_id: "planner")
    ↓
Planner → Worker.ExecuteCode()
    attenuate(permissions=["worker:execute"], TTL: 60s, agent_id: "sandbox_executor")
    ↓
Worker sandbox (isolated process)
    ├── Token has: worker:execute ONLY
    ├── Token cannot: brain:write, router:execute_node, admin:* — permissions stripped
    ├── Token expires: 60 seconds
    ├── Process has: /tmp filesystem, no network, CPU/memory limits
    └── Provenance: [*user_123, >planner, >sandbox_executor] — full audit trail
```

This uses `TokenBuilder.attenuate()` — the existing platform primitive. Each step in the chain can only **reduce** permissions, never expand them. The provenance trail records every delegation.

#### Why This Is Safe

| Threat | Platform mechanism | How it prevents |
|:-------|:-------------------|:----------------|
| Code accesses Brain/Router | Token attenuation | Sandbox token lacks `brain:*`, `router:*` permissions |
| Code runs too long | Token TTL + Worker `timeout` | Token expires in 60s; Worker kills process at `timeout` |
| Code accesses other tenants | `allowed_tenants` enforcement | Inherited from parent, immutable |
| Code escalates privileges | `validate_attenuation_permissions()` | Attenuation can only narrow, never expand |
| Malicious code injection | Worker process isolation | Separate process, `/tmp` filesystem, no network |
| Audit evasion | `provenance` chain | Every delegation recorded: `[*user, >planner, >sandbox]` |

#### Manifest YAML Example (with code execution node)

```yaml
# Agent-generated manifest — includes both YAML topology AND code node
nodes:
  - name: research_planner
    type: llm
    model: anthropic/claude-sonnet-4-20250514
    prompt_ref: decompose_research_goal
    response_format: { type: json, schema_ref: task_dag }

  - name: data_transformer
    type: platform                            # executes in Worker sandbox
    tool_binding: worker_execute_code
    config:
      code: |
        import json
        data = json.loads(input_data)
        return {"cleaned": [r for r in data if r.get("score") > 0.5]}
      timeout: 30

  - name: web_researcher
    type: platform
    tool_binding: web_search
    config:
      max_results: 20

  - name: synthesizer
    type: llm
    model: anthropic/claude-sonnet-4-20250514
    prompt_ref: synthesize_findings

edges:
  - from: __start__
    to: research_planner
  - from: research_planner
    to: data_transformer
  - from: data_transformer
    to: web_researcher
    condition_key: needs_search
    condition_map:
      "true": web_researcher
      "false": synthesizer
  - from: web_researcher
    to: synthesizer
  - from: synthesizer
    to: __end__
```

The `platform` node with `worker_execute_code` binding compiles to a `WorkerService.ExecuteCode()` gRPC call with an attenuated token. The compiler handles attenuation automatically — the agent doesn't need to manage tokens.

### 2.2 Three-Tier Autonomy Levels

| Level | Name | What agent generates | Security | Use case |
|:------|:------|:----|:---------|:---------|
| **L1** | Template Selection | `template: X` + `overrides: {...}` | Low risk — pre-validated templates | Production default |
| **L2** | Graph Composition | Full `nodes:` + `edges:` YAML (including `worker_code` nodes) | Medium risk — schema-validated, code runs in Worker sandbox | Advanced users, research |
| **L3** | Plugin Synthesis | YAML + ephemeral plugin (full module with entry point) | Controlled risk — Worker sandbox + attenuated token + TTL | Research, development |

L2 and L3 require explicit opt-in via project manifest:
```yaml
autonomny:
  level: 3                    # Max autonomy level allowed
  code_execution: true        # Allow worker_code nodes
  max_code_timeout: 60        # Max timeout for any code execution
  require_approval: false     # Human-in-the-loop for L3 (optional)
```

### 2.3 Planner → Compiler → Executor Pipeline (open-multi-agent pattern)

Adapted from open-multi-agent's coordinator pattern:

```
Goal: "Analyze this financial report for regulatory red flags"
    ↓
Planner Agent (meta-graph)
    ├── Step 1: Parse PDF → extract text + tables           [internal_tool: document_parser]
    ├── Step 2: Classify sections by regulatory relevance    [llm: classifier]
    ├── Step 3: Deep analysis of flagged sections (parallel) [fan-out: Send()]
    ├── Step 4: Cross-reference with regulatory database     [internal_tool: brain_search]
    ├── Step 5: Synthesize findings into report              [llm: synthesizer]
    ↓
    Generates nodes[] + edges[] YAML ← validated → compiled → executed
```

The Planner is itself a manifest-driven graph (meta-graph) that uses an LLM with structured output (`response_format: json`) to emit valid manifest fragments.

### 2.4 Swarm Intelligence (MiroShark pattern)

For simulation and multi-perspective analysis tasks, the router can spawn **agent populations**:

**What we adopt from MiroShark:**
- **Entity-driven persona generation** — Each agent gets context from the knowledge graph (Brain KG) not random attributes
- **Belief-state tracking** — Agents maintain `stance`, `confidence`, `trust` that evolve across rounds
- **Cross-context bridging** — Agents in different sub-graphs see each other's outputs via shared memory (Brain episodic memory)
- **Round-based execution** — Multi-round simulation with sliding-window context retention

**What we don't adopt:**
- No Neo4j dependency — we use Brain KG (gRPC)
- No social media platform simulation — this is domain-specific, projects define their own personas
- No CAMEL-AI — our graph compiler replaces this

### 2.5 Interactive Scaling (MiroThinker pattern)

**What we adopt from MiroThinker:**
- **Context retention strategy** — `keep_tool_result: K` parameter to keep only K most recent tool outputs, preserving full reasoning trace
- **High tool-call trajectories** — Graphs that can run 200+ node executions in a single invocation (long-horizon tasks)
- **Multi-tool MCP integration** — Internal tools backed by MCP servers (already compatible with our plugin architecture)

**Manifest support needed:**
```yaml
# New graph-level settings for autonomous execution
execution:
  max_turns: 300                    # Maximum node executions per invocation
  context_retention: 5              # Keep last 5 tool outputs in context
  timeout_seconds: 600              # Hard timeout
  reflection_interval: 10           # Reflect every 10 turns (am I making progress?)
```

---

## 3. Prerequisites (What Must Exist First)

### From [Graph Compiler](./high_graph_compiler.md)

| Phase | Capability | Why needed |
|:------|:-----------|:-----------|
| P1 | `make_llm_node()` production-ready | Generated graphs must execute real LLM calls |
| P2 | `PlatformToolRegistry` | Agent needs a catalog of available capabilities to compose from |
| P2 | Per-tenant tool scoping | Agent-generated graphs must only use tools the tenant has access to |
| P3 | Config resolution + state routing | Generated graphs need workable state management |
| P4 | Template system | L1 autonomy (template selection) requires the template loader |

### From [Plugin System](./high_router_plugin_system.md)

| Phase | Capability | Why needed |
|:------|:-----------|:-----------|
| P1 | `PluginManifest` scanner | Agent must discover available plugins to select building blocks |
| P2 | `PluginContext` capability gating | Prevents agent from composing unauthorized plugin tools |

### From [Security Overlay](./high_security_mitigation.md)

- Graph validation before compilation (injection attacks via crafted node names)
- Resource limits on agent-generated graphs (max nodes, max edges, max execution time)
- Audit logging of all autonomously generated graphs

---

## 4. Implementation Phases

### Phase 7.1: Meta-Graph — Planner Agent

The Planner itself is a manifest-driven graph (dogfooding the compiler):

```yaml
# Built-in template: meta_planner.yaml
nodes:
  - name: goal_analyzer
    type: llm
    model: ${router.default_model}
    prompt_ref: analyze_goal
    response_format: { type: json, schema_ref: goal_analysis }
    
  - name: capability_discovery
    type: platform
    tool_binding: list_available_capabilities
    config:
      include_templates: true
      include_internal_tools: true
      include_plugins: true
      
  - name: graph_generator
    type: llm
    model: ${router.default_model}
    prompt_ref: generate_graph_yaml
    response_format: { type: json, schema_ref: manifest_graph }
    
  - name: graph_validator
    type: platform
    tool_binding: validate_manifest_graph
    
  - name: graph_executor
    type: platform
    tool_binding: compile_and_execute_graph
```

**New internal tools required:**

| Tool | Purpose |
|:-----|:--------|
| `list_available_capabilities` | Returns available templates, internal tools, plugins, federated tools for this tenant |
| `validate_manifest_graph` | Validates generated YAML against `ManifestGraphSchema` + security constraints |
| `compile_and_execute_graph` | Calls `build_local_graph()` and executes the result within the current session context |

### Phase 7.2: Task DAG Decomposition (open-multi-agent pattern)

Extend the Planner to produce not just a single graph, but a **DAG of sub-graphs** with dependencies:

```yaml
# Planner output: task DAG
task_dag:
  - task_id: "parse_document"
    graph_template: document_parser
    depends_on: []
    
  - task_id: "classify_sections"
    graph_template: custom
    graph_spec: { nodes: [...], edges: [...] }
    depends_on: ["parse_document"]
    
  - task_id: "analyze_regulatory_a"
    graph_template: rag_retrieval
    overrides: { retriever: { config: { collection: "regulatory" } } }
    depends_on: ["classify_sections"]
    
  - task_id: "analyze_regulatory_b"
    graph_template: rag_retrieval
    overrides: { retriever: { config: { collection: "case_law" } } }
    depends_on: ["classify_sections"]
    # ^ runs in PARALLEL with analyze_regulatory_a
    
  - task_id: "synthesize"
    graph_template: custom
    graph_spec: { nodes: [...], edges: [...] }
    depends_on: ["analyze_regulatory_a", "analyze_regulatory_b"]
```

**Execution engine:**
- `TaskDAGExecutor` reads the DAG, resolves dependencies
- Independent tasks run in parallel via `asyncio.gather()` (like open-multi-agent's `AgentPool.runParallel()`)
- Results flow between tasks via shared **Blackboard** (`WriteBlackboard`/`ReadBlackboard` — see [Flat Memory §3.1](../brain/high_flat_memory_architecture.md#31-pass-by-reference-protocol)). Sub-graph outputs written with `scope_path` + TTL, downstream tasks read by UUID reference. No Redis layer needed — Brain PostgreSQL serves as shared state with RLS isolation.
- Failed tasks cascade to dependents (mark as `skipped`, not `failed`)

### Phase 7.3: Reflection & Re-planning

After execution (or mid-execution at `reflection_interval`), the Planner Agent can:

1. **Evaluate progress** — Did the sub-graphs produce expected outputs?
2. **Re-plan** — Generate new/modified sub-graphs for the remaining tasks
3. **Escalate** — If stuck after N reflection cycles, surface to user with partial results

This is the "interactive scaling" concept from MiroThinker: the agent adapts its execution strategy based on intermediate results.

### Phase 7.4: Ephemeral Plugin Synthesis (L3 Autonomy)

When the agent needs a capability that doesn't exist in the registry:

1. Agent identifies the gap ("I need to parse DICOM medical images but no tool exists")
2. Agent generates a `plugin.yaml` + `plugin.py` for the missing capability
3. Router sends code to `WorkerService.ExecuteCode()` with an **attenuated token**:
   - `permissions: ["worker:execute"]` — stripped of all other capabilities
   - `ttl_s: 60` — short-lived, auto-expires
   - `agent_id: "ephemeral_plugin_{hash}"` — unique per synthesized plugin
   - `provenance: [*user, >planner, >plugin_synthesizer, >ephemeral_plugin]` — full audit chain
4. Worker executes code in isolated process (separate PID, `/tmp` filesystem, resource limits)
5. If successful → registered as ephemeral tool (session-scoped, not persisted)
6. Manifest YAML references the new tool by `tool_binding` name

**Security — entirely platform-native:**

| Layer | Mechanism | Enforced by |
|:------|:----------|:------------|
| Permission | `attenuate(permissions=["worker:execute"])` | `TokenBuilder` (core) |
| Time | `attenuate(ttl_s=60)` — 60-second max | `ContextToken.is_expired()` |
| Tenant | `allowed_tenants` inherited, immutable | `ContextToken.can_access_tenant()` |
| Audit | `provenance` chain — every delegation recorded | `TokenBuilder.attenuate()` |
| Process | Separate PID, no shared memory with Router | `WorkerService.ExecuteCode()` |
| Approval | Optional human-in-the-loop before execution | Project manifest `require_approval: true` |

No ad-hoc sandboxing is needed — the platform's existing security primitives (`ContextToken`, `Worker`, `Shield`) provide defense-in-depth.

### Phase 7.5: Swarm Execution Mode

For tasks requiring multi-perspective analysis:

```yaml
# Project manifest
router:
  graph:
    template: swarm_simulation
    config:
      persona_source: brain_kg          # Generate personas from knowledge graph
      rounds: 10
      agents_per_round: 20
      belief_tracking: true
      context_retention: 3              # Sliding window: keep last 3 rounds
      cross_agent_visibility: true      # Agents see other agents' outputs
```

This compiles to a graph with:
- `persona_generator` node (queries Brain KG for entities → generates diverse agent personas)
- `round_executor` node (fan-out via `Send()` to run all agents in parallel)
- `belief_updater` node (updates stance/confidence/trust based on round results)
- `round_synthesizer` node (compacts old rounds into summaries — context retention)
- Conditional loop: `rounds_remaining > 0 → round_executor` (back edge)

---

## 5. Compatibility Verification

### Current Architecture ✓

| Requirement | Current support | Gap |
|:-----------|:---------------|:----|
| YAML graph definition | ✅ `build_local_graph()` accepts `nodes[]` + `edges[]` | None |
| Conditional edges | ✅ `condition_key` + `condition_map` | None |
| Security wrapping | ✅ `make_secure_node()` on every node | None |
| Plugin registry | ✅ `PluginManifest` + `PluginContext` | Need `list_capabilities()` API |
| Schema validation | ⚠️ Partial | Need `ManifestGraphSchema` Pydantic model |
| Fan-out parallelism | ⚠️ Planned (Phase 6 `Send()`) | Not yet implemented |
| Loop/back edges | ⚠️ Conditional edges exist but no explicit loop support | Need `max_iterations` guard |
| Long-horizon execution | ❌ | Need `max_turns` + `context_retention` config |
| Task DAG orchestration | ❌ | New component: `TaskDAGExecutor` |
| Worker code execution | ⚠️ `ExecuteCode` gRPC endpoint exists (stub) | Need sandbox implementation in Worker |
| Token attenuation | ✅ `TokenBuilder.attenuate()` with provenance | None |
| Ephemeral plugin synthesis | ❌ | New: session-scoped tool registration → Worker execution |

### What NOT to Change in Current Architecture

- **Graph Compiler remains YAML→StateGraph** — this plan adds a layer ABOVE, not replaces
- **Plugin system stays capability-based** — agents compose from the catalog, they don't bypass security
- **ContextToken remains SPOT** — generated graphs still enforce tenant isolation
- **Token attenuation is the ONLY security boundary** — no custom sandbox logic; use `TokenBuilder.attenuate()` + `Worker.ExecuteCode()`
- **No code execution in Router process** — all generated Python goes through Worker gRPC

---

## 6. Risk Analysis

| Risk | Severity | Mitigation |
|:-----|:---------|:-----------|
| LLM generates invalid YAML | Medium | Schema validation + fallback to template selection |
| Infinite loops in generated graphs | High | `max_turns` hard limit + `reflection_interval` + loop detection |
| Privilege escalation via crafted nodes | Critical | `make_secure_node()` on ALL nodes + tenant-scoped tool catalog |
| Generated code accesses platform services | Critical | Token attenuation: `permissions=["worker:execute"]` strips all other access |
| Generated code runs indefinitely | High | `attenuate(ttl_s=60)` + Worker process timeout — dual enforcement |
| Generated code accesses wrong tenant | Critical | `allowed_tenants` immutable through attenuation chain |
| Resource exhaustion (L3 plugins) | High | Worker process limits: CPU, memory, `/tmp` filesystem |
| Audit evasion | Medium | `provenance` chain records every token delegation — immutable |
| Cost explosion (long trajectories) | Medium | Per-session token budget + cost tracking in observability |

---

## 7. Execution Dependencies

```mermaid
graph TD
    GC[Graph Compiler P1-P3] --> P71[Phase 7.1: Meta-Graph Planner]
    PS[Plugin System P1-P2] --> P71
    SO[Security Overlay] --> P71
    GC6[Graph Compiler P6: Fan-out] --> P72[Phase 7.2: Task DAG]
    P71 --> P72
    P72 --> P73[Phase 7.3: Reflection]
    P73 --> P74[Phase 7.4: Plugin Synthesis]
    P73 --> P75[Phase 7.5: Swarm Mode]
    
    style GC fill:#f9f,stroke:#333
    style PS fill:#f9f,stroke:#333
    style SO fill:#f9f,stroke:#333
```

All phases are blocked by Graph Compiler P1–P3 completion. Phase 7.2 additionally requires P6 (fan-out via `Send()`). Phases 7.4 and 7.5 can proceed independently after 7.3.


# ==========================================================================
# FILE: docs/plans/router/high_autonomous_model_distillation.md
# ==========================================================================

# Autonomous Model Distillation — Teacher-Student LoRA Pipeline

**Status**: 📋 Planning
**Priority**: High
**Blast Radius**: High (Router, Worker, Brain, Workshop)
**Date**: 2026-04-13

**Master Plan:** [Unified Graph Architecture](./high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Router: Graph Compiler](./high_graph_compiler.md) — `type: llm` node type; `model_registry.create_llm()`; model selection per-node
- [Brain: Flat Memory Architecture](../brain/high_flat_memory_architecture.md) — `agent_experiences` Q-values as training signal; experience lifecycle states
- [Worker: Ephemeral Sandboxes](../worker/high_worker_sandboxes.md) — GPU-isolated sandbox for Unsloth training runs
- [Router: Drop LangChain](./high_drop_langchain.md) — Native SDK prerequisite for direct vLLM/OpenAI-compatible inference
- [Workshop: Pipeline Factory](../workshop/high_pipeline_factory_and_compiler.md) — AgentBlueprint mutation after LoRA creation

**External References:**
- [Unsloth](https://github.com/unslothai/unsloth) — 2× faster LoRA fine-tuning, 60% VRAM reduction
- [STaR: Self-Taught Reasoner](https://arxiv.org/abs/2203.14465) — Bootstrapped reasoning via self-generated rationales
- [vLLM LoRA Hot-Swap](https://docs.vllm.ai/en/latest/features/lora.html) — Runtime adapter multiplexing on single GPU

---

## 1. Vision

The current architecture treats LLM selection as a **static manifest property** — a human writes `model: openai/gpt-5-mini` in the YAML, and every invocation of that node calls the same external API at the same cost. There is no mechanism to:

1. **Learn from success** — high-Q experiences in Flat Memory prove that a specific pattern works, but the model cannot internalize it.
2. **Reduce cost over time** — the 1000th product classification costs the same as the first.
3. **Run locally** — all inference depends on external API availability and pricing whims.

Autonomous Model Distillation inverts this: the platform **compiles its best experiences into neural weights**. A small, local model (Gemma 4 + LoRA adapter) replaces the expensive teacher (GPT-5) for proven tasks, while the teacher remains on standby for novel situations.

### End State

```
┌────────────────────────────────────────────────────────────────────┐
│                   Distillation Cycle (Continuous)                   │
│                                                                    │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐    │
│  │ Teacher  │    │ Brain    │    │ Worker   │    │ Router   │    │
│  │ (GPT-5)  │───▶│ (Flat    │───▶│ (Unsloth │───▶│ (vLLM    │    │
│  │ solves   │    │  Memory) │    │  LoRA    │    │  Hot-Swap │    │
│  │ task     │    │ Q≥0.9    │    │  train)  │    │  serve)   │    │
│  └────┬─────┘    └──────────┘    └──────────┘    └────┬─────┘    │
│       │                                               │          │
│       │              Fallback on failure               │          │
│       ◀───────────────────────────────────────────────┘          │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
```

**Key constraints:**
- Router **never trains** — it only infers. Training happens exclusively in Worker GPU sandboxes.
- LoRA adapters are immutable artifacts stored in R2/S3, versioned and addressable by UUID.
- A single base model (e.g., Gemma 4 27B) serves **all** adapters via vLLM's LoRA multiplexing — one GPU, many agents.
- Fallback to teacher is **invisible to the user** — the system self-heals.

---

## 2. Architecture

### 2.1 Distillation Pipeline (Teacher → Student)

```
Phase 1: Teacher Generates Ground Truth
  Router graph executes with expensive model (teacher)
  ├── Task succeeds → RecordExperience(q_action=0.9+)
  ├── User confirms in View → status='confirmed', q_composite ≥ 0.9
  └── Stored in agent_experiences with full I/O trace
      ⚠ action_data JSONB contains the FULL domain context that was in the LLM prompt:
        product names, brands, prices, candidates, medical records, etc.
        This IS a copy of business data — RLS + PII scanning are mandatory.

Phase 2: Dataset Synthesis (Worker nightly)
  memory_synthesis workflow (Phase D from Flat Memory) triggers:
  ├── Query: SELECT * FROM agent_experiences
  │     WHERE q_composite ≥ 0.9
  │       AND status IN ('active', 'confirmed')
  │       AND graph_name = 'gardener_classify'
  │       AND NOT used_in_training  -- avoid double-counting
  │     ORDER BY q_composite DESC LIMIT 5000
  ├── Format: each experience → JSONL training pair
  │     {"instruction": <compressed_prompt>, "output": <teacher_response>}
  ├── STaR Self-Enhancement (optional):
  │     LLM generates chain-of-thought rationale for each pair
  │     Pairs with incorrect rationale → discarded
  └── Output: versioned dataset artifact in R2
        s3://brain-artifacts/{tenant}/{graph_name}/dataset_v{N}.jsonl

Phase 3: LoRA Training (Worker GPU sandbox)
  Worker.StartWorkflow("lora_distillation"):
  ├── Downloads dataset from R2
  ├── Provisions GPU sandbox (Unsloth runtime)
  ├── Training config:
  │     base_model: "google/gemma-4-27b-it"
  │     lora_rank: 16
  │     lora_alpha: 32
  │     lora_target_modules: ["q_proj", "k_proj", "v_proj", "o_proj"]
  │     epochs: 3
  │     learning_rate: 2e-4
  │     max_seq_length: 4096
  │     batch_size: 4
  │     gradient_accumulation: 4
  ├── Validation split: 10% holdout, eval loss tracked
  ├── Output: LoRA adapter (.safetensors + adapter_config.json)
  └── Upload to R2 as immutable artifact:
        s3://brain-artifacts/{tenant}/{graph_name}/lora_v{N}/
          ├── adapter_model.safetensors
          ├── adapter_config.json
          ├── training_metrics.json
          └── manifest.yaml     ← metadata (base_model, dataset_version, eval_loss, created_at)

Phase 4: Hot-Swap & Serve (Router + vLLM)
  Workshop updates AgentBlueprint:
  ├── Modifies graph manifest node:
  │     model: "local/gemma-4-27b-it"
  │     lora_adapter: "s3://brain-artifacts/.../lora_v{N}/"
  │     fallback_model: "openai/gpt-5-mini"
  ├── Router atomic graph reload (Graph Compiler §3.5)
  └── vLLM loads adapter on first request (hot-swap)
```

### 2.2 Router Model Selection — Distilled-First Strategy

The Graph Compiler's `make_llm_node()` gains a new selection mode: **distilled-first with automatic fallback**.

```yaml
# In graph manifest node:
- name: classifier
  type: llm
  model: local/gemma-4-27b-it          # primary: local distilled model
  lora_adapter: "lora://gardener_classify/v3"  # LoRA artifact reference
  fallback_model: openai/gpt-5-mini     # teacher model (automatic fallback)
  fallback_triggers:                     # when to escalate to teacher
    - json_parse_failure                 # invalid structured output
    - confidence_below: 0.6             # model's self-reported confidence
    - hallucination_detected: true       # Shield.Scan detects hallucination markers
  config:
    temperature: 0.1
    max_tokens: 2000
    response_format: json
```

**Execution flow in `make_llm_node()`:**
```
1. Try primary model (local/gemma-4-27b-it + LoRA)
   │
   ├── Success → return response, RecordExperience(q_action=0.8)
   │
   └── Trigger matched (invalid JSON / low confidence / hallucination)
       │
       ├── Log fallback event (Langfuse + Brain)
       ├── Call fallback_model (openai/gpt-5-mini)
       ├── RecordExperience for fallback (q_action=0.95)
       ├── RecordExperience for primary (q_action=-0.3)  ← negative signal
       └── Return teacher response (user sees no difference)
```

**Key: The fallback itself generates new training data.** Every teacher intervention on a failed distilled call becomes a high-Q experience that feeds the next training cycle. The system literally learns from its own mistakes.

### 2.3 Data Residency & What Gets Stored Where

The distillation pipeline touches three distinct storage layers. It is critical to understand that **domain data de-facto duplicates into Brain** through experience recording:

```
┌─────────────────────────────────────────────────────────────────────────┐
│ WHERE DATA LIVES                                                       │
│                                                                         │
│  Commerce PIM (Django/PostgreSQL)         Brain (Flat Memory PostgreSQL)│
│  ┌─────────────────────────┐              ┌───────────────────────────┐ │
│  │ Products, brands, prices│              │ agent_experiences         │ │
│  │ Dealer imports, matches │─── LLM ────▶│   action_data: {          │ │
│  │ Categories, attributes  │   prompt     │     input: <full product  │ │
│  │                         │              │       context from prompt>│ │
│  │ AUTHORITATIVE SOURCE    │              │     output: <LLM response>│ │
│  └─────────────────────────┘              │   }                       │ │
│                                           │   ⚠ THIS IS REAL          │ │
│                                           │     BUSINESS DATA          │ │
│                                           └───────────┬───────────────┘ │
│                                                       │                 │
│  R2/S3 Object Storage                                 │ synthesize      │
│  ┌──────────────────────────────────────┐              │                 │
│  │ brain-artifacts/{tenant}/            │              │                 │
│  │   ├── datasets/                      │◀─── JSONL ──┘                 │
│  │   │   └── gardener_classify_v3.jsonl │  (instruction/output pairs)   │
│  │   └── lora/                          │                               │
│  │       └── gardener_classify_v3/      │                               │
│  │           ├── adapter_model.safetensors  (~100-200MB)                │
│  │           ├── adapter_config.json     │                               │
│  │           ├── tokenizer_config.json   │                               │
│  │           ├── training_metrics.json   │                               │
│  │           └── manifest.yaml          │                               │
│  │                                      │                               │
│  │ PORTABLE: standard HuggingFace PEFT  │                               │
│  │ No ContextUnity dependency           │                               │
│  └──────────────────────────────────────┘                               │
│                                                                         │
│  Brain PostgreSQL (metadata only)                                       │
│  ┌──────────────────────────────────────┐                               │
│  │ model_artifacts table                │                               │
│  │   storage_uri → points to R2/S3      │                               │
│  │   checksum, eval metrics, status     │                               │
│  │   NO WEIGHTS STORED IN POSTGRES      │                               │
│  └──────────────────────────────────────┘                               │
└─────────────────────────────────────────────────────────────────────────┘
```

**Important**: `action_data` in `agent_experiences` contains the **full LLM prompt context** — product names, brands, prices, candidate lists, medical records, or whatever domain data was passed to the LLM node. This is functionally a copy of business data. Consequences:

1. **RLS is mandatory** — `agent_experiences` has tenant-level row security. Without it, tenant A's product catalog leaks to tenant B.
2. **PII scanning is mandatory** — `Zero.ScanPII()` runs before experience recording (Flat Memory Phase C.4). Medical data, personal names, phone numbers are redacted or rejected.
3. **Dataset synthesis inherits these protections** — the JSONL dataset is built from already-filtered experiences. An additional `Zero.ScanPII()` pass runs during `synthesize_training_dataset` as a defense-in-depth measure.
4. **LoRA weights are opaque** — the trained `.safetensors` file does not contain extractable training examples. The knowledge is encoded in weight deltas, not in retrievable text. However, membership inference attacks are theoretically possible, so tenant isolation of adapters remains critical.

### 2.4 LoRA Artifact Model

LoRA adapters are first-class artifacts in the ContextUnity ecosystem, stored and versioned like Context Seeds (Flat Memory §3.6).

```sql
-- New table in Brain (metadata only — weights live in R2/S3)
CREATE TABLE IF NOT EXISTS model_artifacts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       TEXT NOT NULL,
    
    -- Identity
    artifact_type   TEXT NOT NULL DEFAULT 'lora_adapter'
                    CHECK (artifact_type IN ('lora_adapter', 'full_checkpoint', 'dataset', 'evaluation')),
    name            TEXT NOT NULL,           -- "gardener_classify_v3"
    version         INTEGER NOT NULL,
    
    -- Provenance
    base_model      TEXT NOT NULL,           -- "google/gemma-4-27b-it"
    graph_name      TEXT NOT NULL,           -- which graph this was trained for
    dataset_id      UUID REFERENCES model_artifacts(id),
    training_config JSONB NOT NULL,          -- full Unsloth config snapshot
    
    -- Quality
    eval_loss       DOUBLE PRECISION,
    eval_accuracy   DOUBLE PRECISION,
    holdout_pass_rate DOUBLE PRECISION,      -- % of holdout set answered correctly
    teacher_match_rate DOUBLE PRECISION,     -- % agreement with teacher on same inputs
    
    -- Storage (weights in R2/S3, NOT in PostgreSQL)
    storage_uri     TEXT NOT NULL,           -- "s3://brain-artifacts/{tenant}/..."
    size_bytes      BIGINT,
    checksum_sha256 TEXT NOT NULL,
    
    -- Lifecycle
    status          TEXT NOT NULL DEFAULT 'training'
                    CHECK (status IN ('training', 'validating', 'active', 
                                      'deployed', 'deprecated', 'failed')),
    deployed_at     TIMESTAMPTZ,
    deprecated_at   TIMESTAMPTZ,
    deprecation_reason TEXT,
    
    -- Spatial + temporal
    scope_path      LTREE NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    
    UNIQUE (tenant_id, name, version)
);
CREATE INDEX model_artifacts_tenant_name ON model_artifacts (tenant_id, name);
CREATE INDEX model_artifacts_status ON model_artifacts (status) WHERE status IN ('active', 'deployed');
CREATE INDEX model_artifacts_scope ON model_artifacts USING GIST (scope_path);
```

**LoRA URI scheme**: `lora://{name}/v{version}` resolves to the `model_artifacts` table, then to `storage_uri`.

### 2.5 Export & Portability

LoRA adapters are **standard HuggingFace PEFT artifacts** — `.safetensors` + `adapter_config.json`. They have **zero dependency on ContextUnity** and work with any compatible inference runtime.

**Export methods:**

```bash
# 1. Direct download from R2/S3 (ops-level)
aws s3 cp s3://brain-artifacts/traverse/lora/gardener_classify_v3/ ./export/ --recursive
# Result: ~100-200MB directory with adapter_model.safetensors + config

# 2. Workshop CLI (user-level)
contextworkshop export-adapter \
  --tenant traverse \
  --adapter "lora://gardener_classify/v3" \
  --output ./export/ \
  --include-dataset          # optionally include training JSONL

# 3. MCP tool (agent-level)
brain.export_model_artifact(
    artifact_id="uuid-...",
    dest="/local/path/",
    include_dataset=False
)
```

**Cross-environment compatibility:**

| Runtime | How to use exported LoRA | Command |
|:--------|:------------------------|:--------|
| **vLLM** | Native LoRA support | `vllm serve gemma-4 --enable-lora --lora-modules matcher=./export/` |
| **Unsloth** | Native (same format as training) | `model.load_adapter("./export/")` |
| **HuggingFace PEFT** | Native (standard PEFT format) | `PeftModel.from_pretrained(base, "./export/")` |
| **Ollama** | Convert to GGUF first | `convert_lora_to_gguf.py ./export/ --output matcher.gguf` |
| **llama.cpp** | Convert to GGUF first | `./llama-server --model gemma.gguf --lora matcher.gguf` |
| **TGI** | Native LoRA support | `--lora-adapters matcher=./export/` |

The adapter is a **self-contained, portable artifact**. A tenant can export their trained LoRA adapter, run it on their own hardware with zero ContextUnity infrastructure, or share it with another organization as a file.

### 2.6 LoRA as Shareable Knowledge (Context Seeds Extension)

LoRA adapters are **portable knowledge** — a distilled model's weights encode domain expertise that can be shared between agents and even between tenants.

```yaml
# Future: LoRA sharing via Context Seeds
brain:
  seeds:
    - id: "commerce_matcher_lora"
      version: 3
      type: "lora_adapter"
      source: "lora://gardener_classify/v3"
      scope_path: "commerce.matching"
      sharing_policy:
        visibility: "ecosystem"            # tenant-private | ecosystem | public
        require_attribution: true
        allow_derivative: true             # can other tenants retrain on top?
```

**Agent-to-agent weight exchange**: In the future, when one tenant's Commerce agent reaches high Q-values for product classification, the trained LoRA adapter can be published as a Context Seed. Other tenants' agents can:
1. **Import** — use it as-is (zero training cost)
2. **Stack** — train their own LoRA on top (additive specialization)
3. **Evaluate** — run the shared adapter against their holdout set before trusting it

This transforms the platform from individual learning to **collective intelligence** — each tenant's experience improves the ecosystem.

---

## 3. Integration Points

### 3.1 Router: Graph Compiler Extension

**Changes to `make_llm_node()` (Graph Compiler Phase 1.1):**

1. New node config fields:
   ```yaml
   lora_adapter: "lora://name/vN"        # optional: LoRA artifact reference
   fallback_model: "provider/model"       # optional: teacher model for fallback
   fallback_triggers:                     # optional: conditions for escalation
     - json_parse_failure
     - confidence_below: 0.6
     - hallucination_detected: true
   ```

2. `model_registry.create_llm()` extended to accept `lora_adapter` parameter:
   - If model starts with `local/` → route to vLLM-compatible endpoint
   - vLLM receives `lora_name` in request headers → hot-swaps adapter
   - If model starts with standard provider prefix → existing behavior (no change)

3. Fallback wrapper inserted by compiler when `fallback_model` is declared:
   ```python
   async def distilled_with_fallback(state, config):
       try:
           result = await primary_llm(state, config)
           if check_triggers(result, fallback_triggers):
               raise DistillationFallbackError(trigger=matched_trigger)
           record_experience(action="distilled_success", q_action=0.8)
           return result
       except (DistillationFallbackError, LLMExecutionError):
           record_experience(action="distilled_failure", q_action=-0.3)
           result = await fallback_llm(state, config)
           record_experience(action="teacher_rescue", q_action=0.95)
           return result
   ```

### 3.2 Brain: Flat Memory as Training Signal

**Dependencies from Flat Memory Architecture:**

| Flat Memory Component | Distillation Use |
|:---------------------|:----------------|
| `agent_experiences` (§3.2) | Training data source — Q≥0.9 experiences become dataset pairs |
| Q-value lifecycle (§3.2) | Training quality filter — only `confirmed` or `active` with high-Q used |
| Pipeline Outcome Resolver (§3.2 Reward Signal) | Delayed ground truth — Commerce match scores validate distilled model quality |
| Experience `client_id` (§3.2) | Dataset dedup — group experiences by client_id to avoid overfitting on repeated inputs |
| Synthesis trigger modes (§3.4) | Dataset synthesis can be `threshold`-triggered (N new high-Q experiences since last training) |

**New Brain RPCs:**

```protobuf
// Query training-eligible experiences
// Request: {tenant_id, graph_name, min_q: 0.9, status: ['active', 'confirmed'], exclude_trained: true, limit: 5000}
// Response: stream of experiences with full I/O trace
rpc QueryTrainingExperiences(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);

// CRUD for model_artifacts table
rpc RegisterModelArtifact(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
rpc GetModelArtifact(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
rpc UpdateModelArtifactStatus(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
rpc ListModelArtifacts(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
```

### 3.3 Worker: GPU-Isolated Training Sandbox

**Extension of Worker Sandboxes (high_worker_sandboxes.md):**

Training is a **Temporal workflow** that runs in a GPU-provisioned sandbox:

```python
@workflow.defn
class LoRADistillationWorkflow:
    """Distill teacher knowledge into a LoRA adapter."""
    
    @workflow.run
    async def run(self, params: DistillationParams) -> DistillationResult:
        # 1. Synthesize dataset from Brain experiences
        dataset = await workflow.execute_activity(
            "synthesize_training_dataset",
            args=[params.tenant_id, params.graph_name, params.min_q],
            start_to_close_timeout=timedelta(minutes=10),
        )
        
        if dataset.sample_count < params.min_samples:
            return DistillationResult(status="insufficient_data", samples=dataset.sample_count)
        
        # 2. Optional: STaR self-enhancement via Router callback
        if params.star_enabled:
            dataset = await workflow.execute_activity(
                "star_rationale_generation",
                args=[dataset],
                start_to_close_timeout=timedelta(minutes=30),
            )
        
        # 3. Train LoRA in GPU sandbox
        adapter = await workflow.execute_activity(
            "train_lora_adapter",
            args=[dataset, params.training_config],
            start_to_close_timeout=timedelta(hours=2),
            task_queue="gpu-training",  # dedicated GPU worker pool
        )
        
        # 4. Validate on holdout set
        validation = await workflow.execute_activity(
            "validate_adapter",
            args=[adapter, dataset.holdout],
            start_to_close_timeout=timedelta(minutes=30),
        )
        
        if validation.pass_rate < params.min_pass_rate:
            await workflow.execute_activity(
                "update_artifact_status",
                args=[adapter.artifact_id, "failed", f"pass_rate={validation.pass_rate}"],
            )
            return DistillationResult(status="validation_failed", metrics=validation)
        
        # 5. Deploy: update manifest via Workshop
        await workflow.execute_activity(
            "deploy_adapter",
            args=[adapter, params.graph_name, params.target_node],
            start_to_close_timeout=timedelta(minutes=5),
        )
        
        return DistillationResult(status="deployed", artifact_id=adapter.artifact_id)
```

**Sandbox runtime:**
- `Sandlock` (Linux GPU passthrough) or `Firecracker` (GPU-enabled microVM)
- Unsloth installed in sandbox container image
- GPU: NVIDIA A10G (24GB) sufficient for 27B model with LoRA rank 16
- Memory limit: 32GB system RAM + 24GB VRAM
- Network: egress to R2/S3 only (download base model + upload adapter)
- Timeout: 2 hours hard limit per training run
- Cleanup: sandbox destroyed unconditionally after training

### 3.4 Workshop: AgentBlueprint Mutation

After successful training, Workshop updates the graph manifest:

```python
# Post-training deployment activity
async def deploy_adapter(adapter: TrainedAdapter, graph_name: str, node_name: str):
    # 1. Read current project manifest
    manifest = await workshop.read_project_manifest(adapter.tenant_id)
    
    # 2. Find target node in graph
    graph = manifest.router.graph[graph_name]
    node = next(n for n in graph.nodes if n.name == node_name)
    
    # 3. Update node config
    node.model = f"local/{adapter.base_model}"
    node.lora_adapter = f"lora://{adapter.name}/v{adapter.version}"
    node.fallback_model = node.model  # current model becomes fallback
    node.fallback_triggers = [
        "json_parse_failure",
        {"confidence_below": 0.6},
        {"hallucination_detected": True},
    ]
    
    # 4. Write back and trigger Router hot-reload
    await workshop.update_project_manifest(manifest)
    # Router's atomic graph reload (Graph Compiler §3.5) picks up the change
```

### 3.5 vLLM Serving Configuration

```yaml
# Infrastructure: vLLM deployment (in project's infra config)
inference:
  engine: vllm
  base_models:
    - name: "google/gemma-4-27b-it"
      gpu_memory_utilization: 0.85
      max_lora_rank: 32
      enable_lora: true
      max_loras: 8                     # up to 8 adapters loaded simultaneously
      lora_extra_vocab_size: 0
      dtype: bfloat16
      tensor_parallel_size: 1          # single GPU
  endpoint: "http://localhost:8000/v1"  # OpenAI-compatible API
```

**Router integration**: `model_registry.create_llm()` detects `local/` prefix → creates OpenAI-compatible client pointing at vLLM endpoint, with `extra_body={"lora_name": resolved_adapter_name}`.

---

## 4. Manifest Configuration

### 4.1 Distillation Pipeline in Project Manifest

```yaml
# In contextunity.project.yaml:
pipeline:
  memory: true
  distillation:
    enabled: true
    trigger: "threshold"                   # schedule | threshold | manual
    trigger_threshold: 200                 # new high-Q experiences since last training
    
    defaults:
      base_model: "google/gemma-4-27b-it"
      min_q_threshold: 0.9
      min_samples: 100
      min_pass_rate: 0.85
      star_enabled: false                  # STaR self-enhancement
      
      training_config:
        lora_rank: 16
        lora_alpha: 32
        epochs: 3
        learning_rate: 2e-4
        batch_size: 4
    
    # Per-graph distillation overrides. This is not `router.graph`.
    graph_overrides:
      gardener_classify:
        min_samples: 50                    # lower threshold for this graph
        star_enabled: true                 # enable STaR for classification
        target_node: "classifier"          # which LLM node gets the adapter
      
      medical_analyzer:
        enabled: false                     # opt-out: too sensitive for auto-training

worker:
  workflows:
    - workflow_type: "lora_distillation"
      task_queue: "gpu-training"
      router_callbacks:
        - node_type: "llm"
          model: "anthropic/claude-haiku"
          prompt_ref: "star_rationale"
          max_calls: 5000
          required_scope: "router:execute_node"
  schedules:
    - id: "distillation-check"
      workflow_type: "lora_distillation"
      cron: "0 4 * * *"                   # check daily at 4 AM
      timezone: "UTC"
```

### 4.2 Project-Specific Strategy

| Project | Strategy | Rationale |
|:--------|:---------|:----------|
| **Commerce (Gardener)** | `distillation: enabled: true, trigger: threshold:200` | Product classification is repetitive; 1000s of similar items. Perfect for distillation. High ROI. |
| **NSZU (Med)** | `distillation: enabled: false` | Medical analysis requires maximum accuracy. Risk of hallucination too high for auto-distilled models. Teacher-only. |
| **PinkPony (News)** | `distillation: enabled: true, trigger: schedule` | Content generation benefits from style consistency. But low volume — schedule-based is sufficient. |
| **RAG (Generic)** | `distillation: enabled: true, graphs: {rag_intent_classifier: {min_samples: 200}}` | Intent classification is a perfect distillation target. Synthesis remains teacher-only. |

---

## 5. Security & Safety

| Concern | Mitigation |
|:--------|:----------|
| **Domain data in experiences** | `action_data` is encrypted at rest via `Shield.Encrypt()` before INSERT ([Flat Memory Phase H](../brain/high_flat_memory_architecture.md)). Only `action_data_summary` (structural metadata) and `context_summary` stored as plaintext. DBA sees encrypted blobs, not business data. |
| **Dataset synthesis decryption** | `synthesize_training_dataset` Worker activity calls `Shield.Decrypt()` for each experience. Requires valid ContextToken with matching `tenant_id`. Decrypted data exists only in Worker sandbox RAM during synthesis — never written to disk unencrypted. |
| **JSONL dataset on R2/S3** | Training datasets contain decrypted domain data (product names, etc.). R2/S3 SSE (Server-Side Encryption) is mandatory. Bucket policy: tenant-scoped prefix isolation. Dataset lifecycle: auto-delete after 90 days or after 2 successful training iterations (whichever comes first). |
| **Poisoned training data** | Only experiences with `status IN ('active', 'confirmed')` and `q_composite ≥ 0.9` qualify. Confirmed (human-reviewed) experiences weighted 1.2× in dataset. |
| **Model weight tampering** | Adapters stored with `checksum_sha256`. Router validates checksum before loading. Mismatch → reject adapter, fallback to teacher. |
| **GPU sandbox escape** | Sandlock/Firecracker isolation. No host filesystem access. Egress limited to R2/S3. GPU passthrough does not expose host memory. |
| **Hallucination leak** | `fallback_triggers` catch invalid outputs before user sees them. Shield.Scan runs on distilled output. Hallucination → automatic teacher escalation. |
| **PII in training data** | `Zero.ScanPII()` applied twice: (1) at experience recording time (Flat Memory C.4), (2) during dataset synthesis. Defense-in-depth — double filtering. |
| **Membership inference** | LoRA weights don't contain extractable text, but membership inference attacks are theoretically possible. Tenant isolation of adapters is mandatory. Shared adapters (Phase 6) require explicit opt-in. |
| **Stale adapters** | If Q-values for a graph's experiences drop below threshold (new data distribution), the synthesis workflow marks adapter as `deprecated` and reverts to teacher. |
| **Tenant isolation** | `model_artifacts` table has RLS. Adapters are tenant-scoped. Sharing requires explicit Context Seed publication. |
| **Dataset export control** | `export-adapter --include-dataset` is an admin-only operation. Datasets contain domain data and are subject to the same access controls as the source experiences. |

---

## 6. Implementation Phases

### Phase 1: Model Artifact Storage
*Depends on: [Flat Memory Phase A](../brain/high_flat_memory_architecture.md)*
- [ ] **1.1** Create `model_artifacts` table + indexes + RLS policies
- [ ] **1.2** Implement `RegisterModelArtifact` / `GetModelArtifact` / `UpdateModelArtifactStatus` / `ListModelArtifacts` Brain RPCs
- [ ] **1.3** Implement `lora://` URI scheme resolution in Router `model_registry`
- [ ] **1.4** R2/S3 storage integration for artifact upload/download
- [ ] **1.5** Tests: artifact CRUD, URI resolution, tenant isolation

### Phase 2: Dataset Synthesis
*Depends on: Phase 1 + [Flat Memory Phase B](../brain/high_flat_memory_architecture.md)*
- [ ] **2.1** Implement `QueryTrainingExperiences` RPC (filtered by Q-value, status, graph_name, not-yet-trained)
- [ ] **2.2** Implement `synthesize_training_dataset` Worker activity: query experiences → format JSONL → upload to R2
- [ ] **2.3** Implement STaR rationale generation activity (optional, via Router callback)
- [ ] **2.4** Dataset versioning: each training run creates a new dataset version
- [ ] **2.5** Tests: dataset generation, dedup, PII filtering, STaR enhancement

### Phase 3: LoRA Training Pipeline
*Depends on: Phase 2 + [Worker Sandboxes](../worker/high_worker_sandboxes.md)*
- [ ] **3.1** Create GPU sandbox container image with Unsloth + base model weights
- [ ] **3.2** Implement `train_lora_adapter` Worker activity (GPU sandbox, Unsloth training, adapter upload)
- [ ] **3.3** Implement `validate_adapter` Worker activity (holdout evaluation, teacher comparison)
- [ ] **3.4** Implement `LoRADistillationWorkflow` Temporal workflow (orchestrates 2.2 → 3.2 → 3.3 → deploy)
- [ ] **3.5** Implement trigger modes: `schedule` (cron), `threshold` (experience count), `manual` (MCP tool)
- [ ] **3.6** Tests: end-to-end training workflow with mock GPU, validation gates

### Phase 4: Router Distilled-First Inference
*Depends on: Phase 1 + [Graph Compiler Phase 1](./high_graph_compiler.md)*
- [ ] **4.1** Extend `make_llm_node()` with `lora_adapter` and `fallback_model` config
- [ ] **4.2** Implement `distilled_with_fallback` wrapper in compiler
- [ ] **4.3** Extend `model_registry.create_llm()` to support `local/` prefix → vLLM endpoint + LoRA header
- [ ] **4.4** Implement fallback triggers: `json_parse_failure`, `confidence_below`, `hallucination_detected`
- [ ] **4.5** Implement fallback experience recording (negative signal for distilled, positive for teacher)
- [ ] **4.6** Tests: fallback scenarios, experience recording, vLLM integration

### Phase 5: Deployment Automation
*Depends on: Phase 3 + Phase 4 + [Workshop Pipeline Factory](../workshop/high_pipeline_factory_and_compiler.md)*
- [ ] **5.1** Implement `deploy_adapter` activity: update graph manifest node → trigger Router hot-reload
- [ ] **5.2** Implement automatic adapter deprecation when Q-values drop
- [ ] **5.3** View dashboard: Model Artifacts Browser (training history, eval metrics, deployment status)
- [ ] **5.4** MCP tools: `list_adapters(tenant)`, `deploy_adapter(id)`, `deprecate_adapter(id)`, `trigger_distillation(graph_name)`
- [ ] **5.5** Tests: deployment lifecycle, deprecation triggers, View integration

### Phase 6: LoRA Sharing via Context Seeds (Deferred)
- [ ] **6.1** Extend Context Seeds schema with `type: lora_adapter`
- [ ] **6.2** Implement sharing policies: `tenant-private`, `ecosystem`, `public`
- [ ] **6.3** Implement adapter stacking (train new LoRA on top of shared adapter)
- [ ] **6.4** Implement cross-tenant evaluation before import (holdout validation)
- [ ] **6.5** Namespace isolation: shared adapters run in separate vLLM slots

---

## 7. Success Metrics

| Metric | Target | Source |
|:-------|:-------|:------|
| Cost reduction per distilled task | ≥ 80% cost reduction vs teacher model | vLLM local inference vs OpenAI API pricing |
| Holdout pass rate | ≥ 85% agreement with teacher on same inputs | Validation activity |
| Fallback rate | < 15% of requests escalate to teacher after first adapter deployment | Router metrics |
| Fallback rate (steady state) | < 5% after 3+ training iterations | Router metrics, continuous improvement |
| Training latency | < 2 hours for 5000-sample dataset on A10G | Worker GPU sandbox |
| Adapter size | < 200MB per LoRA adapter (rank 16) | Storage metrics |
| Hot-swap latency | < 500ms for first request after adapter load | vLLM metrics |
| Time-to-distillation | < 48 hours from first high-Q experience to deployed adapter (threshold trigger) | End-to-end pipeline |
| PII leak in training data | 0 — Zero.ScanPII enforced | Security audit |

---

## 8. Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|:-----|:-----------|:-------|:-----------|
| GPU not available in deployment | High | Critical | Phase 4 is opt-in. Projects without GPU skip distillation entirely. Teacher model remains default. |
| Catastrophic forgetting during training | Medium | High | LoRA (rank 16) modifies <0.1% of model weights. Base model frozen. Validation gate rejects degraded adapters. |
| Training data distribution shift | Medium | Medium | Automatic deprecation when production Q-values drop. Adapter versioning enables instant rollback. |
| vLLM compatibility with new base models | Medium | Medium | Pin base model version in `model_artifacts.base_model`. Test new models in staging before manifest update. |
| STaR rationale generation cost | Low | Low | STaR is optional (`star_enabled: false` default). Uses cheap Haiku model via Router callback. |


# ==========================================================================
# FILE: docs/plans/router/high_drop_langchain.md
# ==========================================================================

## Task: Dropping LangChain-Core (Native SDK Migration)

**See also**: `docs/plans/router/high_router_graph_native_telemetry.md` — graph-native telemetry, `_token_usage` canonicalization, and replacing `BrainAutoTracer`’s LangChain callback dependency.

Date: 2026-04-12
Status: 📋 Planning
Complexity: Critical
Blast Radius: High (ContextRouter, Agents, Tools)
Scope: ContextRouter

### Context & Architecture
This task executes the phased removal of the `langchain-core` ecosystem and its provider packages (`langchain-anthropic`, `langchain-google-vertexai`, `langchain-community`), while **RETAINING** `langgraph` as the execution and state machine engine.

By implementing native LLM SDK interactions we gain direct access to latest features (Prompt Caching in Anthropic, Structured Outputs in OpenAI) without waiting for LangChain. We also achieve clean tracebacks and reduce transitive runtime "magic". Generation of `tool_calls` and parsing of streams will now be handled by our Fully Controlled Native Middleware layer, unifying Pydantic states and standard Python functions.

### Pre-flight Checks
- [ ] Read `services/router/AGENTS.md`
- [ ] Check `.agents/lessons.md` for LangGraph/LangChain quirks
- [ ] Identify affected test suites in `services/router/tests/`
- [ ] Assess structural regression risk across active agent graphs

### Execution Steps (Bite-Sized TDD)

#### Phase 1: Unification of Pydantic Schemas
**Files:**
- Create: `services/router/src/contextunity/router/cortex/messages.py`
- Modify: `services/router/src/contextunity/router/cortex/state.py`

- [ ] **Step 1: Write failing tests for native message schemas**
  ```python
  # services/router/tests/cortex/test_messages.py
  # test standardizing to CustomAIMessage and CustomHumanMessage without langchain_core imports
  ```
- [ ] **Step 2: Run test to verify it fails**
  Run: `uv run --package contextunity-router pytest services/router/tests/cortex/test_messages.py -v`
- [ ] **Step 3: Implement custom Pydantic schemas**
  ```python
  # Implement CustomHumanMessage, CustomAIMessage, CustomToolMessage inheriting strictly from pydantic.BaseModel
  ```
- [ ] **Step 4: Rewrite state reducers**
  ```python
  # Replace LangChain's 'add_messages' in state.py with native list appending/replacing logic
  ```
- [ ] **Step 5: Run linters and tests to verify**
  Run: `uv run ruff check services/router/src/`
  Run: `uv run --package contextunity-router pytest services/router/tests/cortex/test_messages.py -v`

#### Phase 2: Native Clients Implementation (LLM Wrappers)
**Files:**
- Modify: `services/router/src/contextunity/router/modules/models/llm/anthropic.py`
- Modify: `services/router/src/contextunity/router/modules/models/llm/openai.py`

- [ ] **Step 6: Implement native Anthropic SDK without langchain**
  ```python
  # Remove bind_tools and ChatAnthropic import. Use raw `anthropic` SDK client.
  ```
- [ ] **Step 7: Provide message converter**
  ```python
  # Write adapter mapping CustomHumanMessage -> [{"role": "user", "content": "..."}]
  ```
- [ ] **Step 8: Run tests for models**
  Run: `uv run --package contextunity-router pytest services/router/tests/models/ -v`

#### Phase 3: Tool Binding & Execution Pipeline
**Files:**
- Modify: `services/router/src/contextunity/router/service/tool_factory.py`
- Modify: `services/router/src/contextunity/router/cortex/nodes/execution.py`

- [ ] **Step 9: Abstract Tool JSON Schema Generator**
  ```python
  # Convert standard python callables or Federated tools to OpenAPI valid JSON schema dicts
  ```
- [ ] **Step 10: Implement direct ExecutionNode (Replace ToolNode)**
  ```python
  # langgraph.prebuilt.ToolNode expects langchain messages. We write an alternative dict-mapping executor.
  ```

#### Phase 4: Event Streaming Unification
**Files:**
- Modify: `services/router/src/contextunity/router/cortex/events.py`

- [ ] **Step 11: Normalizing stream events**
  ```python
  # Standardize TextDeltaEvent and ToolCallDeltaEvent emitted by native SDKs to map perfectly to current AGUI expectations, dropping langchain's astream_events structure.
  ```

#### Phase 5: Dependency Cleanup
- [ ] **Step 12: Remove packages**
  Run: `uv remove --package contextunity-router langchain-core langchain-anthropic langchain-google-vertexai langchain-community`
- [ ] **Step 13: Final monorepo verification**
  Run: `uv run pytest tests/`

### Risks & Mitigations
| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Loss of ToolNode compatibility | High | Critical | Develop a custom, lightweight `ExecutionNode` for dispatching native tool calls. |
| Streaming format regressions | Medium | High | Replicate the exact event stream payloads currently expected by the frontend UI. Add UI integration tests. |
| Malformed Tool JSON outputs | Low | Medium | Embed strict `json_repair` within our SDK wrappers to guarantee valid dict injection to the graph. |

### Completion Criteria
- [ ] All tests pass without any `langchain` references
- [ ] Linting clean
- [ ] Docker image size is visibly reduced
- [ ] User acknowledged summary


# ==========================================================================
# FILE: docs/plans/router/high_exception_hygiene.md
# ==========================================================================

# Exception Hygiene — Platform-Wide Audit & Hardening
**Initiative**: Cross-service exception handling standardization
**Priority**: High
**Status**: 📋 Phase 0 Pending

## 1. Context & Goal

ContextUnity enforces a strict rule: **all exceptions MUST inherit from `ContextUnityError`**. Bare Python exceptions (`TypeError`, `ValueError`, `RuntimeError`, `KeyError`) leak implementation details and bypass the platform's error registry, gRPC error mapping, and observability pipeline.

Additionally, `except Exception` catch-all blocks silently swallow code bugs (`TypeError`, `AttributeError`, `KeyError`) that should propagate — making debugging significantly harder.

### Two problems to solve
1. **Bare `raise`**: Replace `TypeError`/`ValueError`/`RuntimeError`/`KeyError` with platform exceptions (`ConfigurationError`, `RouterLLMError`, `RouterPIIError`, etc.)
2. **Bare `except Exception`**: Narrow to specific exception types, or add re-raise guards for code bugs

## 2. Execution Steps

### Phase 0: Full Scan & Map (this plan)
- [ ] Scan ALL services (`router`, `brain`, `worker`, `shield`, `zero`, `view`) for bare `raise` violations
- [ ] Scan ALL services for `except Exception` patterns (catch-all swallows)
- [ ] Scan `packages/core` for violations (unlikely but verify)
- [ ] Scan `extensions/commerce` for violations
- [ ] Document findings as a table in this plan: file, line, current exception, recommended replacement, priority
- [ ] Review the map — confirm each violation actually needs fixing (some `ValueError` in Pydantic validators is correct, `AttributeError` in `__getattr__` is Python contract)
- [ ] Classify: fix now vs. accept with justification

### Phase 1: Router Cortex (partially done)
Already completed in session 2026-05-09:
- [x] `pii.py` — 5× `RuntimeError` → `RouterPIIError`
- [x] `builder.py` — `KeyError` → `RouterRegistryError`
- [x] `intent.py` — 2× `ValueError` → `RouterLLMError`
- [x] `no_results.py` — `TypeError` → `RouterLLMError`
- [x] `visualize.py` — 2× `ValueError` → `ConfigurationError`
- [x] `orchestrator.py` — `ValueError` → `ConfigurationError`
- [x] `cache.py` — 3× `except Exception` → `except (OSError, ConnectionError, ValueError)`
- [x] `prompt_generator.py` — 2× `except Exception` + re-raise guard for code bugs

Remaining in cortex (from audit):
- [ ] `services/dispatcher.py` — 2× `except Exception` (Redis init, state read)
- [ ] `services/redis_saver.py` — 3× `except Exception` (checkpoint ops)
- [ ] `services/graph/local.py` — 4× `except Exception` (file load)
- [ ] `subagents/spawner.py` — 1× `except Exception`
- [ ] `dispatcher_agent/nodes/trace.py` — 1× `except Exception` (Brain trace)
- [ ] `compiler/state.py` — 1× `except Exception` (data source validation)
- [ ] Silent `except Exception: pass` in platform_tools (7 locations) — add logger.debug

### Phase 2: Other Services
- [ ] Apply same patterns to `brain/`, `worker/`, `shield/`, `zero/`
- [ ] Apply to `extensions/commerce/`

### Phase 3: Enforcement
- [ ] Add ruff custom rule or pre-commit hook to flag bare `raise TypeError/ValueError/RuntimeError`
- [ ] Document in AGENTS.md lessons

## 3. Available Platform Exceptions

### Core (`contextunity.core.exceptions`)
| Exception | Use For |
|-----------|---------|
| `ConfigurationError` | Invalid config, missing keys, bad values |
| `SecurityError` | Auth/policy violations |
| `PlatformServiceError` | Inter-service communication failures |

### Router (`contextunity.router.core.exceptions`)
| Exception | Use For |
|-----------|---------|
| `RouterGraphBuilderError` | Compile-time graph structure errors |
| `RouterLLMError` | LLM capability/response errors |
| `RouterRetrievalError` | Brain/vector retrieval failures |
| `RouterToolTimeout` | Tool execution timeouts |
| `RouterStreamError` | Streaming failures |
| `RouterPIIError` | PII/anonymization failures |
| `RouterPluginError` | Plugin loading errors |
| `RouterRegistryError` | Registry lookup failures |
| `RouterPromptGenerationError` | Prompt template errors |
| `RouterWorkerError` | Worker/task failures |

## 4. Exception Catch Pattern

For `except Exception` blocks that must remain broad (resilience), use the re-raise guard:

```python
except (OSError, Exception) as e:
    if type(e) in (TypeError, AttributeError, KeyError):
        raise  # propagate code bugs
    logger.error("Operation failed: %s", e)
    return fallback
```

For I/O-specific catches (Redis, gRPC, file ops), narrow directly:

```python
except (OSError, ConnectionError, ValueError) as e:
    logger.debug("Redis op failed: %s", e)
```

## 5. Invariants
- `ValueError` inside Pydantic `@field_validator` is correct — Pydantic requires it
- `AttributeError` inside `__getattr__` is Python contract — must stay
- `NotImplementedError` in ABC abstractmethod is correct — must stay
- Platform tools that are resilience boundaries (graph node executors) may keep broad catches with re-raise guard


# ==========================================================================
# FILE: docs/plans/router/high_manifest_tools_contract.md
# ==========================================================================

# ContextRouter — Manifest Tool Contract (Local Graphs)

**Initiative**: `packages/core/`, `services/router/`, `cu-projects/*`
**Priority**: High
**Status**: ✅ Complete
**Date**: 2026-04-20
**Source**: Manifest DX simplification and tool execution observability alignment

## 1. Context & Goal

Unify project-authored graph contracts around:

- inline graph source (`nodes`/`edges`, no `template` or `builtin`) for project-defined graph topology
- `tool_binding` namespace prefixes for symmetry:
  - `federated:<tool_name>`
  - `platform:<tool_name>`
- no graph-level `federated_tools` declarations
- runtime tool telemetry emitted uniformly for both tool kinds with:
  - status (`ok|error`)
  - duration (`duration_ms`)
  - metadata (`handler`, `source`, `toolkit`)

Primary outcome: make manifests smaller, remove duplicated tool declarations, and keep provenance/tool traces readable without synthetic suffixes in bindings.

## 2. Boundaries & Invariants

- Breaking change by design (no backward compatibility shim for removed graph-level `federated_tools`)
- Preserve security wrappers (`make_secure_node`) and existing auth checks
- Keep `node.config` separate from metadata; do not merge runtime config with resolver metadata
- Support both explicit and inferred node type routing where possible
- Ensure `platform` and `federated` tool flows emit the same runtime result envelope shape

## 3. Target Contract

### 3.1 Manifest Layer

- `router.graph.<id>` omits `template` and `builtin` for project-authored inline graphs
- `RouterGraph.federated_tools` removed
- `RouterNode.tool_binding` uses explicit namespace:
  - `federated:medical_sql`
  - `platform:brain_search`
- Optional node metadata contract:
  - `meta.handler: str`
  - `meta.source: str`
  - `meta.toolkit: str` (toolkit class or logical toolkit identifier)

### 3.2 Runtime Tool Result Event

Unified payload (both federated and platform executors):

- `status: "ok" | "error"`
- `duration_ms: int`
- `tool_kind: "federated" | "platform"`
- `tool_binding: str` (canonical namespaced binding)
- `handler: str`
- `source: str`
- `toolkit: str | null`
- `error: { code, message, retryable } | null`

## 4. Execution Plan

### Phase 1 — Schema and Bundle Contract

- [x] Add `RouterNode.meta` model (`handler`, `source`, `toolkit`) in core manifest schema
- [x] Remove `RouterGraph.federated_tools` and related normalizers
- [x] Remove the project-authored template keyword; inline graphs are inferred from `nodes`/`edges`
- [x] Update ArtifactGenerator bundle shape to drop per-graph `federated_tools`

### Phase 2 — SDK Bootstrap / Toolkit Resolution

- [x] Build federated stream tool list from graph node bindings (`federated:*`)
- [x] Stop materializing `graph.federated_tools` during toolkit resolution
- [x] Populate `node.meta` automatically for toolkit-provided tools where resolvable

### Phase 3 — Router Registration / Persistence

- [x] Remove payload/service dependency on `FederatedToolBinding`
- [x] Derive registered project federated tools from local graph node bindings
- [x] Accept inline `nodes`/`edges` and route to local graph compiler path
- [x] Persist/restore tool names from graph nodes, not graph-level federated map

### Phase 4 — Compiler and Executors

- [x] Parse namespaced tool bindings and route to correct executor
- [x] Remove synthetic `trace_tool_binding` mutation
- [x] Add auto edge completion for local graphs:
  - inject `__start__ -> first node` when omitted
  - inject terminal-node `-> __end__` when omitted
- [x] Emit unified `tool_result` event payload in both federated and platform executors

### Phase 5 — Project Migration + Tests

- [x] Migrate consumer manifests (sample projects / extensions):
  - inline `nodes`/`edges` where project-authored
  - namespaced `tool_binding` (`federated:` / `platform:`)
  - remove graph-level `federated_tools`
- [x] Update unit tests in core/router for new schema and runtime events
- [x] Validate trace stream payload contains tool metadata and duration

## 5. Verification Matrix

- Manifest validation:
  - `ContextUnityProject.model_validate` accepts inline `nodes`/`edges` without `template`
  - rejects removed graph-level `federated_tools`
- Registration:
  - project tool list derives from `federated:*` bindings
- Runtime:
  - federated and platform nodes emit same `tool_result` envelope shape
  - error path populates `error` object with stable `code`
- Graph build:
  - local graphs without explicit `__start__/__end__` compile and execute

## 6. Open Decisions (Resolved)

- Inline source: **`nodes`/`edges` with no `template` or `builtin`**
- Keep `source`: **yes**
- Keep duration: **yes** (`duration_ms`)
- Toolkit metadata field name: **`toolkit`**
- Keep `node.config` separate from metadata: **yes**


# ==========================================================================
# FILE: docs/plans/router/high_project_store_unification.md
# ==========================================================================

# ProjectStore Unification — Secrets, Keys & Registry

**Initiative**: `packages/core/discovery`, `services/router`, `packages/core/security`
**Priority**: High
**Status**: ✅ Done

## 1. Context & Goal

### 1.1 Problem Statement

Project registration data (HMAC secrets, API keys, ownership, stream secrets) is
managed by scattered functions in `discovery/projects.py` and `discovery/project_keys.py`.
Each function independently resolves the Redis backend, and each has its own inline
fallback logic when Redis is unavailable. This resulted in:

1. **Lost secrets in local mode** — `register_project()` silently dropped `api_keys`
   and `project_secret` when Redis was not configured (graceful degradation = data loss).
2. **Broken HMAC verification** — the interceptor relied on `get_project_key()` returning
   `None` to trigger its `CU_PROJECT_SECRET` env fallback. When we introduced an
   in-memory cache, it returned a dict *without* `project_secret`, bypassing the fallback.
3. **LLM key injection failure** — `create_llm` Fallback 2 calls `get_project_key(tenant_id)`
   to find `api_keys`. Without Redis, it returned `None` → no API key → `OpenAIError`.
4. **Architecture spaghetti** — secret resolution paths span 4 files with 3+ fallback tiers:
   - `registry/main.py`: Shield → Redis inline → ~~get_env~~ (removed)
   - `interceptors.py`: Redis key_data → env `CU_PROJECT_SECRET` → reject
   - `projects.py`: Redis → silent `return True`
   - `project_keys.py`: Redis → `return None`

### 1.2 What We Changed in This Session (Current State)

#### A. SharedConfig Model (`packages/core/config/models.py`)

Added explicit `*_enabled` flags with `model_post_init` enforcement:

```python
redis_enabled: bool = Field(default=True)
redis_url: str = Field(default="redis://localhost:6379/0")
brain_enabled: bool = Field(default=True)
shield_enabled: bool = Field(default=True)   # enterprise, ON by default
zero_enabled: bool = Field(default=True)      # enterprise, ON by default
local_mode: bool = Field(default=False)
```

`model_post_init` enforces two rules:
1. **`local_mode=True`** → auto-disables `shield_enabled`, `zero_enabled`
2. **`*_enabled=False`** → clears corresponding `*_url` to empty string

Downstream code only checks `if config.shield_url` — no separate enabled checks.

#### B. Discovery Module Extraction (`packages/core/discovery/`)

Split 847-line `discovery.py` monolith into subpackage:

| Module | Responsibility | Lines |
|--------|---------------|-------|
| `_config.py` | Redis URL resolution, key prefixes, TTL constants | ~50 |
| `_client.py` | `SyncRedisClient` wrapper with `RedisNotAvailable` handling | ~60 |
| `_crypto.py` | HMAC-based encrypt/decrypt for Redis at-rest protection | ~105 |
| `projects.py` | `register_project`, `verify_project_owner`, `get_registered_projects` | ~270 |
| `project_keys.py` | `get_project_key`, `update_project_public_key`, `update_project_stream_secret` | ~210 |
| `services.py` | Service heartbeat registration and discovery | ~200 |
| `resolve.py` | `resolve_service_endpoint` (Redis → env → defaults) | ~60 |

#### C. In-Memory Project Cache (Current Hotfix)

Added `_inmemory_projects: dict[str, dict]` to `projects.py`:
- `register_project()` stores all fields (owner, tools, api_keys, project_secret, public_key) in dict when Redis unavailable
- `get_project_key()` reads from `_inmemory_projects` as fallback
- **Problem**: This is a process-level global dict with no lifecycle management, no locking, no cleanup

#### D. Interceptor HMAC Fallback (Current Hotfix)

In `interceptors.py` line 288, added env fallback when `key_data` exists but has no `project_secret`:

```python
secret = key_data.get("project_secret")
if not secret:
    secret = get_core_config().security.project_secret  # ← NEW fallback
```

**Problem**: This duplicates the existing fallback at line 250 (no key_data path).
Two identical fallbacks to the same env var in the same function.

#### E. Registry Secret Resolution (`registry/main.py`)

Cleaned up `create_llm`:
- Removed broken `model_secret_ref` / `get_env()` Fallback 3 (Router process doesn't have project `.env`)
- Removed `model_secret_ref` pop from kwargs
- Fallback 2 (`get_project_key → api_keys`) now works via in-memory cache

#### F. LLM Node Executor (`node_executors/llm.py`)

- Removed `model_secret_ref` from `create_kwargs` (no longer needed)

#### G. Shield Check (`shield_check.py`)

- `_get_shield_url()` now reads from Router config `shield_grpc_host` (not SharedConfig `shield_url`)
- Fail-closed: Shield failure → block request (was: localhost → allow)

#### H. Exception Refactor (`exceptions.py`)

- `ErrorRegistry` added with `all_codes()`, `from_code()`, `register()` methods
- Default error registrations moved to module-level calls
- gRPC handlers extracted to `grpc_errors.py`

#### I. Test Fixes

| Test | Fix |
|------|-----|
| `test_exceptions_contract.py` | `error_registry.all()` → `all_codes()` |
| `test_shield_check.py` | Mock path corrected to `contextunity.router.core.get_core_config` |
| `test_shield_check.py` | Localhost Shield failure test updated for fail-closed behavior |

### 1.3 Rationale for ProjectStore Unification

The current hotfixes work but create architectural debt:
- **`_inmemory_projects`** is a bare dict with no interface contract
- **Fallback chains are implicit** — each consumer has its own Redis-check-then-something pattern
- **Dual paths in interceptor** — same `CU_PROJECT_SECRET` fallback appears in 2 branches
- **No testability** — mocking requires patching globals across modules

A proper `ProjectStore` abstraction would:
1. Eliminate all scattered `if not url: <ad-hoc fallback>` blocks
2. Centralize the "where do project secrets live" decision to a single factory
3. Make testing trivial (inject `InMemoryProjectStore`)
4. Prepare the path for Shield-based secret management (Phase 3)

## 2. Boundaries & Invariants

### Must Not Break
- `register_project()` / `get_project_key()` / `verify_project_owner()` public API signatures
- `__init__.py` exports — all existing imports must continue to work
- HMAC token verification flow in interceptors
- `create_llm` Fallback 2 (api_keys from project store)
- `_crypto.py` encrypt/decrypt — independent of store backend
- `update_project_stream_secret` / `get_project_stream_secret` for BiDi executor
- `register_project` call in `registration.py` line 301 with `api_keys=inline_secrets`

### Files Affected

```
packages/core/src/contextunity/core/discovery/
├── __init__.py           # MODIFY — re-export from store, add get_project_store()
├── _store.py             # NEW    — ProjectStore ABC + InMemoryProjectStore
├── _redis_store.py       # NEW    — RedisProjectStore (extracted from projects.py + project_keys.py)
├── projects.py           # MODIFY — thin proxies calling get_project_store()
├── project_keys.py       # MODIFY — thin proxies calling get_project_store()
├── _config.py            # KEEP   — unchanged
├── _client.py            # KEEP   — unchanged
├── _crypto.py            # KEEP   — unchanged

packages/core/src/contextunity/core/security/
├── interceptors.py       # MODIFY — remove duplicate CU_PROJECT_SECRET fallback

services/router/src/contextunity/router/
├── modules/models/registry/main.py  # REVIEW — confirm Fallback 2 works with new store

packages/core/tests/
├── test_discovery_store.py           # NEW — unit tests for ProjectStore backends
```

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Define ProjectStore Interface

- [x] Create `discovery/_store.py` with:
  ```python
  class ProjectStore(ABC):
      @abstractmethod
      def register(self, project_id, owner_tenant, *, tools, project_secret,
                   public_key_b64, public_key_kid, api_keys) -> bool
      @abstractmethod
      def get_key_material(self, project_id) -> ProjectKeyInfo | None
      @abstractmethod
      def verify_owner(self, project_id, claimed_tenant) -> bool
      @abstractmethod
      def update_stream_secret(self, project_id, stream_secret) -> None
      @abstractmethod
      def get_stream_secret(self, project_id) -> str | None
      @abstractmethod
      def update_public_key(self, project_id, pub_key_b64, pub_kid) -> bool
      @abstractmethod
      def list_projects(self) -> list[dict]
  ```

### Phase 2: Implement InMemoryProjectStore

- [x] In `_store.py`, implement `InMemoryProjectStore`:
  - Thread-safe dict (`threading.Lock`)
  - `project_secret` stored as plain str (in-memory, no at-rest encryption)
  - `api_keys` stored as plain dict
  - `stream_secret` with TTL enforcement
  - No persistence (dies with process — by design)

### Phase 3: Extract RedisProjectStore

- [x] Create `_redis_store.py` with `RedisProjectStore`:
  - Extract Redis CRUD from `projects.py` lines 97-175
  - Extract key material ops from `project_keys.py` lines 22-138
  - Use `_crypto.encrypt/decrypt` for at-rest protection
  - `SyncRedisClient` from `_client.py`
  - Exact same behavior as current Redis paths — zero behavior change

### Phase 4: Factory + Singleton

- [x] In `_store.py`, add factory:
  ```python
  _store_instance: ProjectStore | None = None

  def get_project_store() -> ProjectStore:
      global _store_instance
      if _store_instance is not None:
          return _store_instance
      from ._config import _get_redis_url
      url = _get_redis_url(None)
      if url:
          from ._redis_store import RedisProjectStore
          _store_instance = RedisProjectStore(url)
      else:
          _store_instance = InMemoryProjectStore()
      return _store_instance
  ```
- [x] Add fail-open fallback wrapper so an unusable Redis client does not break local HMAC/API-key lookup paths.
- [x] Add `set_project_store()` / `reset_project_store()` for tests and controlled embedding.

### Phase 5: Convert Public Functions to Proxies

- [x] `projects.py` — `register_project()` becomes:
  ```python
  def register_project(project_id, owner_tenant, **kwargs) -> bool:
      return get_project_store().register(project_id, owner_tenant, **kwargs)
  ```
- [x] `project_keys.py` — `get_project_key()`, `update_project_*` become proxies
- [x] Remove `_inmemory_projects` global dict
- [x] Remove all inline `if not url: <fallback>` blocks

### Phase 6: Clean Interceptor

- [x] In `interceptors.py` `_build_verifier_backend`:
  - Remove duplicate `CU_PROJECT_SECRET` fallback in HMAC branch (lines 288-292)
  - `get_key_material()` now returns `project_secret` from both Redis and InMemory
  - Keep single `CU_PROJECT_SECRET` fallback only in `if not key_data:` branch (lines 246-254)
- [x] Add a focused interceptor test before changing fallback semantics:
  - no project record → `CU_PROJECT_SECRET` dev fallback still works
  - registered project with non-HMAC key data but no `project_secret` does not silently bypass to env secret
  - registered project with stored `project_secret` verifies through `ProjectStore`

### Phase 7: Tests

- [ ] `test_discovery_store.py`:
  - [x] `test_inmemory_register_and_retrieve_key_material`
  - [x] `test_inmemory_owner_conflict_is_rejected`
  - [x] `test_inmemory_stream_secret_ttl`
  - [x] `test_project_store_factory_falls_back_to_inmemory_when_redis_unavailable`
  - [x] `test_public_functions_proxy_to_configured_store`
  - [x] `test_redis_store_encrypt_decrypt` (mock SyncRedisClient)
- [x] Run targeted Core discovery suite: `uv run pytest packages/core/tests/test_discovery_store.py packages/core/tests/test_discovery.py -q`
- [x] Run full Router test suite: `uv run pytest tests/ -x -q` — 749 passed, 9 skipped

### Phase 8: Documentation & Cleanup

- [x] Update `_platform/mid_local_execution_mode.md` section 5 — file already in `done/`, no update needed
- [x] Update `discovery/__init__.py` exports: add `get_project_store`, `ProjectStore`
- [x] MemPalace diary entry
- [x] MemPalace sync: `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py`
- [x] Extract `_backend_resolver.py` from `interceptors.py` (516→370 lines): verifier resolution + revocation checking

## 4. User Review Required

> [!IMPORTANT]
> This refactor touches the security-critical secret resolution chain.
> The `ProjectStore` ABC introduces a new abstraction layer in `packages/core`.
> All existing public function signatures are preserved as thin proxies.

> [!WARNING]
> **ShieldProjectStore is NOT in scope.** Enterprise Shield secret management
> (Ed25519 keys, session tokens) is a separate concern managed by the interceptor's
> `fetch_project_public_key_async` flow. It can be added as a third backend later.

> [!IMPORTANT]
> The `CU_PROJECT_SECRET` env var fallback in the interceptor remains as a
> **last-resort dev escape hatch** only when no store has the project registered.
> Once a project is registered (via RegisterManifest), the store is the source of truth.


# ==========================================================================
# FILE: docs/plans/router/high_router_graph_native_telemetry.md
# ==========================================================================

# Router: graph-native telemetry & token accounting (post–LangChain)

**Initiative**: `services/router` — observability, execution mixins, cortex LLM/tool paths  
**Priority**: High  
**Status**: 📋 Planning  
**Related**: `docs/plans/router/high_drop_langchain.md` (parent initiative; this plan is the **telemetry / tracing / billing** slice)

## 1. Context & Goal

- **What**: Replace LangChain-centric tracing (`AsyncCallbackHandler`, `get_async_callback_manager_for_config`, `LLMResult` bridging in `model_telemetry`) with a **router-owned** telemetry layer driven by **(a)** graph/node lifecycle and **(b)** a single **LLM invocation wrapper** used by all providers (`generate` / `stream`).
- **Rationale & impact (mandatory)**:
  - **Correctness**: Today, totals for clients (`_token_usage`) and nested steps come from **two partially overlapping mechanisms** — reducer state (`acc_tokens`, SQL/visualizer) vs **callback-derived spans** (`BrainAutoTracer` + `merge_token_usage`). Manifest LLM nodes (`make_llm_node`) **do not write `_token_usage`** and rely on the tracer path; several platform tools call **`llm.generate` / `stream` without `model_telemetry`**, leaving holes for both state and spans.
  - **De-risking LangChain removal**: Dropping `langchain-core` without a replacement tracer breaks **View / Brain nested_steps**, Langfuse hooks that piggyback on the same callback list, and any consumer of `merge_token_usage`.
  - **Operational clarity**: One explicit contract — *where* usage is recorded, *how* it flows into `ExecuteAgent` / `StreamAgent` payloads and `log_execution_trace` — reduces regressions like stream-only zeroing of `_token_usage`.

## 2. Boundaries & Invariants

- **Must not break (until an explicit major version decision)**:
  - gRPC payloads: final graph dict still exposes **`_token_usage`** `{input_tokens, output_tokens, total_cost}` and **`wall_ms`** for project UIs (e.g. nszu `build_agent_steps`).
  - Brain trace contract: `log_execution_trace(..., token_usage=..., steps=...)` must remain populated at parity or better.
  - **Shield / token provenance**: `secure_node` and execution token attenuation paths that reference `_token_usage` must stay consistent (`services/router/src/contextunity/router/cortex/secure_node.py`).
- **Explicitly in scope**:
  - `BrainAutoTracer` and mixins under `services/router/src/contextunity/router/modules/observability/`
  - `model_telemetry` and `dispatch_custom_event("brain_event", ...)` call sites in cortex executors
  - `merge_token_usage` / `prepare_execution` callback wiring in `services/router/src/contextunity/router/service/mixins/execution/`
- **Out of scope (defer to parent plan)**:
  - Full removal of **LangGraph** as the state machine (this plan assumes graph **or** a compatible runtime that still exposes node-level lifecycle; parent `high_drop_langchain.md` may retain LangGraph initially).
  - Rewriting all provider SDK integrations — here we only require a **stable hook surface** from those clients.

## 3. Target architecture (contract)

1. **`TelemetryContext` (or equivalent)** — async context / explicit argument passed from `AgentExecutionMixin` into graph `config`, containing:
   - `record_node_start(node_name, input_preview=...)`
   - `record_node_end(node_name, status, output_preview=...)`
   - `record_llm_start(node_name, model_key, prompt_version, args_preview=...)`
   - `record_llm_end(node_name, usage, cost, latency_ms, text_preview=...)`
   - `record_tool_start/end` mirroring what `BrainAutoTracer` captures today for `BaseTool.ainvoke`.
2. **Single LLM entry** — all router code paths call **`router_llm_invoke(...)`** (name TBD) instead of raw `llm.generate` / `stream`; that function:
   - calls provider,
   - normalizes `ModelResponse.usage` into **both** `TelemetryContext` **and** optional **state reducer** `acc_tokens` when `state` is provided,
   - avoids any LangChain `LLMResult` construction.
3. **Graph-level events** — `StreamAgent` / future runner subscribes to **node start/end** from the runtime to drive progress SSE; nested detail comes from `TelemetryContext`, not from `astream_events` LangChain event shapes.
4. **`merge_token_usage` evolution** — once every LLM path writes cumulative `_token_usage` in state:
   - either **delete merge** and use **state only** for `token_usage` in traces + client,
   - or keep **max(state, telemetry_buffer)** for one release as a safety flag (`CU_ROUTER_TOKEN_USAGE_SOURCE=state|merge`).

## 4. Execution steps (embedded ToDo)

### Phase A — Inventory & contract freeze

- [ ] **A1**: Freeze the public shape of `_token_usage` and `steps` / `nested_steps` consumed by **view** and **project SDKs** (document in this plan’s appendix if anything diverges from code).
- [ ] **A2**: Extend the internal audit table (manifest LLM, `invoke_model`, `generate.py` stream, `synthesizer` / `intent` / `suggest` / `content` / `rlm`) into a checklist file under `docs/plans/router/` appendix section *or* a small `docs/plans/router/_appendix_token_paths.md` if the table grows — **keep the master checklist here**.
- [ ] **A3**: List every `dispatch_custom_event("brain_event", ...)` producer and map each to a future **`telemetry.emit(...)`** call (`services/router` grep for `dispatch_custom_event` and `brain_event`).

### Phase B — Introduce router telemetry API (no behavior change)

- [ ] **B1**: Add `TelemetryContext` interface + **no-op** implementation in `services/router/src/contextunity/router/modules/observability/` (new module, e.g. `graph_telemetry.py`).
- [ ] **B2**: Thread context through `prepare_execution` → `run_config` analogue (today `RunnableConfig["callbacks"]`; design the **non–LangChain** carrier: e.g. `metadata["_router_telemetry"]` or a `contextvars` token set in `AgentExecutionMixin` before `ainvoke` / `astream_events`).
- [ ] **B3**: Unit tests: context is visible inside a dummy node when set by mixin (no LangChain dependency in the test harness if possible).

### Phase C — Dual-write: LangChain callbacks + new telemetry

- [ ] **C1**: Implement `RouterTelemetryRecorder` that builds the **same span tree shape** as today’s `BrainAutoTracer.root_spans` (golden-file JSON tests from captured fixtures).
- [ ] **C2**: From `model_telemetry`, call **`record_llm_*`** on the context **in addition to** existing `on_llm_end` (feature flag `CU_ROUTER_TELEMETRY_DUAL_WRITE=1`).
- [ ] **C3**: Wire **node start/end** from LangGraph `astream_events` / compile wrapper into `record_node_*` (dual-write behind the same flag).
- [ ] **C4**: Compare `merge_token_usage` vs **state-only** on integration fixtures; document max delta.

### Phase D — State canonicalization (`_token_usage` everywhere)

- [ ] **D1**: Update **`make_llm_node`** (`node_executors/llm.py`) to merge `response.usage` into **`_token_usage`** via shared helper (same shape as `acc_tokens` / `TokenUsageDict`).
- [ ] **D2**: Migrate **raw** `llm.generate` / `stream` call sites (`generate.py`, `synthesizer.py`, `suggest.py`, `intent.py`, `helpers/content.py`, `rlm.py`, `modules/transformers/*`) to the single **`router_llm_invoke`** wrapper **or** explicitly attach usage into state / telemetry at each return site — **no path left untracked**.
- [ ] **D3**: Add regression tests: each migrated path asserts non-zero usage on a stub model when the stub returns fixed `usage`.

### Phase E — Cut over & remove LangChain dependency from tracer

- [ ] **E1**: Replace `BrainAutoTracer(LangchainCallbackMixin, BrainEventMixin, AsyncCallbackHandler)` with **`GraphTelemetryTracer`** that implements only the hooks **we** invoke (no `langchain_core.callbacks`).
- [ ] **E2**: Replace `dispatch_custom_event` brain events with **`telemetry.emit_brain_event(...)`** that feeds the same consumer as today’s `BrainEventMixin` (or fold brain events into the unified recorder).
- [ ] **E3**: Remove `model_telemetry`’s LangChain `LLMResult` / `ChatGeneration` construction; keep the same outward behavior for providers.
- [ ] **E4**: Simplify `merge_token_usage` per decision in §3.4; update `StreamAgent` / `ExecuteAgent` docstrings accordingly.
- [ ] **E5**: Run `uv run ruff check services/router/` and `uv run --package contextunity-router pytest services/router/tests/` (full router suite).

### Phase F — Documentation & closure

- [ ] **F1**: Update `services/router/AGENTS.md` (telemetry section) and cross-link from `docs/plans/router/high_drop_langchain.md` to this plan.
- [ ] **F2**: Astro / canonical docs: add a short architecture note under `docs/website/` if there is an existing Router observability page (follow site conventions).
- [ ] **F3**: On completion, move this file to `docs/plans/router/done/` per repo planning rules and run MemPalace sync.

## 5. User review required

> [!IMPORTANT]
> - **Dual-write phase (C)** may temporarily increase CPU and log volume; gate with an env flag defaulting off in production until validated.
> - **Single source for billing (`_token_usage` only)** is a **behavioral contract change** for any client that relied on tracer-only totals when state was zero — coordinate with **nszu** and any other `stream_agent` consumers before flipping `merge` off.
> - Confirm whether **LangGraph stays** for v1 of this plan; if LangGraph is also removed, Phase C must be retargeted to whatever **node lifecycle** API replaces `astream_events`.

---

**Approval**: Execution of Phases B–E should not start until this plan is explicitly approved for implementation (per `create-contextunity-plan` skill).


# ==========================================================================
# FILE: docs/plans/router/high_search_data_source.md
# ==========================================================================

# Search Data Source Re-architecture

**Initiative**: Modularize Web Search as a distinct Data Source type
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

Currently, web search in the Router graph is hardcoded as an *intent* (`rag_and_web`, `web_search`) and implemented as a singleton node (`router_web_search`) reading directly from its own `node.config`.
This violates the new universal fan-out architecture where retrievers are defined dynamically via `config.data_sources` (e.g., `vector`, `sql`), allowing multiple retrievers of the same type (e.g. multiple vector DBs) to run in parallel.

**Goal**: Split RAG intent from web search execution. Web Search becomes just another `data_source` of type `web`. The `router_web_search` platform tool must be refactored to read its provider configuration locally from its specific data source binding, exactly like `router_retrieve` does.

## 2. Invariants & Migration Path

### Intent Separation
1. Remove `rag_and_web` and `web_search` specific intents entirely from `detect_intent`.
2. The user query conveys a generic "need for information" (`rag`).
3. The LLM `detect_intent` uses the `selected_sources` mechanism to choose the appropriate active data source (whether it is an internal vector DB or an external web search).

### Data Source Configuration
The user should be able to define web search within `data_sources` in the graph manifest:
```yaml
config:
  data_sources:
    - binding: "company_wiki"
      type: "vector"
    - binding: "google_global_search"
      type: "web"
      provider: "google"
      max_results: 5
    - binding: "searchapi_stub"
      type: "web"
      provider: "serper"
```
The node will then evaluate `__source_binding__` inside the `Send` payload to read the correct source dictionary during fan-out.

### Platform Tool Node Refactoring (`platform_tools/web_search.py`)
1. Read the `__source_binding__` from state (passed by `Send` fan-out).
2. Look up the specific data source configuration in `state["config"]["data_sources"]`.
3. Extract `provider`, `max_results`, and `search_kwargs` dynamically from the source config, instead of the static `node_config`.
4. Make execution flexible and pluggable: keep the `google` implementation (using `langchain_google_community`), and implement stubs for others (e.g., `serper`, `duckduckgo`).
5. Ensure the resulting string output is appended to the fan-out aggregate (`fanout_outputs`) to merge gracefully with vector and sql results in the `synthesizer` and `reflect` nodes.

## 3. Configuration Contract

The expected `WebSearchDataSourceConfig` embedded within the graph's `data_sources` array:
- `type`: Must be `"web"`
- `binding`: Unique string identifier (used by LLM for source selection)
- `description`: Textual context provided to the LLM (e.g., "Use this to search the live internet for recent news.")
- `provider`: `"google" | "serper" | "duckduckgo"` (others are stubs)
- `max_results`: integer indicating how many links to synthesize.

## 4. Graph Adjustments (`retrieval_augmented.yaml`)

**Before:**
`web: web_search` condition routing static intent to static node.

**After:**
The `condition_map` within `builder.py` and the `retrieval_augmented.yaml` template continues mapping the `web` data source type to the `web_search` node via `Send`.
No edge changes are required, just removing the intent override.



# ==========================================================================
# FILE: docs/plans/router/high_security_hardening.md
# ==========================================================================

# ContextRouter — Security Hardening

**Initiative**: `services/router/`
**Priority**: Medium
**Status**: 📋 Planning
**Date**: 2026-04-17
**Source**: Security scan verification (2026-04-17)

## 1. Context & Goal

Address security findings in the Router service: SQL validation weakness in the analytics pipeline and the fail-open Shield integration pattern. The Router is the primary user-facing entry point — input validation and security posture directly affect the attack surface.

**Rationale**: While SQL injection risk is contained (read-only replica) and fail-open is intentional for availability, these represent defense-in-depth gaps that should be systematically hardened.

## 2. Boundaries & Invariants

- All changes in `services/router/src/contextunity/router/`
- Must not break 717 existing tests
- SQL validation must not reject legitimate LLM-generated analytical queries
- Fail-open/fail-closed is a _config_ change, not a code removal

## 3. Execution Steps (Embedded ToDo)

### Phase 1: SQL Analytics Hardening
*Low risk (read-only replica) but defense-in-depth needed.*

- [ ] **1.1** Add SQL keyword blocklist to `validate_sql_syntax()` in `platform_tools/sql/helpers.py`:
  - Block: `DROP`, `TRUNCATE`, `ALTER`, `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `GRANT`, `REVOKE`
  - Case-insensitive, word-boundary matching
- [ ] **1.2** Add SQL query length limit (configurable, default 10,000 chars)
- [ ] **1.3** Consider optional `sqlglot` AST validation for structural safety (research feasibility)
- [ ] **1.4** Tests: verify blocklist catches mutations, allows valid SELECT/WITH/CTE queries

### Phase 2: Shield Integration Mode
*Depends on: [Shield Phase 6](../shield/high_service_hardening.md)*

- [ ] **2.1** Add `SHIELD_CHECK_MODE` config option: `fail_open` (default) | `fail_closed`
- [ ] **2.2** In `shield_check.py`: when `fail_closed`, Shield RPC failure → `ShieldCheckResult(blocked=True, reason="Shield unavailable")`
- [ ] **2.3** Add health check: Router startup verifies Shield is reachable when `fail_closed` mode is configured
- [ ] **2.4** Update AGENTS.md with config option documentation
- [ ] **2.5** Tests: fail-open allows on error, fail-closed blocks on error

### Phase 3: Exception Hygiene (Deferred — systematic)
*171 bare `except Exception` blocks across the codebase. Not a single fix.*

- [ ] **3.1** Audit `except Exception` blocks in Router — categorize as intentional resilience vs silent swallowing
- [ ] **3.2** Replace silent swallowing with at minimum `logger.exception()` calls
- [ ] **3.3** For gRPC stream handlers: keep broad catches but ensure `grpc_stream_error_handler` wrapper is used

## 4. User Review Required

> [!IMPORTANT]
> - Phase 1 (SQL) is self-contained and safe to implement standalone
> - Phase 2 depends on Shield having real `VerifyToken` — currently the fail-closed mode would block all requests since `VerifyToken` always returns True anyway
> - Phase 3 is a systematc debt cleanup — scope separately if needed


# ==========================================================================
# FILE: docs/plans/router/high_tools_architecture_consolidation.md
# ==========================================================================

# Router Tools Architecture Consolidation

**Initiative**: `services/router/`
**Priority**: High
**Status**: 📋 Planning
**Date**: 2026-05-11
**Depends on**: `high_manifest_tools_contract.md` (✅), `high_tool_binding_auth_contract_cleanup.md` (✅)

## 1. Context & Goal

The Router currently has **three separate tool subsystems** that overlap, creating ambiguity about where new tools belong and introducing unnecessary indirection for SQL execution:

| Subsystem | Location | Purpose | Registry |
|-----------|----------|---------|----------|
| **Module Tools** | `modules/tools/` | LangChain `BaseTool` instances for the Dispatcher Agent | `_tool_registry` (global dict) |
| **Platform Tools** | `cortex/compiler/platform_tools/` | Graph node executors for compiled graphs | `PlatformToolRegistry` (singleton) |
| **Tool Factory** | `service/tool_factory.py` | Creates `BaseTool` from manifest `tools:` declarations | Writes to `_tool_registry` |

### The Problem

1. **SQL has two execution paths that converge on BiDi**:
   - Factory path: `RegisterManifest` → `tool_factory._create_sql_tools()` → wraps `stream_executor_manager.execute()` as `BaseTool` → registered in `_tool_registry` → `sql_executor.make_execute_node()` looks it up via `get_tool()` → calls `tool.ainvoke()` → calls `stream_executor_manager.execute()`
   - Federated path: `federated.py` executor → calls `stream_executor_manager.execute()` directly
   - **Result**: 3 layers of indirection (factory → registry → platform tool) to reach the same BiDi call the federated executor does in one hop.

2. **`tool_factory.py` type switch is redundant**:
   - `sql` type: creates BiDi-wrapped `BaseTool` with SQL config. But the compiled graph already has `federated` nodes that call BiDi directly.
   - `bidi` type: creates BiDi-wrapped `StructuredTool`. Same as federated executor.
   - Both exist only because `RegisterManifest` materializes them for the `_tool_registry`, which is consumed by the Dispatcher Agent (legacy) and `sql_executor` platform tool (indirect).

3. **"Where do I add a tool?" is ambiguous**:
   - New project tool → declare in manifest as `federated:<name>` node? Or register via `tool_factory`?
   - New platform capability → add to `PlatformToolRegistry`? Or `modules/tools/`?
   - SQL analytics → use `sql_executor` platform tool? Or `federated` node directly?

### Rationale & Impact

- **Eliminates a dead-end indirection layer**: `tool_factory` creates tools only consumed by two places — the `sql_executor` platform tool and the Dispatcher Agent's tool discovery. Neither needs the factory abstraction.
- **Single execution path per tool kind**: federated tools use `federated.py` executor → BiDi. Platform tools use `platform.py` executor → `PlatformToolRegistry`. No hybrid paths.
- **Clear ownership**: removes the question of "where does this go?" for contributors and agents.

## 2. Boundaries & Invariants

### Must Preserve
- `federated:<name>` / `platform:<name>` namespace contract (from `high_tool_binding_auth_contract_cleanup`)
- `PlatformToolRegistry` typed dispatch with scope checks
- `secure_node` capability attenuation for both tool kinds
- `stream_executor_manager` BiDi protocol (the actual transport)
- Dispatcher Agent tool discovery (`discover_all_tools`) for legacy/agent-style execution
- Telemetry envelope parity between federated and platform tool results
- SQL-specific config (schema_description, forbidden_keywords, max_rows, statement_timeout) — just move where it's resolved

### Will Change
- `service/tool_factory.py` — eliminate or reduce to thin adapter
- `modules/tools/sql.py` + `sql_executor.py` — collapse SQL execution into federated executor config
- `modules/tools/__init__.py` — simplify `discover_all_tools` (remove factory-registered tools that are now federated nodes)
- `RegisterManifest` tool loop — stop creating `BaseTool` wrappers for federated tools

### Files Affected

```
services/router/src/contextunity/router/
├── service/
│   ├── tool_factory.py                    # DELETE or gut
│   └── mixins/registration.py             # Simplify tool loop
├── modules/tools/
│   ├── __init__.py                        # Simplify discover_all_tools
│   └── sql.py                            # Keep as utility, decouple from BaseTool
├── cortex/compiler/
│   ├── node_executors/
│   │   └── federated.py                   # Add SQL-aware config resolution
│   └── platform_tools/helpers/
│       └── sql_executor.py                # DELETE — federated executor handles it
```

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Audit & Map Current Tool Flows

- [ ] **1.1** Trace every call-site of `create_tool_from_config` — confirm it's only `registration.py:210`
- [ ] **1.2** Trace every call-site of `modules/tools/sql.create_sql_tools` — confirm it's only `tool_factory.py:130`
- [ ] **1.3** Trace every call-site of `sql_executor.make_execute_node` — identify which graph builder wires it
- [ ] **1.4** Trace every call-site of `get_tool()` from `modules/tools/__init__` — confirm consumers
- [ ] **1.5** Map which manifest `tools:` declarations currently exist across projects (traverse, nszu, etc.)

**Why**: Ensure no hidden consumers break. The factory may be used by tests or CLI paths we haven't traced.

### Phase 2: Extend Federated Executor for SQL Config

- [ ] **2.1** Add SQL-specific config resolution to `federated.py` executor:
  ```python
  # In make_federated_node(), read from node_config:
  sql_config = {
      "schema_description": node_config.get("schema_description", ""),
      "max_rows": node_config.get("max_rows", 500),
      "statement_timeout_ms": node_config.get("statement_timeout_ms", 5000),
      "forbidden_keywords": node_config.get("forbidden_keywords", []),
  }
  ```
  These are passed through to `stream_executor_manager.execute()` as part of `args`.

- [ ] **2.2** Move SQL syntax pre-validation (`validate_sql_syntax`) into the federated executor's SQL-aware path (or keep in a shared utility)

- [ ] **2.3** Add result sanitization (Decimal→float) to federated executor's SQL path — currently lives only in `sql_executor.py`

**Why**: The federated executor already calls BiDi directly. Adding SQL config resolution here eliminates the factory→registry→platform-tool indirection.

### Phase 3: Migrate Manifest Tool Declarations to Graph Nodes

- [ ] **3.1** In `RegisterManifest`, stop calling `create_tool_from_config` for tools that are already declared as `federated:<name>` node bindings in the graph. The graph compiler already routes them to `federated.py`.

- [ ] **3.2** For backward compatibility, keep `tool_factory` as a thin shim that only registers tools in `_tool_registry` for the Dispatcher Agent's `discover_all_tools`. Mark it deprecated.

- [ ] **3.3** Update project manifests: ensure all SQL/BiDi tools are declared as `federated:<name>` graph nodes with config, not as top-level `tools:` entries that need factory materialization.

**Why**: The compiled graph path is the canonical execution path. Factory-registered tools are only needed by the legacy Dispatcher Agent path.

### Phase 4: Delete `sql_executor.py` Platform Tool

- [ ] **4.1** Remove `sql_executor.make_execute_node` — its job is now done by the federated executor with SQL config
- [ ] **4.2** Remove `sql_executor` registration from `PlatformToolRegistry` (if registered)
- [ ] **4.3** Keep `modules/tools/sql.py` as a utility module (`validate_sql_syntax`, `SqlResultDict`, `SQLToolConfig`) — but decouple from `BaseTool` creation

**Why**: `sql_executor` is a platform tool that wraps a registry tool that wraps a BiDi call. The federated executor does the BiDi call directly.

### Phase 5: Simplify `discover_all_tools`

- [ ] **5.1** Remove the SQL tool discovery no-op block (L310-318 in `__init__.py` — imports but does nothing)
- [ ] **5.2** Document that `discover_all_tools` is for the Dispatcher Agent only, not for compiled graphs
- [ ] **5.3** Consider: should federated tools appear in `discover_all_tools` at all? The Dispatcher Agent uses LangChain tool-calling, which is a different execution model from compiled graph federated nodes.

**Why**: Cleanup. The current discovery function has dead code and confusing overlap with the graph compiler's tool resolution.

### Phase 6: Verification

- [ ] **6.1** Run existing Router test suite — confirm no regressions
- [ ] **6.2** Test SQL analytics flow end-to-end: manifest → graph compilation → federated SQL execution → result
- [ ] **6.3** Test Dispatcher Agent flow: ensure `discover_all_tools` still returns platform tools (brain, shield, memory, etc.)
- [ ] **6.4** Run `ty check` — zero new diagnostics
- [ ] **6.5** Run `ruff check` — zero new violations

### Phase 7: Documentation & Hygiene

- [ ] **7.1** Update Router AGENTS.md / skills with the consolidated tool architecture
- [ ] **7.2** Add architecture diagram to Router docs showing the two canonical paths:
  - **Compiled Graph**: manifest node → `federated.py`/`platform.py` executor → BiDi/PlatformRegistry
  - **Dispatcher Agent**: `discover_all_tools` → LangChain tool-calling → SecureTool
- [ ] **7.3** Run MemPalace sync for changed files

## 4. Target Architecture

After this consolidation, the tools architecture is:

```
┌─────────────────────────────────────────────────────────────────┐
│                     Project Manifest                            │
│  graph:                                                         │
│    cu-rag:                                                      │
│      nodes:                                                     │
│        - name: search                                           │
│          type: tool                                              │
│          tool_binding: platform:brain_search                    │
│        - name: sql_exec                                         │
│          type: tool                                              │
│          tool_binding: federated:medical_sql                    │
│          config:                                                │
│            schema_description: "..."                             │
│            max_rows: 500                                        │
└──────────────┬──────────────────────────────────────────────────┘
               │
        ┌──────┴──────┐
        │  Compiler   │
        └──────┬──────┘
               │
    ┌──────────┼──────────┐
    ▼                     ▼
┌─────────────┐   ┌──────────────┐
│  platform   │   │  federated   │
│  executor   │   │  executor    │
│             │   │              │
│ PlatformTool│   │ stream_exec  │
│  Registry   │   │  _manager    │
│ (brain,     │   │ (BiDi gRPC)  │
│  shield,    │   │              │
│  zero, etc) │   │ SQL config   │
│             │   │ resolved     │
│             │   │ from node    │
│             │   │ config       │
└─────────────┘   └──────────────┘
       ▲
       │
┌──────┴──────────────────────────┐
│  Dispatcher Agent (Legacy)      │
│  discover_all_tools()           │
│  → brain_memory, privacy,       │
│    security, redis, gcs tools   │
│  → SecureTool wrappers          │
│  → LangChain tool-calling       │
└─────────────────────────────────┘
```

**Key invariants**:
- `platform:<name>` → `PlatformToolRegistry` → Router-owned execution
- `federated:<name>` → `stream_executor_manager` → Project-owned execution via BiDi
- SQL is a flavor of federated — config comes from the node, execution stays in the project
- `tool_factory.py` is deleted — no intermediate BaseTool wrappers for federated tools
- `modules/tools/` is exclusively for the Dispatcher Agent's tool-calling path

## 5. User Review Required

> [!IMPORTANT]
> **High-risk changes:**
> 1. **`tool_factory.py` deletion** — this is used in `RegisterManifest`. All projects that declare `tools:` in their manifest bundle will need their tool declarations verified.
> 2. **`sql_executor.py` deletion** — any graph template that wires `sql_executor.make_execute_node` as a platform tool will need migration.
> 3. **Backward compatibility**: Phase 3.2 keeps a deprecated shim. Should we keep it or hard-cut?
>
> Please review and approve before execution.


# ==========================================================================
# FILE: docs/plans/router/high_unified_graph_architecture.md
# ==========================================================================

# Unified Graph Architecture — Master Coordination Plan

> **Status**: ✅ COMPLETE — Core Architecture Delivered
> **Created**: 2026-04-13
> **Completed**: 2026-04-17
> **Priority**: HIGH
> **Scope**: ContextRouter Graph Architecture

This plan coordinated the Router's transition to a fully manifest-driven graph architecture. All core phases (1–8) are complete. Remaining work lives in subordinate plans (extension migrations, autonomous generation, LangChain removal).

---

## 1. Governing Principles

### 1.0 Security by Construction

> **The compiler cannot produce an unsecured graph.** Security is a structural property, not a configuration option.

Every node compiled by `build_local_graph()` is unconditionally wrapped with `make_secure_node()`. There is no code path, flag, or API that bypasses this. Token attenuation, provenance tracking, tenant isolation, and prompt integrity verification are embedded in the compilation process itself.

A graph or plugin that exists in the system is, by definition, secured by all platform mechanisms: `ContextToken` (permissions + TTL + tenant + provenance), `Worker` (process isolation), `Shield` (policy enforcement + secrets), `Zero` (PII protection).

### 1.1 Plugin vs Manifest — Decision Matrix

> **Manifest YAML defines graphs. Plugins extend Router capabilities.**

These are two complementary layers with **zero overlap**. The plugin system is implemented in `core/plugins.py` (`PluginManifest`, `PluginContext`, capability-mediated access). See [Plugin Architecture](./done/high_yaml_plugins_migration.md) for history.

| Question | Answer |
|:---------|:-------|
| Need a new graph pipeline? | → Manifest YAML in `contextunity.project.yaml` |
| Need a new LLM provider? | → Plugin with `providers` capability (`plugin.yaml` + `on_load(ctx)`) |
| Need a new internal tool for graphs? | → Register in `PlatformToolRegistry` |
| Need a new external tool from a plugin? | → Plugin with `tools` capability |
| Need to customize an existing graph template? | → `overrides:` section in project manifest |
| Need async/durable operations? | → Worker workflow via manifest `worker:` section |
| Need domain-specific graph (e.g., commerce)? | → Manifest YAML owned by the extension/project, **never** a plugin |

### 1.2 Manifest Compatibility Guarantee

Consumer projects define `router.graph` as a **map of named graph entries** in their `contextunity.project.yaml`. The compiler transition was transparent:

- **Before compiler**: Router resolved `template: sql_analytics` → launched imperative Python-coded graph.
- **After compiler** (Phase 1–8): `build_local_graph()` compiles `nodes:` and `edges:` directly from YAML → `StateGraph`. Templates are YAML files, `overrides:` deep-merge onto defaults.

**No manifest breaking changes.** The `bootstrap_django()` / `bootstrap_standalone()` SDK entry points and `SyncRouterClient` / `AsyncRouterClient` remain unchanged.

### 1.3 Manifest Versioning

Manifests declare their schema version via `apiVersion`:

```yaml
apiVersion: "contextunity/v1alpha6"
kind: "ContextUnityProject"
```

**Current state:**
- **`v1alpha6`** — current schema. Multi-graph map format. `router.graph` is `dict[str, RouterGraph]`. Graph `id` auto-populated from map key.
- **`v1beta1`** — next milestone: schema stabilization. Backward-compatible additions only.
- **`v1`** — GA. No breaking changes. New fields additive only.

The compiler validates `apiVersion` at registration time. Unknown versions → registration rejected (fail-closed).

### 1.4 Node Type Taxonomy (canonical)

The compiler supports **three node types** and **one annotation**:

| Type | Where it runs | Compiler function | Example |
|:-----|:-------------|:-----------------|:--------|
| `llm` | Router → LLM API | `make_llm_node()` | `model_registry.create_llm()` |
| `federated` | Consumer project (BiDi gRPC) | `make_federated_node()` | execute_sql, export_products |
| `platform` | Platform service (gRPC) or Router capability | `make_platform_node()` | brain_search, shield_scan, zero_anonymize, worker_start_workflow, **router_detect_intent, router_retrieve, router_generate** |

**Annotation** (not a separate type):
- `pii_masking: true` on any `llm` node → compiler wraps the node with Zero.Anonymize (pre-LLM) and Zero.Deanonymize (post-LLM). This is a compile-time wrapper, not an independent node in the graph.

---

## 2. Architecture Overview

### 2.1 The Compiler Model

```
contextunity.project.yaml          Router Core                     Platform Services
─────────────────────────          ───────────                     ─────────────────
router:                            ┌─────────────────┐
  graph:                     ──►   │ Graph Compiler   │            ┌──────────────────┐
    gardener:                      │ (builder.py)     │       ──►  │ Brain (gRPC)     │
      template: yaml:gardener      │                  │            │  search, memory,  │
    enricher:                      │ Resolves:        │            │  KG, upsert       │
      template: yaml:enricher     │  - templates     │            └──────────────────┘
                                   │  - plugins       │            ┌──────────────────┐
  tools:                           │  - platform tools│       ──►  │ Shield (gRPC)    │
    - name: execute_sql            │  - state routing │            │  scan, policy,    │
      execution: federated         │  - security      │            │  secrets, crypto  │
                                   │    (make_secure_ │            └──────────────────┘
                                   │     node on ALL) │            ┌──────────────────┐
                                   └─────────────────┘       ──►  │ Zero (gRPC)      │
                                          │                        │  anonymize, PII   │
                                          │                        └──────────────────┘
                                          │                        ┌──────────────────┐
                                          ├──────────────────────► │ Worker (gRPC)    │
                                          │                        │  workflows, code  │
                                          │                        └──────────────────┘
                                          │                        ┌──────────────────┐
                                          └──────────────────────► │ BiDi Tool Handler│
                                                                   │ (project-side)   │
                                                                   └──────────────────┘
```

For node type taxonomy, internal tool catalog, config hierarchy, and template YAML examples — see [Graph Compiler §2–4](./done/high_graph_compiler.md).

### 2.2 RegisterManifest Flow (SDK → Compiler → Dispatcher)

When a project starts, the SDK sends the manifest to Router via gRPC:

```
Project startup (Django/Standalone)
    │
    ▼
bootstrap_django() / bootstrap_standalone()
    ├── Loads contextunity.project.yaml
    ├── Resolves prompt_refs to actual prompt strings
    ├── Registers @federated_tool handlers
    ├── Signs ContextToken (HMAC or Shield)
    │
    ▼
RegisterManifest gRPC call → Router
    │
    ▼
Router receives ManifestBundle
    ├── 1. apiVersion validation (fail-closed on unknown)
    ├── 2. Multi-graph iteration (dict[str, GraphEntry])
    ├── 3. Per-graph: Template resolution (template name → loads YAML from templates/)
    ├── 4. Per-graph: Override merge (deep-merge consumer overrides onto template)
    ├── 5. Per-graph: Federated binding validation (template nodes ↔ declared handlers)
    ├── 6. Per-graph: Schema validation (Pydantic, fail-closed)
    ├── 7. Per-graph: Compilation (build_from_template() → LangGraph StateGraph)
    ├── 8. Per-graph: Security wrapping (make_secure_node() on EVERY node)
    │
    ▼
Dispatcher registers all compiled graphs as routing targets
    └── Token permissions (graph:{graph_id}) gate access
```

### 2.3 Hot Reload

When a project re-registers with an updated manifest:

1. Router receives new `RegisterManifest` call for an already-registered `tenant`.
2. Deregisters all existing graphs and tools for that project.
3. Validates and compiles each new graph (same pipeline as above).
4. Atomically swaps: compile-first-then-register. If compilation fails, old registry untouched.
5. Hash idempotency: if manifest hash matches, skip re-registration entirely.

No Router restart required. Implemented and production-ready.

---

## 3. Delivered Architecture

### 3.1 YAML Templates (8 production templates)

| Template | File | Purpose |
|:---------|:-----|:--------|
| `retrieval_augmented` | `retrieval_augmented.yaml` | RAG pipeline (intent → retrieve → ground → generate → reflect → suggest) |
| `gardener` | `gardener.yaml` | Product normalization (fetch → deterministic + LLM classify → write) |
| `enricher` | `enricher.yaml` | Product enrichment (prepare → enrich → review) |
| `news_pipeline` | `news_pipeline.yaml` | Content harvesting + generation pipeline |
| `rlm_bulk_matcher` | `rlm_bulk_matcher.yaml` | RLM-powered bulk product matching |

Both `rag_retrieval` and `sql_analytics` template aliases resolve to `retrieval_augmented`.

### 3.2 Platform Tools (30+ registered tools)

Self-contained platform tool files in `compiler/platform_tools/`:

| Domain | Tools | Files |
|:-------|:------|:------|
| **Router (universal)** | extract, intent, retrieve, generate, ground, reflect, suggest, no_results, visualize, rlm, content (7 content tools), synthesizer, formatter | Top-level `.py` files |
| **Router (SQL)** | sql_plan, sql_verify | `sql/` subdirectory |
| **Brain** | search, memory_read/write, blackboard_read/write, kg_query, upsert | `brain.py` |
| **Shield** | scan, evaluate_policy, check_compliance, record_audit, encrypt, decrypt | `shield.py` |
| **Zero** | anonymize, deanonymize, scan_pii, process_prompt | `zero.py` |
| **Worker** | start_workflow, get_status, execute_code, register_schedules | `worker.py` |
| **Text** | language_tool | `language.py` |
| **Web** | web_search | `web_search.py` |

### 3.3 Test Coverage

609 unit tests passing, 1 skipped (as of 2026-04-17). Zero regressions across all refactoring phases.

---

## 4. Phase Execution Summary

```mermaid
graph TD
    P1["Phase 1: Core Node Executors ✅"]
    P2["Phase 2: Platform Tool Registry ✅"]
    P3["Phase 3: Config Resolution & State Routing ✅"]
    P4["Phase 4: Template System ✅"]
    P5["Phase 5: Router Platform Tools ✅"]
    P5b["Phase 5b: Universal Content Tools ✅"]
    P5c["Phase 5c: Domain Internal Refactoring ✅"]
    P5d["Phase 5d: RLM Platform Tool ✅"]
    P5e["Phase 5e: Platform Tools Restructuring ✅"]
    P6["Phase 6: Unified retrieval_augmented ✅"]
    P7["Phase 7: Documentation ✅"]
    P8["Phase 8: Multi-Graph Manifest ✅"]
    EXT["Extension Migration ⭕"]
    P9["Phase 9: Autonomous Graph Generation"]
    LC["Drop LangChain (deferred)"]

    P1 --> P2
    P2 --> P3
    P3 --> P4
    P4 --> P5
    P5 --> P5b
    P5b --> P5c
    P5b --> P5d
    P5d --> P5e
    P5c --> EXT
    P5e --> EXT
    P8 --> EXT
    P5 --> P6
    P6 --> P9
    P5b --> P7
    P5b --> P8

    style P1 fill:#a9dfbf
    style P2 fill:#a9dfbf
    style P3 fill:#a9dfbf
    style P4 fill:#a9dfbf
    style P5 fill:#a9dfbf
    style P5b fill:#a9dfbf
    style P5c fill:#a9dfbf
    style P5d fill:#a9dfbf
    style P5e fill:#a9dfbf
    style P6 fill:#a9dfbf
    style P7 fill:#a9dfbf
    style P8 fill:#a9dfbf
    style EXT fill:#f9e79f
    style P9 fill:#f7dc6f
    style LC fill:#f9e79f
```

| Phase | Plan | Summary | Status |
|:------|:-----|:--------|:-------|
| **1–3** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 1–3 | Core node executors, platform tool registry, config resolution | ✅ |
| **4** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 4 | Template system (loader, override merge, prompt resolver) | ✅ |
| **5** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5 | Router platform tools (`router_*`), RAG/SQL YAML templates | ✅ |
| **5b** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5b | Universal content tools (7 tools) + domain YAML templates | ✅ |
| **5c** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5c | Wiring cleanup — YAML-first resolution, stale agent removal | ✅ |
| **5d** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5d | RLM platform tool (`router_rlm_process`) + `rlm_bulk_matcher.yaml` | ✅ |
| **5e** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5e | Platform tools restructuring — self-contained files, domain separation | ✅ |
| **6** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 6 | Unified `retrieval_augmented` template (RAG + SQL aliases) | ✅ |
| **7** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 7 | Documentation (AGENTS.md, README.md, docs/website) | ✅ |
| **8** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 8 | Multi-graph manifest (`router.graph` map, per-graph federated tools, v1alpha6) | ✅ |
| **EXT** | [Commerce](../_extensions/commerce/high_manifest_integration.md), [News Engine](../_extensions/news/done/high_manifest_integration.md) | Domain extensions → manifest-driven | ⭕ |
| **9** | [Autonomous Generation](./high_autonomous_graph_generation.md) | Meta-planner, task DAG, swarm | Planned |
| **⊥** | [Drop LangChain](./high_drop_langchain.md) | Deferred, independent track | Deferred |

---

## 5. Remaining Work (Owned by Subordinate Plans)

### 5.1 Commerce Extension Migration ⭕

**Owner**: [Commerce: Manifest Integration](../_extensions/commerce/high_manifest_integration.md)

- Phases 1–3 complete: multi-graph manifest, federated tool handlers, `router_graph/` removed, zero Router deps.
- **Remaining**:
  - [ ] **2.5** Integration validation: federated tools execute correctly end-to-end via BiDi (needs live services).
  - [ ] **Phase 4** Worker workflows via manifest (gardener/enricher/matcher schedules → Temporal).

### 5.2 News Engine Migration ✅

**Owner**: [News Engine: Manifest Integration](../_extensions/news/done/high_manifest_integration.md)

- Option B chosen and executed: extension removed from monorepo. Content tools wired as Router platform tools. Consumer migration → Pink Pony project.
- **Remaining** (Pink Pony project scope):
  - [ ] Switch `pinkpony` manifest from imperative to `template: yaml:news_pipeline`.
  - [ ] Remove `contextunity-ext-newsengine` from project dependencies.

### 5.3 Autonomous Graph Generation

**Owner**: [Autonomous Graph Generation](./high_autonomous_graph_generation.md)

Meta-planner, task DAG, dynamic graph synthesis. Future roadmap.

### 5.4 Drop LangChain

**Owner**: [Drop LangChain](./high_drop_langchain.md)

Native SDK migration. Deferred, independent track.

---

## 6. Alignment with Canonical Contract

This architecture is fully aligned with the [Unified Project Manifest](../_platform/done/unified_project_manifest.md):

| Manifest concept | Implementation |
|:---|:---|
| `router.graph.<name>.template` | Compiler resolves YAML template → nodes/edges → StateGraph |
| `router.graph.<name>.builtin` | Selects a platform-owned graph such as `dispatcher` |
| `router.graph.<name>.overrides` | Deep-merge per-node config onto template defaults |
| `router.graph.<name>.toolkits` | Scoped toolkit bindings; generated bundle tools satisfy template `federated:*` nodes |
| `nodes[]` / `edges[]` without `template` or `builtin` | Project defines full inline graph topology |
| `worker.mode: durable-orchestrator` | Batch API → Worker workflows (not graph nodes) |
| SDK `register_and_start()` | Manifest compilation → bundle → RegisterManifest gRPC |

### Project Integration Example (v1alpha6 Multi-Graph)

A commerce project using multiple graph templates:

```yaml
apiVersion: "contextunity/v1alpha6"
kind: "ContextUnityProject"
project:
  id: "my_commerce"
  tenant: "my_tenant"

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }
  worker: { enabled: true }

router:
  default_graph: cu-rag
  toolkits:
    - CommerceTools

  graph:
    # ── Product Normalization ──
    gardener:
      template: "yaml:gardener"
      overrides:
        classify:
          config:
            model: vertex/gemini-2.5-flash

    # ── Product Enrichment ──
    enricher:
      template: "yaml:enricher"
      overrides:
        enrich:
          config:
            model: openai/gpt-4o
        review:
          config:
            model: anthropic/claude-sonnet-4

    # ── RLM Bulk Matcher ──
    rlm-matcher:
      template: "yaml:rlm_bulk_matcher"
      overrides:
        iterate_brands:
          config:
            model: rlm/gpt-5-mini

    # ── RAG Chat ──
    cu-rag:
      template: "yaml:retrieval_augmented"

    # ── SQL Analytics ──
    analytics:
      nodes:
        - name: sql_agent
          type: agent
          model: openai/gpt-5-mini
          tools:
            - federated:execute_sql
      edges:
        - from: __start__
          to: sql_agent
        - from: sql_agent
          to: __end__
```

Each graph is independently compiled, secured, and registered. The `default_graph` determines which graph handles requests when no explicit graph ID is specified.

---

## 7. Subordinate Plans Index

| Plan | Status | Location |
|:-----|:-------|:---------|
| Graph Compiler (Phases 1–8) | ✅ Done | [done/high_graph_compiler.md](./done/high_graph_compiler.md) |
| Commerce Manifest Integration | ⭕ Phase 4 pending | [_extensions/commerce/high_manifest_integration.md](../_extensions/commerce/high_manifest_integration.md) |
| News Engine Manifest Integration | ✅ Done (Option B) | [_extensions/news/done/high_manifest_integration.md](../_extensions/news/done/high_manifest_integration.md) |
| Autonomous Graph Generation | Planned | [high_autonomous_graph_generation.md](./high_autonomous_graph_generation.md) |
| Autonomous Model Distillation | Planned | [high_autonomous_model_distillation.md](./high_autonomous_model_distillation.md) |
| Brain: Flat Memory Architecture | Active | [brain/high_flat_memory_architecture.md](../brain/high_flat_memory_architecture.md) |
| Drop LangChain | Deferred | [high_drop_langchain.md](./high_drop_langchain.md) |

**Absorbed Plans (archived in `done/`):**
- ~~high_security_mitigation.md~~ — Security items absorbed as per-phase Security DoD in Graph Compiler
- ~~mid_manifest_graph_selection.md~~ — Dynamic Sub-Graph Injection merged into §2.2
- ~~high_yaml_plugins_migration.md~~ — Plugin architecture superseded by manifest templates


# ==========================================================================
# FILE: docs/plans/router/high_zero_absorption_into_router.md
# ==========================================================================

# Zero → Router Absorption (RouterShadower)

**Initiative**: `services/zero/` → `services/router/src/contextunity/router/cortex/privacy/`
**Priority**: High
**Status**: 🚧 In Progress

## 1. Context & Goal

**What**: Absorb `contextunity.zero` service into `contextunity.router` as the internal `cortex/privacy/` package. Zero ceases to exist as a standalone gRPC service.

**Rationale**: The RFC canonical model defines 5 services (Router, Brain, Worker, Shield, Forge). Zero is not one of them — its logic belongs to **RouterShadower** (PII masking, privacy proxy, persona injection). Currently Router already imports zero's code via lazy imports; zero's gRPC server adds unnecessary deployment complexity and network overhead for what is fundamentally an in-process privacy pipeline.

**Key decisions** (confirmed):
- **Full merge** — code moves into `router/cortex/privacy/`, not an extension library
- **PII always-on** by default for every LLM call. Disable only via explicit `privacy.pii: false` in router policy
- **BulkRunner** → platform tool scaffold (`privacy_bulk_scan`)
- **ZeroGraph** → dropped (redundant with `secure_node` wrapping)
- **PersonaEngine** → becomes LLM node property. Node-level > global policy. Default persona: "ContextUnity Harmless Agent"
- **Schema bump**: `v1alpha6` → `v1alpha7` (confirmed)
- **Tool rename**: `zero_*` → `privacy_*` (no aliases)
- **traverse/tagrai**: will get explicit `privacy.pii: false` (PII was disabled before, keep disabled)
- **Persona hierarchy**: `node.persona` overrides `router.policy.privacy.persona_template`
- **Zero plans**: moved to `docs/plans/router/` (done/ for completed, active for egress proxy)

## 2. Boundaries & Invariants

### Files affected
| Area | Files |
|------|-------|
| **Source (delete after)** | `services/zero/` (2961 LOC source, 1792 LOC tests) |
| **Target** | `services/router/src/contextunity/router/cortex/privacy/` (new package) |
| **Manifest models** | `packages/core/src/contextunity/core/manifest/models.py` (remove `ZeroSection`, `services.zero`) |
| **Manifest router** | `packages/core/src/contextunity/core/manifest/router.py` (add `PrivacyPolicy` to `RouterPolicy`) |
| **Manifest generators** | `packages/core/src/contextunity/core/manifest/generators.py` (remove `pii_masking` per-node, make global) |
| **Secure node** | `services/router/src/contextunity/router/cortex/secure_node.py` (PII always-on) |
| **Privacy tools** | `services/router/src/contextunity/router/modules/tools/privacy_tools.py` (remove gRPC dual-path) |
| **Platform tools** | `services/router/src/contextunity/router/cortex/compiler/platform_tools/zero.py` → `privacy.py` |
| **Builder** | `services/router/src/contextunity/router/cortex/builder.py` (remove ZeroGraph import) |
| **pyproject.toml** | Root + `services/router/pyproject.toml` (remove zero workspace/dep) |
| **CI** | `.github/workflows/ci.yml` (remove zero test job) |
| **Docs** | README, AGENTS.md, architecture.md, LLM context, website sidebar |
| **Project manifests** | `projects/nszu/`, `projects/traverse/`, `projects/tagrai/` |
| **Plans** | `docs/plans/zero/` deleted; files moved to `docs/plans/router/done/` and `docs/plans/router/` |

### Invariants (must NOT break)
- Existing PII masking behavior in `nszu` project (medical data protection)
- ContextToken SPOT principle — token carries tenant/permissions
- gRPC interceptor chain for Router
- Platform tool registry contract
- Manifest schema version bump to `v1alpha7` (breaking: removes `zero` section)
- All Router tests must pass after migration

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Create privacy package in Router
- [ ] Create `services/router/src/contextunity/router/cortex/privacy/__init__.py`
- [ ] Copy masking engine: `zero/masking/` → `privacy/masking/` (config, contracts, defaults, encryption, masker, scanner, store, tokens, unmasker, rules/)
- [ ] Copy `zero/anonymizer.py` → `privacy/anonymizer.py`
- [ ] Copy `zero/proxy.py` → `privacy/proxy.py`
- [ ] Copy `zero/schemas.py` → `privacy/schemas.py`
- [ ] Copy `zero/middleware.py` → `privacy/middleware.py`
- [ ] Copy `zero/qa.py` → `privacy/qa.py` (BulkRunner)
- [ ] Rewrite all internal imports from `contextunity.zero.*` → `contextunity.router.cortex.privacy.*`
- [ ] Copy `zero/persona.py` → `privacy/persona.py` (PersonaEngine, to be refactored in Phase 4)
- [ ] Verify: `uv run ruff check services/router/` passes with new modules

### Phase 2: Rewire Router consumers to local privacy
- [ ] **privacy_tools.py**: Remove gRPC dual-path (`_get_grpc_stub`, `_grpc_call`, `_use_rpc`). All calls become direct local imports from `cortex.privacy`
- [ ] **platform_tools/zero.py** → rename to `platform_tools/privacy.py`:
  - Rename `zero_anonymize` → `privacy_anonymize` (or keep as alias for compat)
  - Rename `zero_deanonymize` → `privacy_deanonymize`
  - Rename `zero_scan_pii` → `privacy_scan_pii`
  - Rename `zero_process_prompt` → `privacy_process_prompt`
  - Remove gRPC `_get_zero_client()` — use local `ProxyService`
  - Update `register_zero_tools()` → `register_privacy_tools()`
- [ ] **platform_tools/__init__.py**: Update import from `.zero` to `.privacy`
- [ ] **builder.py**: Remove `from contextunity.zero.graph import build_zero_graph` import
- [ ] **pii.py** (`cortex/utils/pii.py`): Update docstrings from "contextunity.zero" references
- [ ] **BulkRunner**: Register as platform tool `privacy_bulk_scan` scaffold in `platform_tools/privacy.py`
- [ ] Verify: All Router tests pass

### Phase 3: PII always-on + manifest schema
- [ ] **secure_node.py**:
  - Remove `_zero_on = bool((_services.get("zero") or {}).get("enabled"))` check
  - PII anonymize/deanonymize runs by default on every LLM node
  - Add new policy check: skip PII only if `router.policy.privacy.pii` is explicitly `false`
  - Remove `"zero:check_pii"`, `"zero:anonymize"` scope requirements — privacy is always available
  - Update provenance from conditional `zero:pii_applied` to always-present
- [ ] **Manifest models** (`models.py`):
  - Remove `ZeroSection` class
  - Remove `zero: ZeroSection | None` from `ContextUnityProject`
  - Remove `zero: ServiceEnablement | None` from `ServicesSection`
  - Bump `apiVersion` to `"contextunity/v1alpha7"`
- [ ] **Manifest router** (`router.py`):
  - Add `PrivacyPolicy` model to `RouterPolicy`:
    ```python
    class PrivacyPolicy(BaseModel):
        model_config = ConfigDict(extra="forbid")
        pii: bool = True  # Default: always on
        persona_template: str | None = None  # Default: ghost-in-the-shell
    ```
  - Add `privacy: PrivacyPolicy | None = None` to `RouterPolicy`
  - Remove `pii_masking: bool | None = None` from `RouterNode` (global, not per-node)
- [ ] **Manifest generators** (`generators.py`):
  - Remove per-node `pii_masking` aggregation logic
  - Privacy policy comes from `router.policy.privacy`
- [ ] **Project manifests**: Update `nszu`, `traverse`, `tagrai`:
  - Remove `zero: { enabled: true/false }` from `services:`
  - Remove `zero:` top-level section
  - Add `privacy:` to `router.policy:` where PII was explicitly enabled
  - Update `apiVersion` to `v1alpha7`
- [ ] Verify: Manifest validation tests pass with new schema

### Phase 4: PersonaEngine → LLM node property
- [ ] Add `persona` field to `RouterNode` model:
  ```python
  persona: str | None = None  # Template name or inline system prompt
  ```
- [ ] Create default template file `ghost-in-the-shell.yml` in `cortex/privacy/templates/`
- [ ] Integrate persona injection into LLM node executor:
  - If `node.persona` is set → inject persona system prompt from template or inline
  - If `router.policy.privacy.persona_template` is set → use as default for all nodes
  - Template resolution: check `cortex/privacy/templates/{name}.yml`
- [ ] Move persona logic from `privacy_tools.py` tool into node executor
- [ ] Update secure_node to apply persona before LLM call (after PII masking)
- [ ] Verify: Persona injection tests pass

### Phase 5: Migrate tests
- [ ] Copy `services/zero/tests/masking/` → `services/router/tests/unit/privacy/masking/`
- [ ] Copy relevant tests from `services/zero/tests/` → `services/router/tests/unit/privacy/`:
  - `test_anonymizer.py`
  - `test_middleware.py`
  - `test_persona.py`
  - `test_config.py` (merge relevant parts into router config tests)
  - `test_proxy.py`
  - `test_qa.py`
  - `test_encryption.py`
- [ ] Drop: `test_graph.py` (ZeroGraph dropped), `test_service.py` (gRPC servicer dropped), `test_interceptors.py` (gRPC interceptors dropped), `test_config.py` (ZeroConfig merged)
- [ ] Update test imports from `contextunity.zero.*` → `contextunity.router.cortex.privacy.*`
- [ ] Run full Router test suite: `uv run --package contextunity-router pytest`
- [ ] Run mutation tests: `mise run mutate` (router changes)

### Phase 5.5: Migrate zero:* permission scopes
- [ ] Rename `Permissions.ZERO_ANONYMIZE` → `Permissions.PRIVACY_ANONYMIZE` = `"privacy:anonymize"`
- [ ] Add `PRIVACY_DEANONYMIZE = "privacy:deanonymize"`
- [ ] Add `PRIVACY_CHECK_PII = "privacy:check_pii"`
- [ ] Update `DEFAULT_PERMISSIONS` and `NAMESPACE_PROFILES`
- [ ] Update `secure_node.py` scope requirements from `zero:*` → `privacy:*`
- [ ] Absorb `high_security_mitigation.md` items:
  - M3.1 (eager session destruction) → verify in `privacy/proxy.py` `finally: destroy_session()`
  - M3.2 (hardened TTL) → add `PRIVACY_SESSION_MAX_TTL=60` to RouterConfig
  - M3.3 (container hardening) → N/A, no separate container
  - M3.4 (metrics) → add `privacy_sessions_active` metric to Router

### Phase 6: Delete services/zero and update ecosystem
- [ ] Remove `services/zero/` directory entirely
- [ ] Remove `contextunity-zero` from root `pyproject.toml` workspace members
- [ ] Remove `contextunity-zero` from root `pyproject.toml` dev-dependencies
- [ ] Remove `contextunity-zero` dependency from `services/router/pyproject.toml`
- [ ] Update `.github/workflows/ci.yml` — remove zero test job
- [ ] Update `README.md` — remove zero from architecture tree
- [ ] Update `.agents/AGENTS.md` — remove zero service description
- [ ] Update `docs/architecture.md` — remove zero row, add privacy note to Router
- [ ] Update LLM context files (`01_docs.md`, `03_rules_skills_agents.md`, `04_plans_active.md`)
- [ ] Update `contextunity-spatial-internals` skill (references zero)
- [ ] Update `services/workshop/src/contextunity/workshop/mcp/tools/devtools.py` — remove `contextunity.spatial` (already done), remove `contextunity.zero`
- [x] Archive zero plans: moved to `docs/plans/router/done/` (completed plans) and `docs/plans/router/` (egress proxy)
- [x] Delete `docs/plans/zero/` directory
- [ ] Update website sidebar: `docs/website/astro.config.mjs`
- [ ] Update `.agents/lessons.md` — add entry about zero absorption
- [ ] Update `high_zero_trust_egress_proxy.md` — rewrite for Router-internal architecture (no gRPC to zero)
- [ ] Run `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py`
- [ ] MemPalace: file new drawer with absorption summary
- [ ] MemPalace diary entry

### Phase 7: Verification
- [ ] `uv run ruff check .` — clean
- [ ] `uv run --package contextunity-router pytest` — all pass
- [ ] `uv run --package contextunity-core pytest` — all pass (manifest changes)
- [ ] `mise run mutate` — 100% kill rate on changed code
- [ ] `grep -rn 'contextunity.zero' .` — zero references remaining (except done/ plans)
- [ ] CI pipeline — green

## 4. User Review — APPROVED

All decisions confirmed:
- ✅ Schema bump `v1alpha6` → `v1alpha7`
- ✅ Tool rename `zero_*` → `privacy_*` (no aliases)
- ✅ traverse/tagrai get explicit `privacy.pii: false`
- ✅ Default persona: "ContextUnity Harmless Agent"
- ✅ Persona hierarchy: node > global


# ==========================================================================
# FILE: docs/plans/router/high_zero_trust_egress_proxy.md
# ==========================================================================

# Zero-Trust Egress Proxy

**Initiative**: `services/router/` — `cortex/privacy/egress/`
**Priority**: High
**Status**: 📋 Planning
**Origin**: Migrated from `docs/plans/zero/high_zero_trust_egress_proxy.md` during zero → router absorption.

## 1. Context & Goal

Enterprise egress control for external API calls via Router privacy module + ContextShield.

**What**: Transform the Router privacy layer from PII-only masking into a universal zero-trust egress gateway. In Enterprise mode, all outbound HTTP calls to external APIs (Telegram, Slack, Twilio, etc.) flow through `cortex/privacy/egress/`, which:

1. Optionally anonymizes PII in the request payload.
2. Fetches a short-lived API key from ContextShield's vault (permission-checked, audit-logged).
3. Executes the HTTP request to the external service.
4. Wipes the API key from RAM immediately after use.
5. Optionally deanonymizes the response before returning to the graph.

**No API keys ever enter the LLM execution path.** Router emits a tool-call shell with `anonymize_enabled` and `audit_enabled` metadata flags, then the privacy egress pipeline handles execution.

**Rationale**: After zero absorption, all privacy logic lives in-process within Router. The egress proxy extends this to cover outbound HTTP calls, ensuring API keys never persist in graph state and PII never leaves the tenant boundary.

### Architecture (post-absorption)

```
┌──────────────────────────────────────────────────────────────────────┐
│  ContextRouter                                                       │
│                                                                      │
│  Dispatcher Graph                                                    │
│  ┌──────────┐    ┌──────────────┐    ┌────────────────────────┐    │
│  │ LLM Node │ →  │ Tool Decision│ →  │ emit Tool Shell         │    │
│  │ (decides │    │ (select tool)│    │ {tool: "send_telegram", │    │
│  │  action) │    │              │    │  args: {chat_id, text}, │    │
│  └──────────┘    └──────────────┘    │  meta: {anonymize: true,│    │
│                                      │         audit: true}}   │    │
│                                      └───────────┬─────────────┘    │
│                                                   │                  │
│                                                   ▼                  │
│  cortex/privacy/egress/ (in-process)                                │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ anonymize_payload → fetch_secret → execute_http →            │   │
│  │ wipe_secret → deanonymize_response → audit                   │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                  │                                                    │
│                  │ gRPC: Shield.GetSecret (permission-checked)       │
│                  │ gRPC: Shield.RecordAudit (audit trail)            │
│                  ▼                                                    │
└──────────────────────────────────────────────────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────────────────────────────┐
│  ContextShield (Security Authority)                                  │
│  ┌───────────────┐  ┌──────────────┐  ┌────────────────────────┐   │
│  │ Permission     │  │ SecretsHandler│  │ AuditTrail             │   │
│  │ Interceptor    │  │ (GetSecret)  │  │ (RecordAudit)          │   │
│  └───────────────┘  └──────────────┘  └────────────────────────┘   │
│  Secret backends: EnvStore (dev) | VaultStore (prod) | KMSStore    │
└──────────────────────────────────────────────────────────────────────┘
```

### Key difference from original plan

The original plan had Router → gRPC → Zero (separate service) → gRPC → Shield. 
Now it's Router → in-process `cortex/privacy/egress/` → gRPC → Shield. One fewer network hop, no separate container.

## 2. Boundaries & Invariants

### Files to create
- `services/router/src/contextunity/router/cortex/privacy/egress/__init__.py`
- `services/router/src/contextunity/router/cortex/privacy/egress/pipeline.py` — egress node implementations
- `services/router/src/contextunity/router/cortex/privacy/egress/schemas.py` — EgressState, AuditEventType

### Files to modify
- `services/router/src/contextunity/router/cortex/compiler/platform_tools/privacy.py` — add egress tool type
- `packages/core/src/contextunity/core/manifest/router.py` — add egress tool manifest config
- Shield: existing `GetSecret` and `RecordAudit` RPCs suffice. No Shield changes needed.

### Invariants
- Router graph state MUST NOT contain API keys at any point
- API keys fetched from Shield MUST be wiped from RAM after HTTP call (`gc.collect()`)
- Existing privacy pipeline (PII masking) MUST remain unaffected
- ContextToken MUST include `shield:secrets:read` and `shield:audit:write` for egress

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Egress pipeline
- [ ] Create `cortex/privacy/egress/schemas.py` — EgressRequest, EgressResponse, EgressState
- [ ] Implement `fetch_secret_node` — gRPC to Shield `GetSecret`, stores encrypted in ephemeral session
- [ ] Implement `execute_http_node` — httpx async client, injects API key into Authorization header
- [ ] Implement `wipe_secret_node` — destroy session + `gc.collect()`
- [ ] Implement `audit_node` — log `egress.api_call` and `egress.secret_fetch` events to Shield

### Phase 2: Platform tool integration
- [ ] Add `egress` tool type to platform tool registry
- [ ] Register `privacy_egress` platform tool in `platform_tools/privacy.py`
- [ ] Add manifest config for egress tools (provider, url, method, anonymize_enabled, audit_enabled)

### Phase 3: Shield integration
- [ ] Add `AuditEventType.EGRESS_*` event types to Shield
- [ ] Verify ContextToken scope requirements (`shield:secrets:read`, `shield:audit:write`)
- [ ] Verify tenant isolation in secret path resolution (`{tenant}/api_keys/{provider}`)

### Phase 4: Project manifest support
- [ ] Add egress tool type to manifest schema
- [ ] Example manifest config for Telegram/Slack egress tools
- [ ] Documentation

### Phase 5: Testing
- [ ] Unit tests: secret wipe verification, tenant isolation, permission checks
- [ ] Integration test: Router → privacy/egress → Shield (mocked httpx)
- [ ] End-to-end test: send prompt with PII → verify external API receives only anonymized tokens

### Phase 6: Dependencies
- [ ] Add `httpx>=0.27.0` to Router optional dependencies (egress extra)

## 4. User Review Required

> [!IMPORTANT]
> This plan depends on the zero absorption (`high_zero_absorption_into_router.md`) being completed first.
> The `cortex/privacy/` package must exist before egress can extend it.
>
> **Open question**: Should egress be gated behind an Enterprise feature flag, or available in all deployments?


# ==========================================================================
# FILE: docs/plans/router/mid_parallel_node_and_qa_graph.md
# ==========================================================================

# Parallel Node + QA Graph — Design Sketch v2

## Розділення

| # | Що | Рівень | Відповідальність |
|---|-----|--------|-----------------|
| 1 | `type: parallel` | Node executor (примітив) | Fan-out N×M LLM-викликів, зібрати результати в артефакт |
| 2 | QA test graph | Graph template + `router_assert` platform tool | Перевірка результатів, scoring, reporting |

---

## 1. Parallel Node — Generic Primitive

### Що робить

Бере матрицю `inputs × models`, виконує паралельно, збирає **один структурований артефакт** на вихід. Результат потрапляє в `dynamic` і йде далі по графу як будь-який інший node output.

### Маніфест

```yaml
nodes:
  batch_enrichment:
    type: parallel
    concurrency: 10
    model:
      - gpt-4o
      - claude-sonnet-4-20250514

    # Inputs — звідки брати список
    # Варіант A: inline
    inputs:
      - "Опишіть характеристики трекінгових палиць Leki Makalu"
      - "Опишіть характеристики намету MSR Hubba Hubba"
      - "Опишіть характеристики рюкзака Osprey Atmos 65"

    # Варіант B: з state (попередня нода згенерувала список)
    # input_key: "dynamic.product_descriptions"

    # Prompt template (опціонально — якщо inputs це дані, а не промпти)
    prompt_template: "Enrich the following product: {input}"

    # Що потрапить на вихід
    state_output_key: "dynamic.batch_results"

    config:
      system_prompt: "You are a product expert."
      temperature: 0.3
      max_tokens: 500
```

### Output format

```python
# dynamic.batch_results після виконання:
{
    "matrix": [
        {
            "input": "Опишіть характеристики...",
            "model": "gpt-4o",
            "output": "Трекінгові палиці Leki Makalu...",
            "latency_ms": 320,
            "tokens_used": 145,
            "error": None,
        },
        {
            "input": "Опишіть характеристики...",
            "model": "claude-sonnet-4-20250514",
            "output": "Leki Makalu — це...",
            "latency_ms": 280,
            "tokens_used": 132,
            "error": None,
        },
        # ... N × M результатів
    ],
    "summary": {
        "total": 6,
        "succeeded": 6,
        "failed": 0,
        "avg_latency_ms": 245,
    }
}
```

### Що НЕ робить parallel node

- Не перевіряє assertions — це задача downstream ноди
- Не знає про PII quality — PII masking це інфраструктура (secure_node)
- Не рендерить CLI output — це задача CLI runner

---

## 2. QA Test Graph — Template

### Концепція

QA тестування — це **звичайний граф**, який використовує `parallel` ноду + `router_assert` platform tool.

```
parallel → assert → [optional: evaluator LLM]
```

### Маніфест

```yaml
# manifests/tests/pii_quality.yml
name: pii-masking-qa
version: "1.0"

nodes:
  run_prompts:
    type: parallel
    concurrency: 5
    pii_masking: true
    model:
      - gpt-4o
      - claude-sonnet-4-20250514
      - gemini-2.5-flash
    inputs:
      - text: "Зателефонуйте john@example.com для консультації"
        pii_values: ["john@example.com"]
      - text: "Номер пацієнта: +380991234567"
        pii_values: ["+380991234567"]
      - text: "Доктор Іваненко призначив лікування"
        pii_values: ["Іваненко"]
    state_output_key: "dynamic.test_results"

  check_results:
    type: platform
    tool_binding: "platform:router_assert"
    config:
      state_input_key: "dynamic.test_results"
      rules:
        - type: no_pii_leak       # pii_values не з'являються в output
        - type: roundtrip         # deanonymize(anonymize(x)) == x
        - type: max_latency_ms
          value: 5000
      state_output_key: "dynamic.assertion_report"

  # Опціонально: LLM-based evaluation
  evaluate:
    type: llm
    model: gpt-4o
    config:
      system_prompt: |
        You are a QA evaluator. Analyze the test results and assertion report.
        Provide a summary with recommendations.
      state_input_key: "dynamic.assertion_report"
      state_output_key: "final_output"

edges:
  - from: START
    to: run_prompts
  - from: run_prompts
    to: check_results
  - from: check_results
    to: evaluate
  - from: evaluate
    to: END
```

### router_assert — Platform Tool

```python
# platform_tools/assert.py
# Реєструється як "router_assert"
# Приймає: batch_results + rules
# Повертає: assertion_report

{
    "passed": 11,
    "failed": 1,
    "total": 12,
    "failures": [
        {
            "input": "Доктор Іваненко...",
            "model": "gpt-4o",
            "rule": "no_pii_leak",
            "detail": "'Іваненко' found in anonymized output",
        }
    ],
    "exit_code": 1,  # 0 = all pass, 1 = has failures
}
```

---

## Production Use Case (не QA)

Parallel node — generic. Батч-збагачення продуктів:

```yaml
nodes:
  generate_descriptions:
    type: parallel
    concurrency: 10
    model:
      - gpt-4o
    input_key: "dynamic.products"          # список з попередньої ноди
    prompt_template: |
      Generate a product description for: {input.name}
      Category: {input.category}
    state_output_key: "dynamic.descriptions"

  pick_best:
    type: llm
    model: claude-sonnet-4-20250514
    config:
      system_prompt: "Compare these descriptions and pick the best one per product."
      state_input_key: "dynamic.descriptions"
      state_output_key: "final_output"

edges:
  - from: START
    to: generate_descriptions
  - from: generate_descriptions
    to: pick_best
  - from: pick_best
    to: END
```

---

## CLI

```bash
# QA-режим (test graph, exit code matters)
cu router test manifests/tests/pii_quality.yml --verbose

# Production batch (звичайний запуск графа)
cu router run manifests/batch/enrich_products.yml --input products.json
```

`cu router test` — wrapper навколо `cu router run` який:
- Перевіряє `exit_code` з assertion report
- Рендерить pass/fail таблицю
- Повертає exit code для CI

---

## Архітектура

```
                    ┌─────────────────────────┐
                    │     Graph Compiler       │
                    │  (reads manifest)        │
                    └──────────┬──────────────┘
                               │
              ┌────────────────┼─────────────────┐
              │                │                  │
              ▼                ▼                  ▼
     ┌─────────────┐  ┌──────────────┐  ┌──────────────┐
     │ parallel     │  │ platform     │  │ llm          │
     │ node executor│  │ node executor│  │ node executor│
     │              │  │              │  │              │
     │ asyncio.gather  │ router_assert│  │ evaluator    │
     │ N×M calls   │  │ (platform    │  │ (optional)   │
     │              │  │  tool)       │  │              │
     └──────┬──────┘  └──────┬───────┘  └──────┬───────┘
            │                │                  │
            │   ┌──── secure_node ────┐         │
            │   │ PiiSession (AES)    │         │
            │   │ hide → LLM → reveal │         │
            │   └─────────────────────┘         │
            │                │                  │
            ▼                ▼                  ▼
     ┌───────────────────────────────────────────────┐
     │                  GraphState                    │
     │  dynamic.test_results → dynamic.assertion_report → final_output
     └───────────────────────────────────────────────┘
```

## Що реалізувати

| # | Компонент | Scope |
|---|-----------|-------|
| 1 | `ParallelNodeExecutor` | `cortex/compiler/node_executors/parallel.py` — generic fan-out |
| 2 | `router_assert` platform tool | `cortex/compiler/platform_tools/assert.py` — rule checker |
| 3 | Manifest schema: `type: parallel` | `matrix`, `inputs`, `input_key`, `prompt_template`, `concurrency` |
| 4 | CLI: `cu router test` | Thin wrapper + rich output + exit code |


# ==========================================================================
# FILE: docs/plans/shield/high_rust_pyo3_performance_core.md
# ==========================================================================

# Rust/PyO3 Performance Core for ContextShield

> Created: 2026-02-13
> Priority: HIGH
> Status: PLANNED

## Goal

> [!WARNING]
> **ContextShield IS NOT YET in Rust.** Currently, the entire project and all services (including Shield) operate exclusively in Python.
> This plan describes a future theoretical migration (performance core), which has not started and is NOT utilized in production.

Rewrite performance-critical Shield components in Rust with PyO3 bindings.
Python remains the orchestration layer; Rust handles hot-path operations.

## What Moves to Rust

| Component | Current (Python) | Why Rust | Expected Speedup |
|-----------|-----------------|----------|-------------------|
| **Firewall validators** | `validators.py` — regex patterns | Regex is 10-50x faster in Rust (`regex` crate). On high-throughput APIs, <0.01ms per check | 10-50x |
| **PII pattern scanner** | `pii.py` — regex matching | Same regex benefit. Health/finance data scanning is latency-sensitive | 10-50x |
| **RAG poisoning scanner** | `rag.py` — pattern + unicode checks | Unicode analysis + multi-pattern scanning in one pass (Aho-Corasick) | 5-20x |
| **Token signature verification** | `ed25519.py` — via `cryptography` lib | Ed25519 verify is already fast in C, but Rust allows zero-copy + batch verify | 2-5x |
| **Audit event serialization** | `audit.py` — JSON serialization | High-throughput event formatting (serde_json vs json.dumps) | 5-10x |

## What Stays in Python

| Component | Reason |
|-----------|--------|
| `Shield` orchestrator | Orchestration logic, not a hot path |
| `ShieldMiddleware` | Async glue code, not CPU-bound |
| `PolicyEngine` | Rule evaluation is already <0.1ms |
| `DelegationChain` | Signing happens once per request |
| `ComplianceChecker` | Runs on-demand, not per-request |
| `RevocationStore` | Redis I/O bound, not CPU bound |
| `TLSConfig` | Configuration, not runtime |
| `contextctl CLI` | CLI tool, latency irrelevant |
| `KmsBackend` | Network-bound (KMS API calls) |

## Architecture

```
Python (orchestration)              Rust (hot path via PyO3)
─────────────────────               ────────────────────────
Shield.check()                      → _shield_rs.check_injection(text)
  ├── InjectionValidator            → _shield_rs.check_jailbreak(text)
  ├── JailbreakValidator            → _shield_rs.scan_pii(text, patterns)
  ├── PIIValidator                  → _shield_rs.scan_rag_context(text)
  └── RAGContextValidator           → _shield_rs.verify_ed25519(sig, pub)
                                    → _shield_rs.serialize_audit_event(...)
```

### Crate Structure

```
contextshield-rs/
├── Cargo.toml
├── src/
│   ├── lib.rs              # PyO3 module registration
│   ├── validators/
│   │   ├── mod.rs
│   │   ├── injection.rs    # Compiled regex patterns (Aho-Corasick)
│   │   ├── jailbreak.rs    # Jailbreak heuristics
│   │   └── pii.rs          # PII pattern matching
│   ├── rag/
│   │   ├── mod.rs
│   │   └── scanner.rs      # RAG poisoning detection
│   ├── crypto/
│   │   ├── mod.rs
│   │   └── ed25519.rs      # Ed25519 verify (ring/ed25519-dalek)
│   └── audit/
│       ├── mod.rs
│       └── serializer.rs   # Fast JSON event serialization
└── tests/
    └── ...
```

### Build Integration

```toml
# cu/shield/pyproject.toml addition
[build-system]
requires = ["maturin>=1.0,<2.0"]
build-backend = "maturin"

[tool.maturin]
module-name = "contextshield._shield_rs"
```

## Python Fallback Pattern

Every Rust-accelerated function has a Python fallback for environments
where the native extension can't be built:

```python
# cu/shield/firewall/validators.py
try:
    from contextunity.shield._shield_rs import check_injection as _check_injection_rs
    _USE_RUST = True
except ImportError:
    _USE_RUST = False

class InjectionValidator:
    def check(self, text: str) -> ValidatorResult:
        if _USE_RUST:
            # Rust hot path — returns (passed, severity, reason, pattern)
            passed, sev, reason, pattern = _check_injection_rs(text)
            return ValidatorResult(
                validator=self.name, passed=passed,
                severity=Severity(sev), reason=reason,
                matched_pattern=pattern,
            )
        # Python fallback (current implementation)
        return self._check_python(text)
```

## Implementation Steps

### Phase 1 — Scaffold and Firewall (Week 1)

1. Create `contextshield-rs/` crate with Cargo.toml + PyO3 setup
2. Port injection patterns to Rust (Aho-Corasick for multi-pattern)
3. Port jailbreak patterns
4. Add Python bindings + fallback
5. Benchmark: Python vs Rust validators

### Phase 2 — PII + RAG Scanners (Week 2)

1. Port PII patterns to Rust
2. Port RAG poisoning scanner
3. Single-pass multi-pattern scanning (all validators in one Rust call)
4. Benchmark

### Phase 3 — Crypto + Audit (Week 3)

1. Ed25519 batch verification via `ring` or `ed25519-dalek`
2. Audit event serialization via `serde_json`
3. Benchmark

### Phase 4 — Build + Distribution (Week 4)

1. Maturin build integration
2. Pre-built wheels for Linux x86_64 + aarch64
3. CI pipeline (GitHub Actions with Rust + Python matrix)
4. Documentation

## Dependencies (Rust)

| Crate | Purpose |
|-------|---------|
| `pyo3` | Python bindings |
| `regex` | Fast regex engine |
| `aho-corasick` | Multi-pattern matching in one pass |
| `ring` or `ed25519-dalek` | Ed25519 operations |
| `serde` + `serde_json` | Fast JSON serialization |
| `unicode-normalization` | Unicode control char detection |

## Success Criteria

- [ ] Rust validators pass the same test suite as Python versions
- [ ] Benchmark shows ≥10x improvement for pattern matching
- [ ] Python fallback works transparently when Rust extension unavailable
- [ ] Pre-built wheels available for major platforms
- [ ] No new runtime dependencies for Python-only users

## Risks

| Risk | Mitigation |
|------|------------|
| Build complexity for users | Pre-built wheels + Python fallback |
| Maintenance burden (two implementations) | Rust is canonical; Python is minimal fallback |
| PyO3 version compatibility | Pin PyO3 version, test on Python 3.11-3.13 |
| Cross-platform builds | GitHub Actions + maturin-action for CI |

## Related Plans

- `core_shield_split.md` (DONE) — current Python implementation
- `high_rag_security_hardening.md` (DONE) — RAG scanner to port


# ==========================================================================
# FILE: docs/plans/shield/high_secrets_vault_and_encryption.md
# ==========================================================================

# Secrets Vault & Encryption Engine for ContextShield

> Created: 2026-02-15
> Priority: HIGH
> Status: PENDING

## Goal

Add a **unified Secrets Management + Encryption** subsystem to ContextShield that:
1. Stores, retrieves, rotates, and audits **encrypted secrets** (API keys, DB creds, signing keys)
2. Provides **gRPC API** via the existing `ShieldService` (ContextUnit envelope)
3. Offers a **pluggable backend architecture** (Postgres → Vault → Cloud Secret Manager)
4. Unifies the existing `EncryptionBackend` Protocol (currently in ContextZero) into a single coherent engine

Supersedes / implements:
- `done/high_secrets_encryption_posture.md` (posture plan — was design only)
- `done/high_enterprise_security_controls.md` § "Secret Manager Integration"


## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                         ContextShield                                 │
│                                                                       │
│  secrets/                          ← NEW subsystem                    │
│  ├── backend.py                    ← SecretBackend Protocol           │
│  ├── pg_store.py                   ← PostgreSQL + EncryptionBackend   │
│  ├── vault_store.py                ← HashiCorp Vault backend (opt)    │
│  ├── env_store.py                  ← EnvVar fallback (dev mode)       │
│  ├── factory.py                    ← create_secret_backend()          │
│  ├── models.py                     ← SecretValue, SecretMeta, etc.    │
│  └── acl.py                        ← Per-service secret ACL           │
│                                                                       │
│  encryption/                       ← PROMOTED from ContextZero        │
│  ├── backend.py                    ← EncryptionBackend Protocol (✓)   │
│  ├── aes256.py                     ← EphemeralAES256Backend (✓)       │
│  ├── fernet.py                     ← FernetBackend (✓)               │
│  ├── age.py                        ← AgeBackend (NEW)                │
│  ├── kms_transit.py                ← KMS Transit encrypt/decrypt (NEW)│
│  └── factory.py                    ← create_encryption_backend()      │
│                                                                       │
│  shield.proto (4 new RPCs):                                           │
│    GetSecret / PutSecret / ListSecrets / RotateSecret                 │
│    Encrypt / Decrypt  (general-purpose envelope encryption)           │
└──────────────────────────────────────────────────────────────────────┘
         │                              │
         ▼ (Phase 1)                    ▼ (Phase 3 — optional)
┌─────────────────────┐        ┌─────────────────────┐
│   PostgreSQL         │        │   HashiCorp Vault    │
│   shield_secrets     │        │   KV v2 engine       │
│   (encrypted values) │        │                     │
└─────────────────────┘        └─────────────────────┘
```

### Data Flow

```
Service (e.g. Router)                        ContextShield
─────────────────────                        ──────────────
1. GetSecret("production/openai/api_key")
   ContextUnit { token, payload }  ───gRPC──►  │
                                               ├─ Verify ContextToken
                                               │  (needs "secrets:read")
                                               ├─ Check ACL (service → path)
                                               ├─ Read from SecretBackend
                                               │  (PgStore: SELECT + decrypt)
                                               ├─ Audit log (secret.read)
                                               └─ Return ContextUnit { value }
                                    ◄──────────
```

## Secret Naming Convention

```
<environment>/<system>/<component>/<name>

Examples:
  production/openai/api_key
  production/tenant_a/db/password
  production/ContextBrain/postgres/connection_string
  staging/pink-pony/telegram/bot_token
  production/ContextShield/signing/ed25519_private_key
  production/contextmed/helsi/api_token
```

**Rules:**
- Only lowercase, `/` as separator, no trailing slash
- Max depth: 4 levels
- `<environment>` is enforced by tenant isolation (cannot cross-read)
- `<system>` maps to a ContextUnity service or project name

## Secret Metadata

```python
@dataclass
class SecretMeta:
    """Metadata about a stored secret (no value)."""
    path: str                          # e.g. "production/openai/api_key"
    version: int                       # monotonic version counter
    created_at: datetime               # when this version was created
    updated_at: datetime               # last update timestamp
    expires_at: datetime | None        # optional TTL-based expiration
    created_by: str                    # service/user identity who wrote it
    tenant_id: str                     # tenant isolation
    tags: dict[str, str]               # arbitrary metadata (rotation_policy, etc.)
    encryption_backend: str            # which backend encrypted it (fernet/aes256/age/kms)

@dataclass
class SecretValue(SecretMeta):
    """Full secret including decrypted value."""
    value: str                         # decrypted plaintext (NEVER logged)
```

## Phase 1 — Secret Backend Protocol + Postgres Store (~3 days)

### 1.1 SecretBackend Protocol

```python
# ContextShield/secrets/backend.py
from typing import Protocol

class SecretBackend(Protocol):
    """Pluggable secret storage backend."""

    async def get(self, path: str, *, version: int = 0, tenant_id: str = "") -> SecretValue | None:
        """Get a secret. version=0 means latest."""
        ...

    async def put(
        self,
        path: str,
        value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        tags: dict[str, str] | None = None,
        ttl_seconds: int = 0,
    ) -> SecretMeta:
        """Store or update a secret. Returns metadata with new version."""
        ...

    async def list(self, prefix: str = "", *, tenant_id: str = "") -> list[SecretMeta]:
        """List secrets (metadata only, no values)."""
        ...

    async def rotate(
        self,
        path: str,
        new_value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        invalidate_previous: bool = False,
    ) -> tuple[int, int]:
        """Rotate a secret. Returns (old_version, new_version)."""
        ...

    async def delete(self, path: str, *, version: int = 0, tenant_id: str = "") -> bool:
        """Soft-delete a secret (or specific version). Returns success."""
        ...

    async def history(self, path: str, *, tenant_id: str = "", limit: int = 10) -> list[SecretMeta]:
        """Get version history for a secret."""
        ...
```

### 1.2 PostgreSQL Schema

```sql
-- In ContextShield's database (or shared Brain postgres with schema isolation)
CREATE SCHEMA IF NOT EXISTS shield;

CREATE TABLE shield.secrets (
    id              BIGSERIAL PRIMARY KEY,
    path            TEXT NOT NULL,              -- "production/openai/api_key"
    version         INTEGER NOT NULL DEFAULT 1,
    value_encrypted BYTEA NOT NULL,             -- encrypted by EncryptionBackend
    encryption_kid  TEXT NOT NULL,              -- which key ID was used
    encryption_algo TEXT NOT NULL DEFAULT 'fernet', -- fernet/aes256/age/kms_transit
    tenant_id       TEXT NOT NULL DEFAULT 'default',
    created_by      TEXT NOT NULL DEFAULT '',
    tags            JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ,               -- NULL = no expiry
    deleted_at      TIMESTAMPTZ,               -- soft delete
    UNIQUE (path, version, tenant_id)
);

CREATE INDEX idx_secrets_path_tenant ON shield.secrets(path, tenant_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_secrets_expires ON shield.secrets(expires_at) WHERE expires_at IS NOT NULL AND deleted_at IS NULL;
```

### 1.3 PgSecretStore Implementation

```python
# ContextShield/secrets/pg_store.py
class PgSecretStore:
    """PostgreSQL-backed secret store with app-level encryption."""

    def __init__(
        self,
        dsn: str,
        encryption: EncryptionBackend,
        encryption_kid: str = "default",
    ) -> None: ...
```

**Key design:**
- Encrypts values **before** INSERT (app-level encryption)
- Postgres has transparent encryption at rest (provider-managed), this is defense-in-depth
- `encryption_kid` tracks which key encrypted the value (supports rotation)
- Soft-delete only — hard-delete requires explicit admin action
- Version counter is per (path, tenant_id) — auto-incremented on put/rotate

### 1.4 EnvSecretStore (Dev Fallback)

```python
# ContextShield/secrets/env_store.py
class EnvSecretStore:
    """Environment variable fallback for development.

    Reads secrets from env vars using the path convention:
    "production/openai/api_key" → PRODUCTION_OPENAI_API_KEY
    """
```

### 1.5 Factory

```python
# ContextShield/secrets/factory.py
def create_secret_backend(config: SecretStoreConfig) -> SecretBackend:
    match config.backend_type:
        case "postgres":
            return PgSecretStore(dsn=config.dsn, encryption=create_encryption_backend(config.encryption))
        case "vault":
            return VaultSecretStore(url=config.vault_url, token=config.vault_token)
        case "env":
            return EnvSecretStore()
        case _:
            raise ValueError(f"Unknown secret backend: {config.backend_type}")
```

### 1.6 Files to Create

| File | LOC | Description |
|------|-----|-------------|
| `secrets/__init__.py` | ~20 | Exports |
| `secrets/backend.py` | ~60 | SecretBackend Protocol |
| `secrets/models.py` | ~60 | SecretValue, SecretMeta, SecretStoreConfig |
| `secrets/pg_store.py` | ~200 | PostgreSQL implementation |
| `secrets/env_store.py` | ~60 | Env var fallback |
| `secrets/factory.py` | ~40 | Factory function |
| `secrets/acl.py` | ~80 | Per-service access control rules |
| `tests/test_secrets_pg.py` | ~200 | PgSecretStore tests |
| `tests/test_secrets_env.py` | ~60 | EnvSecretStore tests |
| **Total Phase 1** | **~780** | |

---

## Phase 2 — Encryption Engine Promotion (~2 days)

### Problem

`EncryptionBackend` Protocol + backends (AES-256, Fernet, Plaintext) live in `ContextZero.masking.encryption`.
That's fine for PII masking, but the **Secrets Vault** needs the same backends for encrypting stored values.
We need a way for both subsystems to share the same encryption primitives.

### Solution: Shared Protocol, Two Consumers

The `EncryptionBackend` Protocol stays in ContextZero (it's the canonical owner), but Shield
imports and extends it. No code duplication:

```
ContextZero.masking.encryption    →  EncryptionBackend Protocol (canonical)
                                      EphemeralAES256Backend
                                      FernetBackend
                                      PlaintextBackend

ContextShield.encryption          →  NEW: AgeBackend
                                      NEW: KmsTransitBackend
                                      NEW: create_encryption_backend() factory
                                      Re-exports all backends from ContextZero
```

### 2.1 AgeBackend (NEW)

The [age](https://age-encryption.org/) encryption tool — modern replacement for GPG:

```python
# ContextShield/encryption/age.py
class AgeBackend:
    """age (Actually Good Encryption) backend.

    Uses age X25519 key pairs for encrypting secrets at rest.
    Simpler than GPG, no key server, no web-of-trust.

    Key features:
    - X25519 key pairs (modern, audited by Filippo Valsorda)
    - Optional passphrase-based keys (scrypt)
    - Composable: encrypt to multiple recipients
    - Small, audited codebase (pyrage Python binding)

    Usage:
        from pyrage import x25519
        identity = x25519.Identity.generate()
        backend = AgeBackend(identity=identity)
    """

    def __init__(self, *, identity_path: str | None = None, recipients: list[str] | None = None) -> None:
        ...

    def encrypt(self, plaintext: str) -> bytes: ...
    def decrypt(self, ciphertext: bytes) -> str: ...
```

**Why age over GPG:**
- ✅ Zero config — no GPG keyring, no agent
- ✅ Modern crypto (X25519 + ChaCha20-Poly1305)
- ✅ Audited, single-purpose tool
- ✅ Python bindings via `pyrage`
- ✅ Composable recipients (team key rotation)

### 2.2 KmsTransitBackend (NEW)

```python
# ContextShield/encryption/kms_transit.py
class KmsTransitBackend:
    """Google Cloud KMS Transit encryption for secrets at rest.

    Does NOT store keys locally — KMS handles key material.
    Envelope encryption pattern:
    1. Generate local DEK (Data Encryption Key)
    2. Encrypt plaintext with DEK (AES-256-GCM)
    3. Encrypt DEK with KMS (wrapped DEK)
    4. Store: wrapped_DEK + ciphertext

    Decryption:
    1. Unwrap DEK via KMS API
    2. Decrypt ciphertext with DEK
    """
```

### 2.3 Encryption Factory

```python
# ContextShield/encryption/factory.py
def create_encryption_backend(config: EncryptionConfig) -> EncryptionBackend:
    match config.backend:
        case "aes256":
            return EphemeralAES256Backend(key_ttl_seconds=config.key_ttl_seconds)
        case "fernet":
            return FernetBackend(key=config.encryption_key)
        case "age":
            return AgeBackend(identity_path=config.age_identity_path)
        case "kms_transit":
            return KmsTransitBackend(key_resource=config.kms_key_resource)
        case "plaintext":
            return PlaintextBackend()
        case _:
            raise ValueError(f"Unknown encryption backend: {config.backend}")
```

### 2.4 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `encryption/__init__.py` | ~30 | Exports (re-export Zero + new backends) |
| `encryption/age.py` | ~100 | AgeBackend |
| `encryption/kms_transit.py` | ~120 | KMS Transit (envelope encryption) |
| `encryption/factory.py` | ~40 | Factory function |
| `encryption/config.py` | ~40 | EncryptionConfig (Pydantic) |
| `tests/test_encryption_age.py` | ~80 | AgeBackend tests |
| `tests/test_encryption_kms.py` | ~80 | KmsTransitBackend tests (mock) |
| **Total Phase 2** | **~490** | |

---

## Phase 3 — gRPC API (4 new RPCs) (~2 days)

### 3.1 Proto Additions to `shield.proto`

```protobuf
// =====================================================
// Secret Management RPCs
// =====================================================
// All operations require ContextToken with appropriate
// "secrets:read" or "secrets:write" permission.
// Secret values are NEVER logged or traced.
// =====================================================

// GetSecret — Read a secret value by path
// Request payload:
//   { path: string, version?: int, tenant_id?: string }
// Response payload:
//   { path, value, version, created_at, expires_at, tags, encryption_backend }
// Errors: NOT_FOUND, PERMISSION_DENIED, EXPIRED
rpc GetSecret(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// PutSecret — Store or update a secret
// Request payload:
//   { path: string, value: string, tags?: {}, ttl_seconds?: int, tenant_id?: string }
// Response payload:
//   { path, version, created_at, expires_at }
// Errors: PERMISSION_DENIED, VALIDATION_ERROR
rpc PutSecret(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// ListSecrets — List secret paths and metadata (NO values)
// Request payload:
//   { prefix?: string, tenant_id?: string }
// Response payload:
//   { secrets: [{ path, version, created_at, expires_at, tags }] }
rpc ListSecrets(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// RotateSecret — Create new version, optionally invalidate old
// Request payload:
//   { path: string, new_value: string, invalidate_previous?: bool, tenant_id?: string }
// Response payload:
//   { path, old_version, new_version, created_at }
rpc RotateSecret(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// =====================================================
// General-Purpose Encryption RPCs
// =====================================================
// Allows any service to encrypt/decrypt arbitrary data
// using Shield's encryption backends WITHOUT accessing
// secret store.
// =====================================================

// Encrypt — Encrypt arbitrary data
// Request payload:
//   { plaintext: string, backend?: "fernet"|"aes256"|"age"|"kms_transit" }
// Response payload:
//   { ciphertext_b64: string, encryption_kid: string, algorithm: string }
rpc Encrypt(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// Decrypt — Decrypt data encrypted by Shield
// Request payload:
//   { ciphertext_b64: string }
// Response payload:
//   { plaintext: string }
rpc Decrypt(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);
```

### 3.2 gRPC Handler

```python
# ContextShield/service/handlers/secrets.py
class SecretsHandler:
    """gRPC handler for secret management RPCs."""

    def __init__(self, secret_backend: SecretBackend, audit: AuditTrail) -> None: ...

    async def handle_get_secret(self, unit: ContextUnit) -> ContextUnit: ...
    async def handle_put_secret(self, unit: ContextUnit) -> ContextUnit: ...
    async def handle_list_secrets(self, unit: ContextUnit) -> ContextUnit: ...
    async def handle_rotate_secret(self, unit: ContextUnit) -> ContextUnit: ...
```

### 3.3 Audit Events (New Types)

```python
class AuditEventType(str, Enum):
    # ... existing events ...

    # NEW — Secret operations
    SECRET_READ = "secret.read"
    SECRET_WRITE = "secret.write"
    SECRET_ROTATE = "secret.rotate"
    SECRET_DELETE = "secret.delete"
    SECRET_LIST = "secret.list"
    SECRET_EXPIRED = "secret.expired"
    SECRET_ACCESS_DENIED = "secret.access_denied"

    # NEW — Encryption operations
    ENCRYPT = "encrypt"
    DECRYPT = "decrypt"
```

### 3.4 ContextCore SDK Extension

```python
# ContextCore/sdk.py — new client method
class ShieldClient:
    """ContextShield gRPC client."""

    async def get_secret(self, path: str, *, version: int = 0) -> SecretValue | None: ...
    async def put_secret(self, path: str, value: str, **kwargs) -> SecretMeta: ...
    async def list_secrets(self, prefix: str = "") -> list[SecretMeta]: ...
    async def rotate_secret(self, path: str, new_value: str) -> tuple[int, int]: ...
    async def encrypt(self, plaintext: str, backend: str = "fernet") -> str: ...
    async def decrypt(self, ciphertext_b64: str) -> str: ...
```

### 3.5 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `service/handlers/secrets.py` | ~200 | gRPC handlers for 6 new RPCs |
| `service/server.py` (modify) | ~30 | Register new handlers |
| Update `shield.proto` | ~50 | 6 new RPC definitions + comments |
| `ContextCore/sdk.py` (modify) | ~60 | ShieldClient new methods |
| `tests/test_grpc_secrets.py` | ~150 | gRPC integration tests |
| **Total Phase 3** | **~490** | |

---

## Phase 4 — ACL & Tenant Isolation (~1 day)

### 4.1 Per-Service Secret ACL

```python
# ContextShield/secrets/acl.py
class SecretACL:
    """Access control for secrets based on ContextToken.

    Rules:
    1. Token MUST have "secrets:read" or "secrets:write" permission
    2. Token's allowed_tenants MUST include the secret's tenant_id
    3. Service identity (agent_id) MUST be in the allowlist for the path prefix

    Example ACL config:
        acl:
          - prefix: "production/openai/"
            allowed_services: ["ContextRouter", "dispatcher-agent"]
          - prefix: "production/tenant_a/db/"
            allowed_services: ["ContextCommerce", "ContextBrain"]
          - prefix: "production/*/telegram/"
            allowed_services: ["pink-pony-bot"]
    """

    def check(self, token: ContextToken, path: str) -> bool: ...
```

### 4.2 Secret Rotation Policy

```python
# ContextShield/secrets/rotation.py
@dataclass
class RotationPolicy:
    """Automatic rotation rules per secret path pattern."""
    path_pattern: str           # glob: "production/*/db/*"
    max_age_days: int           # rotate if older than N days
    notification_days: int      # warn N days before max_age
    auto_rotate: bool           # if True, call rotation handler automatically
```

---

## Phase 5 — HashiCorp Vault Backend (Optional, ~2 days)

```python
# ContextShield/secrets/vault_store.py
class VaultSecretStore:
    """HashiCorp Vault KV v2 backend.

    Uses hvac (Python Vault SDK) for:
    - KV Secrets Engine v2 (versioned secrets)
    - AppRole auth (service-to-service)
    - Transit engine (envelope encryption)

    Only imported when hvac is installed.
    """

    def __init__(self, url: str, *, token: str = "", role_id: str = "", secret_id: str = "") -> None:
        import hvac
        self._client = hvac.Client(url=url, token=token)
        ...
```

Vault backend is **optional** — the factory selects it only when
`SECRET_STORE_BACKEND=vault` and `hvac` is installed.

---

## Configuration

### New Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_SECRET_BACKEND` | `env` | Backend: `env`, `postgres`, `vault` |
| `SHIELD_SECRET_DSN` | — | PostgreSQL DSN for PgSecretStore |
| `SHIELD_ENCRYPTION_BACKEND` | `fernet` | Encryption: `fernet`, `aes256`, `age`, `kms_transit`, `plaintext` |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key (base64) |
| `SHIELD_AGE_IDENTITY_PATH` | — | Path to age identity file |
| `SHIELD_KMS_TRANSIT_KEY` | — | KMS Transit key resource |
| `SHIELD_VAULT_URL` | — | Vault server URL |
| `SHIELD_VAULT_TOKEN` | — | Vault token (dev only) |
| `SHIELD_VAULT_ROLE_ID` | — | Vault AppRole role_id |
| `SHIELD_VAULT_SECRET_ID` | — | Vault AppRole secret_id |
| `SHIELD_SECRET_ACL_PATH` | — | Path to ACL config YAML |

### Config Model

```python
# ContextShield/secrets/models.py
class SecretStoreConfig(BaseModel):
    """Configuration for the Secret Store subsystem."""

    backend_type: str = Field(default="env", description="Secret backend: env, postgres, vault")
    dsn: str = Field(default="", description="PostgreSQL DSN for postgres backend")

    # Encryption for at-rest values
    encryption: EncryptionConfig = Field(default_factory=EncryptionConfig)

    # Vault (optional)
    vault_url: str = Field(default="", description="Vault server URL")
    vault_token: str = Field(default="", description="Vault token (dev only)")
    vault_role_id: str = Field(default="", description="Vault AppRole role_id")
    vault_secret_id: str = Field(default="", description="Vault AppRole secret_id")

    # ACL
    acl_path: str = Field(default="", description="Path to ACL config YAML")

class EncryptionConfig(BaseModel):
    backend: str = Field(default="fernet", description="fernet | aes256 | age | kms_transit | plaintext")
    encryption_key: str = Field(default="", description="Fernet key")
    key_ttl_seconds: int = Field(default=3600, description="Key rotation TTL for AES256")
    age_identity_path: str = Field(default="", description="Path to age identity file")
    kms_key_resource: str = Field(default="", description="KMS Transit key resource")
```

---

## Master Key Trust Chain

All secrets in Shield are encrypted before being stored in PostgreSQL.
The encryption key itself — the **Master Key** — is the ONE secret that
cannot live inside Shield. It must come from outside the system.

```
SHIELD_ENCRYPTION_KEY  (env var / KMS / Kubernetes Secret)
       │
       ▼  "Root of Trust" — the only secret outside Shield
┌─────────────────────────────────────────────────────┐
│  EncryptionBackend (Fernet / AES-256 / age)         │
│  Uses Master Key to encrypt/decrypt all values      │
└────────────────┬────────────────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────────────────┐
│  PgSecretStore (PostgreSQL — shield.secrets table)  │
│                                                     │
│  tenants/contextmed/signing_key      → 0x8A3F... (bytea) │
│  tenants/tenant_a/signing_key  → 0xC1D2... (bytea) │
│  production/openai/api_key     → 0x7B9E... (bytea) │
│                                                     │
│  All values encrypted at app level before INSERT    │
└─────────────────────────────────────────────────────┘
```

### Master Key Format

The Master Key is **NOT an arbitrary password**. It must be a cryptographically
generated key in a format specific to the chosen encryption backend:

| Backend | Format | Generation |
|---|---|---|
| **Fernet** (default) | URL-safe base64, exactly 32 bytes (44 chars) | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| **age** | X25519 identity string (`AGE-SECRET-KEY-1...`) | `age-keygen` or `python -m ContextShield master-keygen --backend age` |
| **KMS Transit** | KMS key resource name (not a raw key) | Created in Cloud Console / Terraform |

```bash
# Generate Master Key via contextctl (recommended):
python -m ContextShield master-keygen
# → SHIELD_ENCRYPTION_KEY=ZTN0cklzMzJieXRlc0tleUZvckZlcm5ldA==

# Or directly via Python:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

> ⚠️ **`SHIELD_ENCRYPTION_KEY=my-password-123` will FAIL.**
> Fernet requires exactly 32 url-safe base64-encoded bytes — not a human-readable password.

### Where the Master Key comes from

| Environment | Source |
|---|---|
| **Dev** | `SHIELD_ENCRYPTION_KEY=...` in `.env` file (generated once via `master-keygen`) |
| **Staging** | Kubernetes Secret → mounted as env var |
| **Production** | Google Cloud KMS / AWS KMS — Shield calls KMS at startup to unwrap |

> **If the Master Key is lost, all encrypted secrets in PostgreSQL become unrecoverable.**
> Backup the Master Key separately from the database.

---

## Key Distribution: Redis Pub/Sub

Brain, Worker, and Commerce need **public keys** to verify tokens.
These are distributed via Redis — no restarts needed for rotation.

```
Shield (key owner)                     Redis                          Brain/Worker
──────────────────                     ─────                          ───────────
1. Generate/store keypair
   in PgSecretStore
2. Publish public key  ───────►  contextunity:keys:<tenant>:pub
                                 contextunity:keys:_index  ───────►  3. Subscribe / poll
                                                                     4. Update in-memory
                                                                        key cache
                                                                     5. Verify tokens
                                                                        using cached key
```

### Redis key schema

```
contextunity:keys:contextmed:pub       → PEM-encoded public key
contextunity:keys:tenant_a:pub   → PEM-encoded public key
contextunity:keys:_index         → JSON set of all tenant IDs with keys
contextunity:keys:_version       → monotonic counter (incremented on any change)
```

Services poll `_version` periodically (e.g. every 30s). If it changed,
they reload the keys they need. Public keys are NOT secret — no encryption needed in Redis.

---

## Restart Matrix: What Happens When Keys Change

### Master Key Rotation (SHIELD_ENCRYPTION_KEY changed)

| Service | Restart? | Why |
|---------|----------|-----|
| **Shield** | ✅ YES + migration | Must re-encrypt all values in Postgres: old key → new key |
| Router | ❌ NO | Doesn't know about master key. Gets signing keys from Shield via gRPC |
| Brain | ❌ NO | Holds public keys from Redis. Master key is irrelevant |
| Worker | ❌ NO | Same as Brain |

### Signing Key Rotation (per-tenant key rotated)

| Service | Restart? | Why |
|---------|----------|-----|
| Shield | ❌ NO | Writes new keypair to Postgres, publishes new pub key to Redis |
| Router | ❌ NO | Gets new signing key from Shield on next request (or cache TTL) |
| Brain | ❌ NO | Picks up new public key from Redis automatically |
| Worker | ❌ NO | Same as Brain |

**Zero-downtime rotation** — no service restarts in either scenario (except Shield itself for master key migration).

---

## contextctl CLI Extensions

```bash
# Secret management via CLI
python -m ContextShield secret get production/openai/api_key
python -m ContextShield secret put production/openai/api_key --value "sk-..."
python -m ContextShield secret list --prefix production/
python -m ContextShield secret rotate production/openai/api_key --new-value "sk-new..."
python -m ContextShield secret history production/openai/api_key

# Encryption utilities
python -m ContextShield encrypt --input "sensitive data" --backend fernet
python -m ContextShield decrypt --input "gAAAAA..."

# Age key management
python -m ContextShield age keygen --out keys/shield.age
python -m ContextShield age recipients --identity keys/shield.age
```

---

## Dependency Policy

| Package | Phase | Required | Notes |
|---------|-------|----------|-------|
| `asyncpg` | 1 | Yes (postgres backend) | Already used by Brain |
| `cryptography` | 1 | Yes | Already a Shield dep |
| `pyrage` | 2 | Optional | age encryption, ~200KB |
| `google-cloud-kms` | 2 | Optional | KMS Transit, enterprise only |
| `hvac` | 5 | Optional | Vault SDK, enterprise only |
| `pyyaml` | 4 | Optional | ACL config parsing |

---

## Phase 6 — Per-Tenant Trace Encryption + Key Rotation Lifecycle (~4 days)

### Problem

Currently `agent_traces.tool_calls` is stored as **plaintext JSONB** in Brain's PostgreSQL.
Anyone with database access or ContextView access can read full tool arguments, results,
and potentially PII / API keys from any tenant.

### 6.1 Schema Migration: Encrypted Trace Fields

```sql
-- Add encrypted column, keep summary for ContextView
ALTER TABLE agent_traces
    ADD COLUMN tool_calls_encrypted BYTEA,
    ADD COLUMN tool_calls_summary   JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN encryption_kid       TEXT;

-- tool_calls_summary example (safe for ContextView):
-- [{"name": "search", "status": "ok", "timing_ms": 230}]
-- tool_calls_encrypted: full JSON encrypted with tenant's key
```

### 6.2 Encryption Flow (Write Path)

```
Router executes graph for tenant "contextmed"
  ↓
  tool_calls = [{"name": "search", "args": {"query": "patient..."}, "result": "..."}]
  ↓
  tool_calls_summary = [{"name": "search", "status": "ok", "timing_ms": 230}]
  ↓
  Shield.Encrypt(json.dumps(tool_calls), tenant_id="contextmed")
  ↓  Shield uses contextmed's per-tenant encryption key
  tool_calls_encrypted = 0xA3B7C1...
  ↓
  Brain.LogTrace(tool_calls_summary=..., tool_calls_encrypted=..., encryption_kid="contextmed-v2")
```

### 6.3 Decryption Flow (Read Path — ContextView)

```
ContextView                          Shield
───────────                          ──────
1. User logs in as contextmed admin
2. GET /traces/?tenant_id=contextmed
3. SELECT tool_calls_encrypted,
          tool_calls_summary,
          encryption_kid
   FROM agent_traces
   WHERE tenant_id = 'contextmed'

For each trace:
4. Show tool_calls_summary immediately  ← no decryption needed, fast
5. User clicks "Show Details" on a trace
6. Decrypt(blob, kid)  ────────────────►  7. Verify token (tenant=contextmed) ✅
                                          8. Lookup key by kid
                                          9. Decrypt
10. Show full tool_calls  ◄──────────────  ← plaintext

Platform Admin (not contextmed tenant):
5. Clicks "Show Details"  → "🔒 Encrypted — only tenant admin can view"
```

### 6.4 ContextView Authentication

```python
# ContextView/auth/models.py
class ViewUser:
    """ContextView dashboard user."""
    email: str
    tenant_ids: list[str]    # tenants this user can access
    role: Literal["tenant_admin", "platform_admin"]

# ContextView/auth/middleware.py
class TenantAuthMiddleware:
    """Restrict trace detail access to authorized tenants."""
    def check_access(self, user: ViewUser, tenant_id: str, action: str) -> bool:
        if user.role == "platform_admin":
            return action == "view_summary"  # can't decrypt
        return tenant_id in user.tenant_ids
```

### 6.5 BYOK (Bring Your Own Key)

Tenant admin can upload their own signing/encryption key:

```bash
# Via CLI:
python -m ContextShield tenant upload-key contextmed --private-key my-key.pem

# Via ContextView UI:
#   Settings → Security → Upload Private Key (PEM)
#   Shield stores it encrypted in PgSecretStore
```

After upload:
- Shield stores the key as `tenants/contextmed/signing_key_v{N}` (encrypted with Master Key)
- Old key (if exists) transitions to `decrypt-only` status
- Public key is published to Redis
- New traces are encrypted with the new key

### 6.6 Full Key Rotation Lifecycle (Temporal Workflow)

```python
# ContextWorker/workflows/key_rotation.py
class RotateTenantKeyWorkflow:
    """Full key rotation with background re-encryption.

    Steps:
    1. Shield: generate new key_v2, mark v1 as decrypt-only
    2. Shield: publish new public key to Redis
    3. Worker: re-encrypt all old traces from v1 → v2
    4. Shield: destroy v1 after all data migrated
    """
```

```
Timeline:
─────────────────────────────────────────────────────────────────
t=0   key_v1 = active

t=1   Admin triggers rotation
      key_v1 = decrypt-only,  key_v2 = active
      New traces → encrypted with v2
      Old traces → still readable via v1

t=2   Temporal workflow starts: ReEncryptTracesActivity
      For each trace WHERE encryption_kid = 'contextmed-v1':
        Shield.Decrypt(blob, kid='contextmed-v1')
        Shield.Encrypt(plaintext, kid='contextmed-v2')
        UPDATE agent_traces SET ... encryption_kid = 'contextmed-v2'
      Progress: 0% → 25% → 50% → 75% → 100%

t=3   All traces re-encrypted
      Shield: DESTROY key_v1 (wiped from PgSecretStore)
      Audit log: "Key contextmed-v1 destroyed after full re-encryption"

      System now has ONLY key_v2
      Rotation complete ✅
─────────────────────────────────────────────────────────────────
```

### 6.7 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `ContextBrain/migrations/0009_encrypted_traces.py` | ~30 | Schema migration |
| `ContextBrain/storage/postgres/store/traces.py` (modify) | ~40 | Write encrypted fields |
| `ContextShield/secrets/rotation.py` | ~80 | Key lifecycle management |
| `ContextWorker/workflows/key_rotation.py` | ~120 | Temporal re-encryption workflow |
| `ContextView/auth/models.py` | ~40 | ViewUser, tenant bindings |
| `ContextView/auth/middleware.py` | ~60 | Tenant access checks |
| `ContextView/views/traces.py` (modify) | ~50 | Decrypt-on-demand for details |
| `tests/test_trace_encryption.py` | ~100 | Round-trip + rotation tests |
| `tests/test_view_auth.py` | ~80 | Tenant isolation tests for View |
| **Total Phase 6** | **~600** | |

> **Cross-reference**: [Flat Memory Phase H](../brain/high_flat_memory_architecture.md) extends the same per-tenant encryption pattern to `agent_experiences.action_data`, `blackboard_records.content`, and `user_facts.fact_value`. The `RotateTenantKeyWorkflow` must re-encrypt these tables alongside `agent_traces`. See Flat Memory §6.2 for schema changes and §6.4 for key lifecycle integration.

---

## Phase 7 — Service Identity & Threat Mitigation (~2 days)

### Problem: "Who Guards the Guards?"

Even with per-tenant encryption, a malicious actor who controls a service's
process can potentially bypass security. Phase 7 addresses the attack surface
by adding **service identity verification**, **permission scoping**, and
**tamper-visible audit alerting**.

### 7.1 Threat Model

| # | Attacker | Access | Can Do | Mitigation | Residual Risk |
|---|---|---|---|---|---|
| T1 | External hacker | Network only | Nothing without valid token | gRPC TLS, ContextToken | Low |
| T2 | Graph developer (tenant code) | Own graph code, no infra | Call tools within their graph | ACL: tenant-scoped token, no direct DB | Low |
| T3 | DBA (database admin) | Full SELECT on Postgres | Read encrypted blobs (cannot decrypt) | App-level encryption | Low — no Master Key |
| T4 | Rogue ContextView code | View process + env vars | Call Shield gRPC | mTLS: View cert ≠ Router cert, scoped perms | Medium |
| T5 | DevOps with server access | env vars + filesystem | Read `SHIELD_ENCRYPTION_KEY` | Cloud KMS (key never in RAM) | Low with KMS |
| T6 | Platform Admin (full control) | Everything: code, infra, env | Everything | Audit trail + organizational controls | **Accepted** — cannot prevent, only detect |

> **T6 is unsolvable in software.** If one person controls all infrastructure,
> no software can prevent access. The only defenses are: audit trails (detection),
> Cloud KMS (key never on your server), and organizational separation of duties.

### 7.2 mTLS Service Identity

Each service gets its own TLS client certificate. Shield verifies **both**
the ContextToken AND the calling service's certificate identity.

```
Service certificates:
  ContextRouter.pem   → identity: "ContextRouter"
  ContextBrain.pem    → identity: "ContextBrain"
  ContextWorker.pem   → identity: "ContextWorker"
  ContextView.pem     → identity: "ContextView"

Shield gRPC interceptor:
  1. Extract client cert CN from TLS handshake
  2. Map CN to service identity
  3. Check: does this service have permission for this RPC?
```

```python
# ContextShield/service/interceptors/identity.py
class ServiceIdentityInterceptor:
    """gRPC interceptor that verifies calling service identity via mTLS.

    Rejects requests where the client certificate identity
    does not match the expected service for the requested operation.
    """

    # Service → allowed operations
    SERVICE_PERMISSIONS = {
        "ContextRouter": {
            "GetSecret",      # read signing keys for token minting
            "Encrypt",        # encrypt tool_calls before Brain write
            "Sign",           # sign tokens
        },
        "ContextView": {
            "Decrypt",        # decrypt traces for authorized tenant admin ONLY
            # NO GetSecret, NO PutSecret, NO Sign
        },
        "ContextWorker": {
            "Decrypt",        # re-encryption workflow
            "Encrypt",        # re-encryption workflow
        },
        "ContextBrain": set(),  # Brain never calls Shield
    }

    def check(self, service_identity: str, rpc_method: str) -> bool:
        allowed = self.SERVICE_PERMISSIONS.get(service_identity, set())
        return rpc_method in allowed
```

### 7.3 Environment Isolation

`SHIELD_ENCRYPTION_KEY` must be available **only to Shield's process**:

```yaml
# docker-compose.yml / Kubernetes manifests
services:
  shield:
    env:
      SHIELD_ENCRYPTION_KEY: "${SHIELD_ENCRYPTION_KEY}"   # ✅ has it

  router:
    env:
      # NO SHIELD_ENCRYPTION_KEY                          # ✅ doesn't have it
      CU_SHIELD_GRPC_URL: "shield:50055"                  # talks via gRPC

  brain:
    env:
      # NO SHIELD_ENCRYPTION_KEY                          # ✅ doesn't have it

  view:
    env:
      # NO SHIELD_ENCRYPTION_KEY                          # ✅ doesn't have it
      CU_SHIELD_GRPC_URL: "shield:50055"                  # talks via gRPC
```

Even if someone adds `import os; os.environ["SHIELD_ENCRYPTION_KEY"]` in View's code,
it returns `None` — the variable doesn't exist in View's process.

### 7.4 Decrypt Request Scoping

Shield's Decrypt RPC accepts an additional `service_context` that limits what
the caller can do:

```python
# Shield Decrypt handler
async def handle_decrypt(self, unit: ContextUnit, service_identity: str) -> ContextUnit:
    tenant_id = unit.payload["tenant_id"]
    # 1. Service identity check
    if service_identity == "ContextView":
        # View can ONLY decrypt traces for a tenant whose admin is logged in
        # Requires a valid ViewUser session token in the request
        view_session = validate_view_session(unit.payload["view_session_token"])
        if tenant_id not in view_session.tenant_ids:
            audit.record(AuditEvent(
                event_type=AuditEventType.SECRET_ACCESS_DENIED,
                details={"reason": "view_user not authorized for tenant", "tenant": tenant_id},
            ))
            raise PermissionDeniedError("Not authorized for this tenant")

    # 2. Decrypt
    ...
```

### 7.5 Anomaly Detection & Alerting

```python
# ContextShield/audit/alerting.py
class AuditAlerter:
    """Monitor audit stream for suspicious patterns."""

    RULES = [
        # Unusual volume: >100 decrypt calls in 5 minutes from one service
        AnomalyRule(
            name="high_decrypt_volume",
            condition="count(event_type='decrypt') > 100 per 5 min per service",
            severity="high",
        ),
        # Service calling RPCs it shouldn't
        AnomalyRule(
            name="unauthorized_rpc_attempt",
            condition="event_type='secret.access_denied'",
            severity="critical",
            action="alert_immediately",
        ),
        # Cross-tenant probe: same service requesting data for many different tenants
        AnomalyRule(
            name="tenant_scanning",
            condition="distinct(tenant_id) > 10 per 10 min per service",
            severity="critical",
        ),
        # Decrypt without prior read (someone crafting requests)
        AnomalyRule(
            name="orphan_decrypt",
            condition="decrypt without matching trace_read in last 60s",
            severity="medium",
        ),
    ]
```

### 7.6 Defense-in-Depth Summary

```
Layer 1: Network          ── gRPC TLS (encrypted in transit)
Layer 2: Identity         ── mTLS client certs (service identity)
Layer 3: Authorization    ── ContextToken + per-service permission map
Layer 4: Tenant Isolation ── ACL checks (service X → tenant Y → path Z)
Layer 5: Encryption       ── Per-tenant keys (app-level encryption at rest)
Layer 6: Key Protection   ── Master Key in env (self-hosted) or KMS (cloud)
Layer 7: Visibility       ── Audit trail + anomaly alerting (detection)
```

Each layer independently reduces risk. Compromising one layer does NOT
give access — the attacker must breach ALL layers simultaneously.

### 7.7 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `ContextShield/service/interceptors/identity.py` | ~80 | mTLS service identity verification |
| `ContextShield/service/interceptors/__init__.py` | ~10 | Exports |
| `ContextShield/audit/alerting.py` | ~100 | Anomaly detection rules |
| `ContextShield/service/server.py` (modify) | ~20 | Register identity interceptor |
| `infrastructure/certs/generate_service_certs.sh` | ~40 | Script to generate mTLS certs |
| `tests/test_service_identity.py` | ~80 | Permission matrix tests |
| `tests/test_anomaly_alerting.py` | ~60 | Alerting rule tests |
| **Total Phase 7** | **~390** | |

---

## Summary Table

| Phase | Scope | Effort | Files | LOC |
|-------|-------|--------|-------|-----|
| **1** | SecretBackend Protocol + PgStore + EnvStore | 3 days | 9 | ~780 |
| **2** | Encryption engine (age + KMS Transit) | 2 days | 7 | ~490 |
| **3** | gRPC API (6 RPCs) + SDK client | 2 days | 5 | ~490 |
| **4** | ACL + tenant isolation + rotation policy | 1 day | 3 | ~200 |
| **5** | Vault backend (optional) | 2 days | 2 | ~250 |
| **6** | Per-tenant trace encryption + BYOK + rotation lifecycle | 4 days | 10 | ~600 |
| **7** | Service identity (mTLS) + threat mitigation + audit alerting | 2 days | 7 | ~390 |
| | **TOTAL** | **~16 days** | **43** | **~3200** |

---

## Testing Strategy

### Unit Tests
- SecretBackend Protocol compliance (all backends)
- Encryption round-trip (encrypt → decrypt = original)
- ACL enforcement (allow/deny by service identity and path)
- Version management (put → put → get latest → get v1)
- TTL expiration (expired secrets → NOT_FOUND)
- Soft-delete (delete → list doesn't show → undelete)

### Integration Tests
- gRPC round-trip (PutSecret → GetSecret via protobuf)
- Cross-tenant isolation (tenant A cannot read tenant B secrets)
- Audit trail completeness (every operation produces audit event)
- Key rotation (encrypted with old key → still decryptable)

### Security Tests
- Secret values never appear in logs (structured log interceptor test)
- Secret values never appear in traces (OpenTelemetry span test)
- Deleted secrets are not recoverable via API
- Expired secrets are rejected at gRPC layer

---

## Success Criteria

- [ ] All production secrets stored encrypted in PgSecretStore (not in env vars)
- [ ] gRPC API allows any service to read/write secrets with token-based auth
- [ ] Every secret access is audited (AuditTrail + structured logs)
- [ ] ACL prevents cross-service secret access
- [ ] Secret values NEVER appear in logs, traces, or error messages
- [ ] Rotation creates new version; old version remains readable until TTL/invalidation
- [ ] `contextctl` CLI provides full secret management capability
- [ ] age encryption available as alternative to Fernet/AES-256

## Risks

| Risk | Mitigation |
|------|------------|
| **🟡 EnvSecretStore loses secrets on Shield restart** — Originally CONTEXTMED stored `DATABASE_URL` via `PutSecret` at startup; Router read via `GetSecret` for SQL queries. If Shield restarted, DSN was lost. **Resolved by BiDi Binding (Phase 1 done)**: CONTEXTMED's DSN now stays in CONTEXTMED's process; Router executes SQL via `ToolExecutorStream` bidi callback. Shield's new role: store **platform infrastructure secrets** (OpenAI keys, Redis passwords), NOT client business secrets. See [`unity/high_federated_tool_execution.md`](../unity/high_federated_tool_execution.md). | **Short term**: PgSecretStore (Phase 1) for platform secrets. **Long term**: ✅ BiDi Binding implemented — client DSNs never touch Shield. |
| PostgreSQL as secret store isn't "enterprise enough" | Phase 5 adds Vault backend. PgStore is defense-in-depth (app-level encryption + DB encryption at rest) |
| age library (`pyrage`) stability | Optional dependency, Fernet is the default |
| Complexity creep | Protocol-based design: start with EnvStore (dev), graduate to PgStore (staging), then Vault (prod) |
| Key management for encryption keys | Encryption keys themselves come from env vars (bootstrap), or KMS in enterprise |

## Related Plans

- `done/high_secrets_encryption_posture.md` — predecessed by this plan
- `done/high_enterprise_security_controls.md` — § B. Secret Manager
- `done/core_shield_split.md` — signing backend architecture (pattern reuse)
- `high_rust_pyo3_performance_core.md` — Rust-accelerated crypto (future)


# ==========================================================================
# FILE: docs/plans/shield/high_security_mitigation.md
# ==========================================================================

# ContextShield Security Mitigation Strategy

> **Status**: IN PROGRESS
> **Updated**: 2026-04-17
> **Note**: **🚧 UNDER DEVELOPMENT 🚧** — contextunity.shield is currently under active development. The mitigation systems described here (dynamic threat response, firewall policies) are architectural blueprints and are **NOT YET** active in the production environment.
> 
> **Production Secret Deployment**: During production deployment, secrets (like `SHIELD_MASTER_KEY` or `CU_PROJECT_SECRET`) will NOT be stored in standard project `.env` files. Following Linux best practices, they will be stored in highly restricted `/etc/contextunity/services/` systemd environment files, readable **ONLY by the root user**. See `plans/infra/high_systemd_env_files.md`. Note that in isolated production environments with pure root access, internal TLS may be optionally omitted if physical network isolation is guaranteed.

**Related**: [Service Hardening Plan](./high_service_hardening.md) — tracks stub RPC implementation (`VerifyToken`, `EvaluatePolicy`, `CheckCompliance`, `MintToken`), input validation hardening, and fail-closed enterprise mode.

## Goal
Oversee foundational platform encryption and deployment cryptography.

## Open Mitigations

- [ ] **M1.1: Secrets Vaulting**: Integrate Ansible Vault for all `.env` / `secrets.yml` files across the infrastructure deployment playbooks. Plaintext secrets must not exist on disk.
- [ ] **M1.3: Advanced KMS Integration**: Implement `KmsTransitBackend` to wrap and unwrap the `SHIELD_MASTER_KEY` using GCP KMS or AWS KMS.
- [ ] **M1.5: Admin Anomaly Detection**: Develop an `AdminAnomalyDetector` within Shield to monitor and rate-limit contextunity.view `SuperAdmin` actions.
- [ ] **M1.6: Master Key Escrow**: Establish a secure protocol for offline backup of the `SHIELD_MASTER_KEY` (e.g. encrypted USB drive or KMS escrow) to prevent permanent loss.

*(Note: M1.2 PgSecretStore is covered under `plans/shield/high_secrets_vault_and_encryption.md`)*

## Federated Project Mitigations
- [ ] **M6.1: Least Privilege DSN**: Ensure projects using federated SQL execution (like CONTEXTMED) provision a strictly **Read-Only** database user for the `DATABASE_URL` stream connection.
- [ ] **M6.2: Transaction Fallback**: Add `SET default_transaction_read_only = TRUE` to the project-side SQL executor session parameters as a defense-in-depth fallback.


# ==========================================================================
# FILE: docs/plans/shield/high_service_hardening.md
# ==========================================================================

# ContextShield — Service Hardening

**Initiative**: `services/shield/`
**Priority**: High
**Status**: 📋 Planning
**Date**: 2026-04-17
**Source**: Security scan verification (2026-04-17)

## 1. Context & Goal

Resolve input validation gaps and configuration hardening issues discovered during security review. Stub RPCs have been removed (gRPC returns `UNIMPLEMENTED` automatically). Future Enterprise RPCs are tracked separately in [low_future_enterprise_rpcs.md](./low_future_enterprise_rpcs.md).

## 2. Boundaries & Invariants

- All changes in `services/shield/src/contextunity/shield/`
- Must not break existing production RPCs (`Scan`, `PutSecret`, `GetSecret`, etc.)
- Proto definitions are preserved (append-only stability rule)

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Input Validation Hardening

- [ ] **1.1** Add path validation to `GetSecret`: reject `..`, restrict chars to `[a-zA-Z0-9/_.-]`, enforce max depth 4
- [x] **1.2** `_validate_tenant_access` is now async + fail-closed: missing token → `UNAUTHENTICATED`, missing/mismatched `tenant_id` → `PERMISSION_DENIED`. No silent passthrough remains. *(2026-04-19, see `services/shield/src/contextunity/shield/service/shield_service.py`)*
- [x] **1.3** Tenant access tests cover `UNAUTHENTICATED` and mismatch paths (`services/shield/tests/test_tenant_access.py`). Path traversal tests still pending under **1.1**.

### Phase 2: Fail-Closed Enterprise Mode
*Cross-service: requires Router config change.*

- [ ] **2.1** Add `shield_check_mode` config option to Router: `fail_open` (default, open-source) vs `fail_closed` (enterprise)
- [ ] **2.2** When `fail_closed`: Shield RPC failure → block request with `503 Shield Unavailable`
- [ ] **2.3** Document in Router AGENTS.md and Shield AGENTS.md

## 4. Completed (2026-04-17)

- [x] **Removed 6 stub RPCs** from `shield_service.py` (`VerifyToken`, `MintToken`, `EvaluatePolicy`, `CheckCompliance`, `RecordAudit`, `RevokeToken`) — gRPC auto-returns `UNIMPLEMENTED`
- [x] **Removed dead entries** from `RPC_PERMISSION_MAP` in interceptors
- [x] **Updated AGENTS.md** — gRPC table shows only production RPCs, unimplemented RPCs documented with roadmap link
- [x] **Created roadmap** — `low_future_enterprise_rpcs.md` with proto definitions, intended use cases, and backing code for each future RPC


# ==========================================================================
# FILE: docs/plans/shield/low_future_enterprise_rpcs.md
# ==========================================================================

# Shield — Future Enterprise RPCs

**Initiative**: `services/shield/`
**Priority**: Low
**Status**: 📋 Roadmap
**Date**: 2026-04-17

## Context

Shield's `shield.proto` defines 6 RPCs that have no production implementation. They were added as proto stubs during initial service scaffolding. The proto definitions are **retained** (proto stability rule: append-only, never delete) but the Python stub implementations have been removed — gRPC auto-returns `UNIMPLEMENTED` for any caller.

This plan documents their intended future use cases.

## RPC Catalog

### EvaluatePolicy *(Planned — Platform Tool)*

**Proto definition** (shield.proto:21-24):
```protobuf
rpc EvaluatePolicy(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {token_id, permissions, tenant_id, operation, resource, context?: {...}}
// Response: {allowed, reason, matched_policy, evaluation_ms}
```

**Planned usage**: Router platform tool `shield_evaluate_policy` (documented in `plans/router/done/high_graph_compiler.md:155`). Would allow LangGraph agents to request authorization decisions from Shield's `PolicyEngine` during graph execution.

**Backing code**: `shield/policy.py` (PolicyEngine, BaseCondition), `shield/delegation.py` (DelegationChain).

### CheckCompliance *(Planned — Platform Tool)*

**Proto definition** (shield.proto:26-29):
```protobuf
rpc CheckCompliance(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {standards?: ["soc2","gdpr","hipaa","pci_dss"]}
// Response: {passed, score, findings: [...], summary}
```

**Planned usage**: Router platform tool `shield_check_compliance` (documented in `plans/router/done/high_graph_compiler.md:156`). Would run posture validation against compliance frameworks.

**Backing code**: `shield/compliance.py` (SOC2, GDPR, HIPAA, PCI DSS framework stubs).

### RecordAudit *(Future — Audit Trail)*

**Proto definition** (shield.proto:31-34):
```protobuf
rpc RecordAudit(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {event_type, description, actor?, tenant?, metadata?: {...}}
// Response: {recorded: true, event_id}
```

**Intended usage**: Centralized audit event recording from any service. Would write to `shield/audit.py` (AuditTrail, JSON-lines events).

**Backing code**: `shield/audit.py` exists but is not wired to the RPC.

### MintToken *(Future — Centralized Minting)*

**Proto definition** (shield.proto:36-39):
```protobuf
rpc MintToken(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {permissions: [...], tenant_ids?: [...], ttl_s, user_ctx?: {...}}
// Response: {token_id, permissions, allowed_tenants, exp_unix, revocation_id}
```

**Current reality**: Token minting is fully local via `contextunity.core.tokens.TokenBuilder.mint_root()`. No service calls Shield for minting.

**Future use case**: Enterprise centralized token authority — Shield as the single minting point with policy-based permission grants and audit logging. Would eliminate the need for per-service `CU_PROJECT_SECRET`.

### VerifyToken *(Superseded — Local Verification)*

**Proto definition** (shield.proto:41-44):
```protobuf
rpc VerifyToken(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {token_id, required_permission, tenant_id?}
// Response: {valid, reason?}
```

**Current reality**: Token verification is 100% local. Every service runs `verify_token_string()` from `contextunity.core.token_utils` using the signing backend. Public keys are distributed via Redis. **Zero callers** in the codebase use this RPC.

**Future use case**: Enterprise centralized validation with revocation list checking + real-time audit. Only needed if local verification proves insufficient (e.g., instant revocation propagation < Redis poll interval).

### RevokeToken *(Future — Centralized Revocation)*

**Proto definition** (shield.proto:46-49):
```protobuf
rpc RevokeToken(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {revocation_id}
// Response: {revoked: true}
```

**Backing code**: `shield/revocation.py` (RevocationStore with Redis O(1) lookup) exists but is not wired to the RPC.

**Future use case**: Remote revocation API — allow any authorized service to immediately revoke a token via gRPC instead of directly writing to Redis.

## Implementation Priority

When Enterprise features are needed:
1. `EvaluatePolicy` + `CheckCompliance` — highest priority (already planned as platform tools)
2. `RecordAudit` — moderate (audit trail infra exists)
3. `RevokeToken` — moderate (RevocationStore exists, just needs wiring)
4. `MintToken` — low (local minting works fine)
5. `VerifyToken` — lowest (local verification is architecturally superior for latency)


# ==========================================================================
# FILE: docs/plans/shield/low_on_premise_file_scanner.md
# ==========================================================================

# On-Premise File Scanner Integration (Magika)
**Initiative**: services/shield
**Priority**: Low
**Status**: 📋 Planning

## 1. Context & Goal
Integrate Google's Magika (an AI-powered file content type detection tool) into the `shield` service to act as an on-premise file scanner. The goal is to accurately identify file content types for any file crossing the ContextUnity ecosystem, enabling robust threat detection and threat level classification without relying solely on file extensions.
**Rationale & Impact (MANDATORY)**: Accurately determining file types using AI (Magika) prevents malicious files from masquerading as safe extensions (e.g., an executable disguised as a `.txt` or `.png`). By performing this at the `shield` level (Security: AI Firewall, compliance, policy engine), we can enforce policies, route files to specialized threat scanners based on actual content, and improve the ecosystem's overall security posture.

## 2. Boundaries & Invariants
- The implementation MUST reside within `services/shield` as it acts as the ecosystem's security layer.
- Must not block synchronous operations unnecessarily; integration should be fast (Magika is ~5ms) but consider asynchronous scanning for very large payloads or batch operations if needed.
- No third-party API dependencies (Magika models run locally).
- Must adhere to the `ContextUnit` protocol and `ContextToken` permissions for accessing files and reporting threat levels.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: Configure Environment & Dependency Integration**
  - Add `magika` to the `shield` service's dependencies (`pyproject.toml` or equivalent).
- [ ] **Phase 2: Core Scanner Implementation**
  - Implement a `MagikaFileScanner` inside `services/shield/src/contextunity/shield/scanners/` (or equivalent directory).
  - Define threat levels (e.g., Safe, Suspicious, Malicious) and map Magika's output (content types) against allowed/disallowed types per tenant policy.
- [ ] **Phase 3: Service Integration & Routing**
  - Hook the scanner into the file ingestion/upload pathway within the ContextUnity ecosystem, likely intercepted by `shield` via gRPC contracts.
  - Implement threat level tagging on scanned files.
- [ ] **Phase 4: Documentation (Documentation Standard)**
  - Update `services/shield/README.md` to mention the Magika-powered on-premise file scanning.
  - Update `services/shield/AGENTS.md` with rules for extending or modifying the scanner.
  - Document the feature in the Astro site (`docs/website/src/content/docs/shield/`).
  - Update roadmap in `docs/website/src/content/docs/core/roadmap.md`.

## 4. User Review Required
> [!IMPORTANT]
> This plan introduces a new dependency (`magika`) and intercepts file payloads crossing the system. Please confirm if the `shield` service should block immediately upon detection of a threat or tag the file for asynchronous review. Approve this plan to proceed with the implementation.


# ==========================================================================
# FILE: docs/plans/spatial/concept_geospatial_intelligence.md
# ==========================================================================

# ContextSpatial: Geospatial Intelligence Service

> **Status**: 📋 Planning (Conceptual)
> **Created**: 2026-02-18
> **Priority**: MEDIUM
> **Scope**: New service — ContextSpatial
> **Blast Radius**: Low (new service, no existing code changes)
> **Depends on**: `token-enforcement-plan.md`, Brain (storage), Worker (processing)

---

## 0. Executive Summary

ContextSpatial adds **geospatial intelligence** to the ContextUnity mesh — enabling agents
to reason about physical locations, routes, maps, facility data, and spatial relationships.

Use cases:
- **CONTEXTMED/Healthcare**: Hospital locations, catchment areas, regional coverage analysis
- **Commerce**: Store locators, delivery radius, warehouse optimization
- **News**: Geolocation of events, crisis mapping
- **Enterprise**: Fleet tracking, site management, location-based search

---

## 1. Architecture

```
ContextSpatial fits into the mesh as a specialized data service:

                    ContextRouter (Mind)
                         │
                    ┌────┼────┐
                    ▼    ▼    ▼
              Brain  Shield  Spatial ← NEW
              (RAG)  (Auth)  (Geo)
                         │
                    ContextWorker (Hands)
                    - Geocoding batch jobs
                    - Map tile generation
                    - Routing calculations
```

### Data Model

```python
# contextspatial/models.py
from pydantic import BaseModel, Field

class GeoPoint(BaseModel):
    """A geographic point."""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    altitude: float | None = None
    accuracy_meters: float | None = None

class GeoEntity(BaseModel):
    """A geolocated entity stored in Spatial."""
    entity_id: str
    tenant_id: str
    entity_type: str  # hospital, store, warehouse, event
    name: str
    location: GeoPoint
    address: str | None = None
    metadata: dict = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)

class GeoQuery(BaseModel):
    """A spatial query."""
    center: GeoPoint
    radius_km: float = 10.0
    entity_type: str | None = None
    tags: list[str] = Field(default_factory=list)
    limit: int = 50

class RouteQuery(BaseModel):
    """A routing query."""
    origin: GeoPoint
    destination: GeoPoint
    waypoints: list[GeoPoint] = Field(default_factory=list)
    mode: str = "driving"  # driving, walking, transit
```

### Storage: PostGIS

```sql
-- contextspatial/migrations/001_initial.sql
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE spatial.geo_entities (
    id              BIGSERIAL PRIMARY KEY,
    entity_id       TEXT NOT NULL,
    tenant_id       TEXT NOT NULL DEFAULT 'default',
    entity_type     TEXT NOT NULL,
    name            TEXT NOT NULL,
    location        GEOGRAPHY(Point, 4326) NOT NULL,
    address         TEXT,
    metadata        JSONB NOT NULL DEFAULT '{}',
    tags            TEXT[] NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (entity_id, tenant_id)
);

CREATE INDEX idx_geo_entities_location ON spatial.geo_entities USING GIST (location);
CREATE INDEX idx_geo_entities_type ON spatial.geo_entities (entity_type, tenant_id);
CREATE INDEX idx_geo_entities_tags ON spatial.geo_entities USING GIN (tags);
```

### gRPC Service

```protobuf
// protos/spatial.proto
service SpatialService {
    // Upsert a geo entity
    rpc UpsertEntity(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Find entities near a point
    rpc FindNearby(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Find entities within a polygon/bounding box
    rpc FindWithin(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Calculate distance between two points
    rpc CalculateDistance(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Calculate route (via external API)
    rpc CalculateRoute(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Geocode address → coordinates
    rpc Geocode(contextcore.ContextUnit) returns (contextcore.ContextUnit);

    // Reverse geocode coordinates → address
    rpc ReverseGeocode(contextcore.ContextUnit) returns (contextcore.ContextUnit);
}
```

---

## 2. Integration with Other Services

### Brain ↔ Spatial

Knowledge nodes in Brain can reference spatial entities:

```python
# When storing a knowledge node about a hospital
unit = ContextUnit(
    source="contextmed",
    data_type="facility",
    payload={
        "name": "Hospital No.1",
        "spatial_entity_id": "hospital-001",  # Reference to Spatial
    },
    metadata={
        "geo": {"lat": 50.4501, "lon": 30.5234},  # Embedded for quick access
    },
)
```

### Router Tools

```python
# cu/router/modules/tools/spatial_tools.py
@tool
async def find_nearby(
    latitude: float,
    longitude: float,
    radius_km: float = 10.0,
    entity_type: str | None = None,
) -> str:
    """Find geo entities near a location."""
    ...

@tool
async def geocode(address: str) -> str:
    """Convert address to coordinates."""
    ...

@tool
async def calculate_distance(
    from_lat: float, from_lon: float,
    to_lat: float, to_lon: float,
) -> str:
    """Calculate distance between two points."""
    ...
```

---

## 3. Implementation Roadmap

### Phase 1: Core Models + PostGIS (2 days)

- [ ] Define Pydantic models (GeoPoint, GeoEntity, GeoQuery)
- [ ] PostGIS schema migration
- [ ] Basic CRUD operations
- [ ] Tests

### Phase 2: gRPC Service (2 days)

- [ ] Define `spatial.proto`
- [ ] Implement `SpatialServicer`
- [ ] UpsertEntity, FindNearby, FindWithin
- [ ] Tests

### Phase 3: Geocoding Integration (1 day)

- [ ] Integrate geocoding provider (Nominatim/Google/Mapbox)
- [ ] Geocode and ReverseGeocode RPCs
- [ ] Batch geocoding via Worker

### Phase 4: Router Tools (1 day)

- [ ] Create `spatial_tools.py` in Router
- [ ] Register tools in discovery
- [ ] End-to-end test via Dispatcher

### Phase 5: CONTEXTMED Integration (2 days)

- [ ] Import hospital locations from CONTEXTMED data
- [ ] Catchment area analysis
- [ ] Coverage reports

---

## Not In Scope (v1)

- ❌ Map tile rendering (use Mapbox/Leaflet on frontend)
- ❌ Real-time tracking (GPS streams)
- ❌ Indoor positioning
- ❌ Complex polygon operations (leave for v2)


# ==========================================================================
# FILE: docs/plans/spatial/high_google_voice_personal_assistant.md
# ==========================================================================

# Google Voice Engine + Personal RAG Assistant (Postgres KG)

## Overview

Add **voice I/O** support (Google Speech-to-Text + Text-to-Speech) and a **personal assistant** mode built on:
- RAG retrieval
- knowledge graph facts
- Postgres-backed storage (docs + KG)

This plan is **ContextRouter core**: it defines **interfaces and orchestration**. Transport concerns (HTTP/WebSocket, microphone capture, UI) stay in host apps.

## Dependencies

- `../archive/high_postgres_pgvector_knowledge_store.md` (Postgres docs + KG as runtime source of truth)
- Optional (Pro): `./high_unified_memory_architecture.md` (if we want long-term personal memory)

## Goals

- **Voice input**: accept audio streams, transcribe to text (STT).
- **Voice output**: synthesize assistant replies to audio (TTS), with streaming chunks.
- **Personal assistant**:
  - consistent persona + preferences
  - per-user context isolation
  - KG-aware answers (facts retrieved from Postgres KG)
- **Platform agnostic**: the core brain consumes inputs and emits events; no direct HTTP/UI assumptions.

## Non‑Goals

- UI/microphone permissions and device handling (host responsibility).
- Storing raw audio long-term by default (unless explicitly enabled).
- Vendor lock-in: keep provider interface pluggable (Google is default provider).

## Security-by-Design Invariants (MANDATORY)

- **Per-user isolation**: transcripts, settings, and KG/memory access are always scoped by user/tenant context.
- **No raw secrets in config**: credentials are provided by the host via secure runtime configuration.
- **PII minimization**: avoid storing raw audio; store transcripts only if configured; redact where feasible.
- **Bounded resources**: cap audio duration, sample rate, chunk sizes, and STT/TTS concurrency.
- **No arbitrary code execution**: voice output is data-only (audio bytes), not executable payloads.

## Target Architecture

### High-level flow

1. **AudioInput** (stream) → STT → **TextMessage** (normalized)
2. **TextMessage** → RAG + KG retrieval (Postgres) → **AssistantText**
3. **AssistantText** → TTS (stream) → **AudioOutput** chunks

### Interfaces (core)

- `IVoiceSTT` — stream audio → stream transcript chunks
- `IVoiceTTS` — stream text → stream audio chunks
- `VoiceEnvelope` (Bisquit) — provenance + user context + constraints
- `VoiceModeOrchestrator` — handles STT/TTS and routes into the brain graph

### Providers

- Default provider: Google (STT + TTS)
- Pluggable providers via registry (future: Azure, ElevenLabs, local)

## Implementation Plan

### Phase 1 — Core Types + Contracts
- Add typed contracts in `contextrouter.core.types`:
  - `AudioFormat` (sample rate, encoding, channels)
  - `VoiceInputChunk`, `VoiceTranscriptChunk`, `VoiceAudioChunk`
  - `VoiceSettings` (language, voice, speakingRate, pitch, profanity filter, etc.)
- Add `IVoiceSTT` and `IVoiceTTS` interfaces in `contextrouter.core.interfaces`.

### Phase 2 — Google Voice Provider (Modules)
- Implement Google STT provider (streaming where supported).
- Implement Google TTS provider (streaming output where supported; otherwise chunked).
- Boundary normalization:
  - validate audio format
  - enforce duration/size caps
  - sanitize transcript output

### Phase 3 — Voice Orchestrator Integration
- Add a `VoiceModeOrchestrator` that:
  - accepts `VoiceEnvelope` + audio stream
  - emits transcript events
  - feeds text into the existing RAG graph runner
  - emits assistant text + audio events
- Ensure envelope tracing: `envelope.add_trace("voice_stt")`, `...("rag")`, `...("voice_tts")`

### Phase 4 — Personal Assistant Mode
- Add per-user **assistant profile** (persona + preferences + allowed capabilities).
- Integrate KG facts retrieval from Postgres KG tables (dependency on Postgres KG plan).
- Optional: integrate personal memory (if enabled via config).

### Phase 5 — Testing + Evals
- Unit tests:
  - audio format validation
  - chunking/limits
  - provider boundary normalization (mocked)
- Integration tests (host-level):
  - end-to-end voice → transcript → answer → audio
- Security tests:
  - oversized payload rejection
  - cross-user isolation checks

## Success Criteria

- Voice mode works end-to-end with streaming transcripts and streaming TTS output.
- Personal assistant answers are KG-aware and user-scoped.
- No cross-user data access; resource limits prevent abuse.
- Providers can be swapped via configuration/registry.


# ==========================================================================
# FILE: docs/plans/spatial/high_voice_ai_livekit_telephony.md
# ==========================================================================

# Voice-AI: LiveKit Telephony & Session Envelope

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: HIGH
> **Scope**: ContextSpatial (new voice subsystem), Router (gRPC bridge), Shield (session auth), Brain (memory flush)
> **Blast Radius**: Low (new adapter — does NOT modify existing Router/Brain/Shield code)
> **Depends on**: `token-enforcement-plan.md`, `router/cli_backends_integration.md`
> **Supersedes**: `spatial/high_google_voice_personal_assistant.md` (old Google STT/TTS approach)

---

## 0. Executive Summary

Add **real-time voice I/O** to ContextUnity using **LiveKit** (the industry standard
WebRTC infrastructure and official OpenAI Realtime API partner). The key insight:

> You do NOT rewrite ContextRouter. You add a **thin LiveKit Agent adapter** that
> sits outside the mesh, catches voice events, and bridges them into your existing
> gRPC infrastructure via ContextUnit.

**Result**: A working voice assistant demo **in one evening**, with full ecosystem
integration (RAG, memory, PII masking, audit trail).

---

## 1. Architecture: Where Voice Lives in the Mesh

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        ContextUnity Service Mesh                         │
│                                                                          │
│   Browser / Phone                                                        │
│        │  WebRTC (audio)                                                 │
│        ▼                                                                 │
│   ┌─────────────────────────────────────────────┐                       │
│   │            LiveKit Cloud                      │  ← Free tier         │
│   │            (WebRTC infrastructure)            │     LiveKit Cloud     │
│   │            - STUN/TURN                        │     No self-hosting   │
│   │            - SFU (audio routing)              │     No NAT fighting   │
│   │            - Room management                  │                       │
│   └──────────────────┬──────────────────────────┘                       │
│                      │ LiveKit Agent SDK                                  │
│                      ▼                                                   │
│   ┌───────────────────────────────────────────────────────────────┐     │
│   │              LiveKit Agent (Python microservice)               │     │
│   │              ~ 200 lines of code                               │     │
│   │                                                                │     │
│   │  1. Joins audio room ──────────────────────────────────┐      │     │
│   │  2. Routes audio ──► OpenAI Realtime API (or Gemini)   │      │     │
│   │  3. Receives LLM voice response ◄─────────────────────│      │     │
│   │  4. On Function Call from LLM:                         │      │     │
│   │     ├─ Forms ContextUnit + ContextToken                │      │     │
│   │     ├─ Calls contextrouter.net via gRPC ───────────────┤      │     │
│   │     ├─ Gets result from Router (RAG/Brain/etc.)        │      │     │
│   │     └─ Feeds result back to LLM voice session          │      │     │
│   │  5. LLM speaks answer via TTS ──► user's speakers      │      │     │
│   │                                                        │      │     │
│   │  On session close:                                     │      │     │
│   │     ├─ Pack transcript into ContextUnit                │      │     │
│   │     ├─ Flush to Brain (memory)                         │      │     │
│   │     └─ Flush to Shield (audit)                         │      │     │
│   └──────────────────┬─────────────────────────────────────┘     │
│                      │ gRPC (ContextUnit)                          │
│          ┌───────────┼────────────┐                                │
│          ▼           ▼            ▼                                │
│    ┌──────────┐ ┌──────────┐ ┌──────────┐                        │
│    │  Router  │ │  Brain   │ │  Shield  │                        │
│    │  (Mind)  │ │ (Memory) │ │ (Auth)   │                        │
│    │  RAG,    │ │ Store    │ │ Token    │                        │
│    │  Tools   │ │ Facts    │ │ Verify   │                        │
│    └──────────┘ └──────────┘ └──────────┘                        │
└─────────────────────────────────────────────────────────────────────────┘
```

**Key architectural decision**: The LiveKit Agent is a **thin adapter**, NOT a new
service in the mesh. It's comparable to the Telegram bot or a webhook handler — it
translates one I/O modality (voice) into ContextUnits that flow through the existing
infrastructure.

---

## 2. Why LiveKit (Not Raw WebRTC / WebSocket)

| Aspect | Raw WebSocket | LiveKit | Google ADK Bidi-streaming |
|--------|--------------|---------|---------------------------|
| **NAT/Firewall** | Must self-host TURN | LiveKit Cloud | Google Cloud |
| **Codecs** | Manual opus/pcm | Auto negotiation | Auto (Gemini Live API) |
| **LLM Integration** | Custom bridge | OpenAI Realtime (native) | **Gemini Live API (native)** |
| **Phone calls** | SIP gateway needed | Built-in SIP trunk | Browser/app only |
| **Latency** | ~200ms | sub-100ms SFU | sub-100ms (Gemini direct) |
| **Multimodal** | Audio only | Audio + video | **Audio + video + image** |
| **Tool calling** | Custom | LLM function tools | **Native ADK tools** |
| **Time to demo** | ~2 weeks | **~1 evening** | **~1 evening** |
| **Vendor lock** | None | LiveKit + OpenAI | Google Gemini |

### 2b. Google ADK Bidi-streaming — alternative backend

[Google ADK Bidi-streaming](https://google.github.io/adk-docs/streaming/) —
real-time voice/video via **Gemini Live API**. Without intermediaries — audio directly
to Gemini, native tool calling, multimodality (audio + video + image).

```
Browser (WebSocket, audio/video)
    │
    ▼
FastAPI server (ADK Runner)
    │  LiveRequestQueue → run_live()
    ▼
Gemini Live API (bidi-stream)
    │  Audio/text response + function calls
    ▼
ADK Agent (tool execution)
    │  gRPC → ContextUnity mesh
    ▼
Router / Brain / Shield
```

| Scenario | LiveKit | ADK Bidi-streaming |
|----------|---------|-------------------|
| Telephony (SIP) | ✅ | ❌ |
| OpenAI models | ✅ | ❌ |
| Gemini models | ⚠️ STT→LLM→TTS | ✅ Native |
| Video input | ⚠️ | ✅ Native |
| Multi-participant | ✅ | ❌ (1:1) |

**Strategy**: LiveKit — primary (Phases 1-5). ADK — alternative backend (Phase 6).

### Phase 6: Google ADK Bidi-streaming Backend (2 days)

- [ ] 6.1 `voice/adk_agent.py` — ADK agent with function tools → gRPC mesh
- [ ] 6.2 FastAPI WebSocket endpoint + `LiveRequestQueue`
- [ ] 6.3 `run_live()` integration with Gemini Live API
- [ ] 6.4 Config switch: `VOICE_BACKEND=livekit|adk`
- [ ] 6.5 Test: browser → WebSocket → Gemini Live → tool call → gRPC
- Docs: https://google.github.io/adk-docs/streaming/
- Demo: https://github.com/google/adk-samples/tree/main/python/agents/bidi-demo

---

## 3. Three-Phase Session Protocol

The voice session follows the same **Session Envelope** pattern as any ContextUnity
interaction — authenticate once, stream freely, audit on close:

```
Phase 1: HANDSHAKE          Phase 2: FAST PATH           Phase 3: FLUSH
(Room join + auth)          (Real-time voice stream)     (Async audit)

User opens browser           User speaks                  User hangs up
     │                           │                            │
     ├─ Connect to LiveKit       ├─ Audio → LiveKit SFU       ├─ Agent collects:
     │  room via WebRTC          │  → Agent → OpenAI          │  - Duration
     │                           │  Realtime API              │  - Token count
     ├─ Agent verifies           │                            │  - Full transcript
     │  ContextToken             ├─ LLM speaks back           │  - Function calls
     │  (one-time check          │  → Agent → LiveKit         │
     │   via Shield gRPC)        │  → Browser speakers        │  Pack into ONE
     │                           │                            │  ContextUnit
     ├─ Generate trace_id        ├─ LLM calls function:       │
     │  + session_id             │  "search_brain" →           │  Send to Brain
     │                           │  Agent → gRPC Router        │  Send to Audit
     │  ✅ Session live           │  → result back to LLM      │
     │                           │  → LLM speaks result        │
     │                           │                            │
     Result: room_id             Result: ~0ms platform       Result: full trace
                                 overhead                    in Brain
```

---

## 4. LiveKit Agent Implementation

### 4.1 The Agent (~200 LOC)

```python
# services/contextspatial/src/contextspatial/voice/agent.py
"""LiveKit Voice Agent — thin adapter bridging voice to ContextUnity.

This is NOT a ContextUnity service. It's an adapter that translates
voice I/O into ContextUnit flow through the existing gRPC mesh.

Dependencies:
    pip install livekit-agents livekit-plugins-openai
"""

import logging
from datetime import datetime

from livekit import agents, rtc
from livekit.agents import AgentSession, Agent, RoomInputOptions
from livekit.agents.llm import function_tool
from livekit.plugins import openai

from contextunity.core import ContextUnit, ContextToken
from contextunity.core.sdk import BrainClient, RouterClient, ShieldClient

logger = logging.getLogger(__name__)


class ContextUnityVoiceAgent(Agent):
    """Voice agent that bridges LiveKit audio to ContextUnity services.

    On voice input:
    1. Audio streams directly to OpenAI Realtime API (via LiveKit plugin)
    2. LLM generates voice responses (TTS built-in)
    3. When LLM needs data → function calls → gRPC to Router/Brain

    On session end:
    - Full transcript + metadata → ContextUnit → Brain
    """

    def __init__(self) -> None:
        super().__init__(
            instructions="""
            You are the ContextUnity voice assistant. Reply in English.
            If you need to find information — use search_knowledge.
            If you need to remember a fact — use remember_fact.
            Be concise — this is a voice mode, not an essay.
            """,
        )
        self._router = RouterClient()
        self._brain = BrainClient()
        self._shield = ShieldClient()
        self._session_start = datetime.utcnow()
        self._transcript: list[dict] = []

    @function_tool()
    async def search_knowledge(self, query: str) -> str:
        """Search the knowledge base via ContextBrain RAG.

        Use this when the user asks a question that requires looking up
        information from the knowledge base, documents, or previous conversations.
        """
        unit = ContextUnit(
            source="voice_agent",
            data_type="rag_query",
            payload={"query": query},
        )
        result = await self._brain.search(unit)
        return result.payload.get("answer", "No relevant information found.")

    @function_tool()
    async def remember_fact(self, fact: str, category: str = "general") -> str:
        """Remember a fact for the user.

        Use this when the user explicitly asks to remember something,
        or when important information is shared during the conversation.
        """
        unit = ContextUnit(
            source="voice_agent",
            data_type="memory_fact",
            payload={"fact": fact, "category": category},
        )
        await self._brain.remember(unit)
        return f"Remembered: {fact}"

    @function_tool()
    async def dispatch_task(self, task_description: str) -> str:
        """Dispatch a complex task to ContextRouter for multi-step execution.

        Use this for tasks that require multiple tools, web search,
        or interaction with external systems.
        """
        unit = ContextUnit(
            source="voice_agent",
            data_type="dispatch_request",
            payload={"prompt": task_description},
        )
        result = await self._router.dispatch(unit)
        return result.payload.get("response", "Task completed.")


async def entrypoint(ctx: agents.JobContext):
    """LiveKit agent entrypoint — called when a user joins a room."""

    # Authenticate via ContextToken (passed as room metadata)
    token_str = ctx.room.metadata  # Token injected when creating room
    if token_str:
        shield = ShieldClient()
        is_valid = await shield.verify_token(token_str)
        if not is_valid:
            logger.error("Invalid ContextToken, refusing session")
            return

    # Connect to the room
    await ctx.connect()

    # Create agent session with OpenAI Realtime model
    session = AgentSession(
        llm=openai.realtime.RealtimeModel(
            voice="alloy",
            temperature=0.7,
            modalities=["audio", "text"],
        ),
    )

    # Start the agent
    await session.start(
        room=ctx.room,
        agent=ContextUnityVoiceAgent(),
        room_input_options=RoomInputOptions(),
    )

    # Greet the user
    await session.say("Hello! How can I help you?")


# LiveKit agent worker
if __name__ == "__main__":
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
        ),
    )
```

### 4.2 Session Flush (On Disconnect)

```python
# services/contextspatial/src/contextspatial/voice/flush.py
"""Session flush — pack transcript into ContextUnit on session end."""

from contextunity.core import ContextUnit
from datetime import datetime

async def flush_voice_session(
    session_id: str,
    transcript: list[dict],
    started_at: datetime,
    tenant_id: str,
    tokens_used: int,
    brain_client,
    audit_client,
) -> dict:
    """Flush voice session to Brain (memory) and Shield (audit).

    Called automatically when the user disconnects from the LiveKit room.
    """
    duration = (datetime.utcnow() - started_at).total_seconds()

    # Pack everything into one ContextUnit
    unit = ContextUnit(
        source="voice_session",
        data_type="voice_session_summary",
        tenant_id=tenant_id,
        payload={
            "session_id": session_id,
            "duration_seconds": duration,
            "tokens_used": tokens_used,
            "transcript": transcript,
            "turn_count": len([t for t in transcript if t["role"] == "user"]),
        },
    )

    # Async writes — don't block disconnect
    import asyncio
    await asyncio.gather(
        brain_client.upsert(unit),   # Store in long-term memory
        audit_client.log(unit),       # Audit trail
    )

    return {
        "session_id": session_id,
        "duration_seconds": duration,
        "tokens_used": tokens_used,
    }
```

---

## 5. Infrastructure Setup

### 5.1 LiveKit Cloud (Free Tier)

```bash
# 1. Create project at https://cloud.livekit.io
#    Get: LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET

# 2. Install LiveKit agents SDK
pip install \
    livekit-agents \
    livekit-plugins-openai

# 3. Set environment variables
export LIVEKIT_URL=wss://your-project.livekit.cloud
export LIVEKIT_API_KEY=APIsomething
export LIVEKIT_API_SECRET=your-secret
export OPENAI_API_KEY=sk-...

# 4. Run the agent (connects to LiveKit Cloud, waits for room joins)
python -m contextspatial.voice.agent start
```

### 5.2 Browser Client (Minimal)

```html
<!-- Minimal voice client — can be served from ContextView or standalone -->
<script src="https://cdn.jsdelivr.net/npm/livekit-client/dist/livekit-client.umd.js"></script>
<script>
async function startVoiceSession() {
    // Get token from your backend (which calls LiveKit API)
    const resp = await fetch('/api/v1/voice/token', {
        headers: { 'X-API-Key': apiKey }
    });
    const { token, url } = await resp.json();

    // Connect to LiveKit room
    const room = new LivekitClient.Room();
    await room.connect(url, token);

    // Enable microphone — that's it!
    await room.localParticipant.setMicrophoneEnabled(true);

    console.log('Voice session active — speak!');
}
</script>
```

### 5.3 Token Endpoint (Router REST API)

```python
# cu/router/api/v1/voice.py
"""Voice session token endpoint."""

from livekit.api import LiveKitAPI, AccessToken, VideoGrants

@router.post("/api/v1/voice/token")
async def create_voice_token(
    api_key: str = Header(alias="X-API-Key"),
) -> dict:
    """Create a LiveKit room token for a voice session.

    1. Verify API key via Shield
    2. Create LiveKit room
    3. Generate participant token
    4. Inject ContextToken as room metadata
    """
    # Verify caller
    ctx_token = await shield.verify_api_key(api_key)

    # Create LiveKit room with ContextToken as metadata
    room_name = f"voice-{uuid.uuid4().hex[:8]}"

    token = (
        AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
        .with_identity(ctx_token.agent_id)
        .with_grants(VideoGrants(room_join=True, room=room_name))
        .with_metadata(ctx_token.to_string())  # ContextToken for agent auth
        .to_jwt()
    )

    return {
        "token": token,
        "url": LIVEKIT_URL,
        "room": room_name,
    }
```

---

## 6. Phone Support (SIP Trunk)

LiveKit has built-in SIP trunk support, enabling phone calls without any code changes:

```
Phone Call (PSTN)
     │
     ▼
Twilio / Telnyx SIP Trunk
     │
     ▼
LiveKit SIP Bridge (built-in)
     │
     ▼
LiveKit Room (same as browser)
     │
     ▼
Your LiveKit Agent (unchanged!)
     │
     ▼
ContextUnity mesh (unchanged!)
```

Configuration only — no code changes:
```yaml
# livekit-sip.yaml
sip:
  trunk:
    provider: twilio
    phone_number: "+380XXXXXXXXX"
    inbound_rules:
      - match: "*"
        room_prefix: "phone-"
        agent: true  # auto-dispatch agent to room
```

---

## 7. Directory Structure

```
services/contextspatial/
├── src/contextspatial/
│   ├── __init__.py
│   ├── voice/                    # ← NEW: Voice adapter
│   │   ├── __init__.py
│   │   ├── agent.py             # LiveKit agent (main entry point)
│   │   ├── flush.py             # Session flush to Brain/Audit
│   │   ├── tools.py             # Function tools bridging to gRPC
│   │   └── config.py            # LiveKit/voice configuration
│   │
│   ├── geo/                      # (from concept_geospatial_intelligence.md)
│   │   └── ...
│   │
│   └── spatial/                  # (from mid_spatial_indexing.md)
│       └── ...
│
├── tests/
│   ├── test_voice_agent.py
│   └── test_session_flush.py
│
└── pyproject.toml
```

---

## 8. Bimodal Service Strategy

Voice demonstrates the **three-tier commercial model** perfectly:

| Tier | Voice Implementation | Price |
|------|---------------------|-------|
| **Shovel** | Simple Twilio → GPT script, no ContextUnity | $500-2K fixed |
| **Rent** | Client gets API key → creates LiveKit rooms on YOUR cluster | $X/min of voice |
| **Factory** | Client deploys own LiveKit Agent + ContextUnity cluster (licensed) | $10K-100K/year |

---

## 9. Implementation Roadmap

### Phase 1: LiveKit Agent MVP (1 evening 🚀)

- [ ] 1.1 Create LiveKit Cloud project (free tier)
- [ ] 1.2 `pip install livekit-agents livekit-plugins-openai`
- [ ] 1.3 Write `agent.py` (~200 LOC) with OpenAI Realtime
- [ ] 1.4 Add `search_knowledge` function tool → gRPC to Brain
- [ ] 1.5 Test: speak → get voice answer with RAG
- Files: `voice/agent.py`
- Risk: **Low** — LiveKit SDK handles all complexity

### Phase 2: ContextUnity Integration (1 day)

- [ ] 2.1 Add ContextToken verification on room join
- [ ] 2.2 Add session flush to Brain on disconnect
- [ ] 2.3 Add audit trail logging via Shield
- [ ] 2.4 Add `dispatch_task` tool → gRPC to Router
- [ ] 2.5 Add `remember_fact` tool → gRPC to Brain
- Files: `voice/flush.py`, `voice/tools.py`
- Depends on: Phase 1

### Phase 3: Token Endpoint + Browser Client (1 day)

- [ ] 3.1 Add `POST /api/v1/voice/token` to Router REST API
- [ ] 3.2 Create minimal browser client (HTML + LiveKit JS SDK)
- [ ] 3.3 Add voice session link to ContextView dashboard
- [ ] 3.4 Test: browser → LiveKit → voice agent → RAG → voice response
- Files: `cu/router/api/v1/voice.py`, `static/voice.html`
- Depends on: Phase 2

### Phase 4: Phone Support (1 day)

- [ ] 4.1 Register Twilio/Telnyx SIP trunk
- [ ] 4.2 Configure LiveKit SIP bridge
- [ ] 4.3 Test: phone call → voice agent → ContextUnity
- [ ] 4.4 Add call metadata to session flush (caller ID, duration)
- Config only: `livekit-sip.yaml`
- Depends on: Phase 3

### Phase 5: Production Hardening (2 days)

- [ ] 5.1 ContextZero PII masking for voice transcripts before Brain storage
- [ ] 5.2 Rate limiting per tenant (voice minutes)
- [ ] 5.3 Concurrent session limits
- [ ] 5.4 Graceful degradation (LiveKit down → text-only fallback)
- [ ] 5.5 Voice session analytics in ContextView
- Depends on: Phase 4

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| OpenAI Realtime API latency spikes | Medium | High | Fallback to STT → LLM → TTS pipeline |
| LiveKit Cloud free tier limits | Low | Low | Upgrade to paid ($50/mo) when needed |
| Audio quality issues (codecs/NAT) | Low | Medium | LiveKit handles all codec + NAT |
| gRPC bridge adds latency to function calls | Medium | Medium | Keep gRPC calls async, LLM continues talking |
| Transcript PII leaks to Brain | Medium | High | Route through Zero before Brain flush |

## Success Criteria

- [ ] Voice session from browser → RAG answer → voice response in < 3 seconds
- [ ] Function call (search_knowledge) returns results while LLM still speaking
- [ ] Session flush creates valid ContextUnit in Brain with full transcript
- [ ] ContextToken verification blocks unauthorized room joins
- [ ] Phone call works end-to-end via SIP trunk (no code changes)
- [ ] Voice sessions visible in ContextView agent traces


# ==========================================================================
# FILE: docs/plans/spatial/mid_spatial_indexing.md
# ==========================================================================

# Plan: Spatial Indexing & 3D Mapping

## Problem Statement
Current Knowledge Graph is 2D/Relational. To support VR/AR immersion, nodes need 3D coordinates (x, y, z) calculated based on their relationships.

## Goals
- Implement a Force-Directed Graph algorithm in `contextspatial`.
- Store relative positions in `contextunity.brain`.
- Sync updates via WebSockets to `contextunity.view`.

## Tasks
- [ ] Select library for spatial calculations (NetworkX or custom Python script).
- [ ] Implement x,y,z coordinate generation.
- [ ] Add `spatial` modality handling to `ContextUnit`.


# ==========================================================================
# FILE: docs/plans/view/high_autonomous_control_panel.md
# ==========================================================================

# ContextView: Autonomous Control Panel (Read-Write Dashboard)

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: 🔴 HIGH
> **Scope**: View (Dashboard, AdminService, MCP), Router (HITL bridge), Brain (tenant enforcement), Shield (token minting)
> **Blast Radius**: High (View + Router + Brain + Shield)
> **Depends on**: `token-enforcement-plan.md`, `router/high_runtime_dispatcher_and_sandboxes.md` (Phase 3: HITL), `shield/high_secrets_vault_and_encryption.md`

---

## 0. Executive Summary

Transform ContextView from a **Read-Only observability dashboard** into an **Autonomous Read-Write Control Panel** — the operational heart of the AI Operating System. A dashboard that can only read becomes boring. A dashboard that can **command** becomes the **nerve center**.

### Current State (Read-Only)

| Capability | Status | Mechanism |
|------------|--------|-----------|
| Trace browsing | ✅ Done | Direct SQL to `brain.agent_traces` via `brain_db.py` |
| Agent config CRUD | ✅ Done | Django ORM (`Agent` model) |
| Memory browsing | ✅ Done | Direct SQL to `brain.episodic_events` |
| Knowledge browsing | ✅ Done | Direct SQL to `brain.knowledge_nodes` |
| Analytics & charts | ✅ Done | `get_analytics_summary()` in `brain_db.py` |
| Langfuse cross-referencing | ✅ Done | `get_langfuse_url()` URL builder |
| AdminService gRPC (11 RPCs) | ✅ Done | Read-heavy RPCs |
| MCP Server (7 tools) | ✅ Done | All `query` tagged |

### Target State (Read-Write)

| Capability | Status | Mechanism |
|------------|--------|-----------|
| **HITL Inbox** | 📋 Planned | WebSocket push from Router → View UI with Approve/Deny buttons |
| **Retry Trace** | 📋 Planned | View → Router gRPC: resume graph from failure checkpoint |
| **Trigger Worker Jobs** | 📋 Planned | View → Worker (Temporal): start workflows on demand |
| **Multi-Tenant Security** | 📋 Planned | ContextToken `allowed_tenants` enforcement at Brain SQL level |
| **Agent Control** | 📋 Planned | Pause/Resume agents, rotate API keys, update tool policies |

---

## 1. Architecture: Read-Write Data Flow

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         ContextView (Django)                              │
│                                                                          │
│  ┌─────────────────────────────────────────────────────────────────────┐ │
│  │                        Browser (Dashboard UI)                       │ │
│  │                                                                     │ │
│  │  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌─────────────┐  │ │
│  │  │ HITL Inbox │  │ Retry Trace│  │ Jobs Panel │  │ Tenant Picker│  │ │
│  │  │ ⬡ Approve  │  │ ↻ Rerun    │  │ ▶ Run Now! │  │ 🏥 Clinic A │  │ │
│  │  │ ✕ Deny     │  │ from step  │  │ Harvester  │  │ 🏗️ Tenant B │  │ │
│  │  └─────┬──────┘  └─────┬──────┘  └──────┬─────┘  └──────┬──────┘  │ │
│  │        │               │                │               │          │ │
│  └────────┼───────────────┼────────────────┼───────────────┼──────────┘ │
│           │               │                │               │            │
│  ┌────────▼───────────────▼────────────────▼───────────────▼──────────┐ │
│  │              Django Views / API Endpoints                          │ │
│  │  POST /dashboard/hitl/approve/     POST /dashboard/jobs/trigger/   │ │
│  │  POST /dashboard/traces/{id}/retry/ GET  /dashboard/hitl/inbox/    │ │
│  └────────┬───────────────┬────────────────┬───────────────┬──────────┘ │
│           │               │                │               │            │
└───────────┼───────────────┼────────────────┼───────────────┼────────────┘
            │               │                │               │
    ┌───────▼───────┐ ┌─────▼──────┐ ┌──────▼──────┐ ┌─────▼──────────┐
    │   Router      │ │   Router   │ │   Worker    │ │   Brain        │
    │   gRPC        │ │   gRPC     │ │   Temporal  │ │   gRPC / SQL   │
    │               │ │            │ │             │ │                │
    │ ApproveHITL() │ │ RetryTrace │ │ StartWF()  │ │ All reads are  │
    │ DenyHITL()    │ │ from Redis │ │ HarvesterWF│ │ filtered by    │
    │               │ │ checkpoint │ │ MatcherWF  │ │ ContextToken   │
    │ ToolRisk      │ │            │ │            │ │ allowed_tenants│
    └───────────────┘ └────────────┘ └────────────┘ └────────────────┘
```

---

## 2. HITL Inbox (Human-in-the-Loop Approval)

**The single most powerful feature.** When a Router agent encounters a `ToolRisk.CONFIRM` tool (e.g., `execute_sql_write`, `deploy_infrastructure`, `delete_data`), the graph **pauses** and the pending action appears in ContextView's HITL Inbox.

### 2.1 HITL Flow

```
Agent (Router)                    Redis                    ContextView
     │                              │                           │
     │  Tool: delete_data           │                           │
     │  Risk: CONFIRM               │                           │
     │──── Pause graph ────────────▶│                           │
     │     Store state +            │                           │
     │     approval_request to      │                           │
     │     key: hitl:{approval_id}  │                           │
     │                              │                           │
     │                              │◀──── Poll / Subscribe ────│
     │                              │      (WebSocket or        │
     │                              │       Redis PubSub)       │
     │                              │                           │
     │                              │      UI shows:            │
     │                              │      🟡 Waiting: delete_data
     │                              │      Args: {table: "users"}
     │                              │      Agent: dispatcher    │
     │                              │      [Approve] [Deny]     │
     │                              │                           │
     │                              │◀──── POST /hitl/approve/ ─│
     │                              │      approval_id=abc123   │
     │                              │                           │
     │◀── Resume graph ────────────│                           │
     │    (Redis pub/sub signal)    │                           │
     │                              │                           │
     │  Execute: delete_data        │                           │
     │  Trace status: ✅ Completed  │                           │
```

### 2.2 Redis Key Schema

```
# Pending approval request (TTL: configurable, default 5 min)
hitl:{approval_id} = {
    "approval_id": "abc-123",
    "trace_id": "trace-456",
    "agent_id": "dispatcher",
    "tenant_id": "med_clinic_1",
    "tool_name": "execute_sql_write",
    "tool_args": {"query": "DROP TABLE temp_data", "database": "client_db"},
    "risk_level": "confirm",
    "graph_name": "sql_analytics",
    "graph_checkpoint": "... LangGraph serialized state ...",
    "requested_at": "2026-02-18T06:00:00Z",
    "timeout_at": "2026-02-18T06:05:00Z",
    "status": "pending"  # pending → approved → denied → expired
}

# Active approvals index (sorted set by requested_at)
hitl:inbox:pending = [approval_id_1, approval_id_2, ...]

# Approval response channel (pub/sub)
hitl:response:{approval_id} → {"action": "approve" | "deny", "by": "admin@cu", "at": "..."}
```

### 2.3 View: HITL Endpoints

```python
# dashboard/views/hitl.py

def hitl_inbox(request):
    """Render HITL inbox with pending approval requests."""
    # Read from Redis sorted set
    pending = redis.zrangebyscore("hitl:inbox:pending", "-inf", "+inf")
    approvals = [json.loads(redis.get(f"hitl:{aid}")) for aid in pending]
    return render(request, "dashboard/hitl_inbox.html", {"approvals": approvals})


@require_POST
@login_required
def hitl_approve(request, approval_id):
    """Approve a pending HITL request."""
    # 1. Verify user has admin permissions (ContextToken check)
    # 2. Update Redis key status to "approved"
    # 3. Publish response to hitl:response:{approval_id}
    # 4. Router picks up and resumes graph
    redis.hset(f"hitl:{approval_id}", "status", "approved")
    redis.publish(f"hitl:response:{approval_id}", json.dumps({
        "action": "approve",
        "by": request.user.email,
        "at": datetime.utcnow().isoformat(),
    }))
    return JsonResponse({"status": "approved"})


@require_POST
@login_required
def hitl_deny(request, approval_id):
    """Deny a pending HITL request."""
    reason = request.POST.get("reason", "Denied by admin")
    redis.hset(f"hitl:{approval_id}", mapping={"status": "denied", "deny_reason": reason})
    redis.publish(f"hitl:response:{approval_id}", json.dumps({
        "action": "deny",
        "by": request.user.email,
        "reason": reason,
        "at": datetime.utcnow().isoformat(),
    }))
    return JsonResponse({"status": "denied"})
```

### 2.4 UI: HITL Inbox Template

The HITL Inbox should be a prominent tab in the dashboard navigation with a **live badge counter**:

```
┌─────────────────────────────────────────────────────────────────────────┐
│  Dashboard │ Traces │ Agents │ Memory │ Events │ 🔔 HITL Inbox (3)  │ Jobs │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ⚠️ Pending Approvals                                                   │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🟡 execute_sql_write — DROP TABLE temp_data                       │ │
│  │    Agent: dispatcher  │  Tenant: med_clinic_1  │  2 min ago       │ │
│  │    Graph: sql_analytics  │  Risk: 🔴 CONFIRM                     │ │
│  │    ┌──────────────┐  ┌──────────────┐                             │ │
│  │    │ ✅ Approve    │  │ ❌ Deny       │                             │ │
│  │    └──────────────┘  └──────────────┘                             │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🟡 deploy_infrastructure — pulumi up (contextmed-prod)                  │ │
│  │    Agent: devops  │  Tenant: contextmed  │  5 min ago                   │ │
│  │    ┌──────────────┐  ┌──────────────┐                             │ │
│  │    │ ✅ Approve    │  │ ❌ Deny       │                             │ │
│  │    └──────────────┘  └──────────────┘                             │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                                                         │
│  📋 Recent Decisions                                                    │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ ✅ Approved: send_email — 10 min ago — by admin@contextunity.com  │ │
│  │ ❌ Denied:  delete_data — 1 hour ago — "Not authorized for prod"  │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.5 Cross-Reference: Router HITL Integration

This plan **extends** `router/high_runtime_dispatcher_and_sandboxes.md` Phase 3 (ToolRisk HITL). The Router's `HITLManager` sends approval requests to:

1. **Telegram** (push notification — already planned)
2. **ContextView WebSocket** (real-time inbox — **this plan**)
3. **Redis PubSub** (fallback for CLI listeners)

ContextView becomes the **primary admin UI** for HITL approvals, replacing ad-hoc Telegram buttons.

---

## 3. Retry Trace (Rerun from Failure)

When a trace fails at a specific step (e.g., `execute_sql` times out due to client DB), the admin should be able to click **[↻ Rerun from failure]** in the trace detail view.

### 3.1 How It Works

```
View (Trace Detail)                   Router (gRPC)                    Redis
       │                                    │                            │
       │  Click [↻ Rerun from failure]      │                            │
       │                                    │                            │
       │  POST /traces/{trace_id}/retry/    │                            │
       │  ───────────────────────────────▶  │                            │
       │     payload: {                     │                            │
       │       trace_id: "abc-123",         │                            │
       │       from_step: "execute_sql",    │◀── Load checkpoint ────────│
       │       override_params: {}          │    from Redis/LangGraph    │
       │     }                              │                            │
       │                                    │                            │
       │                                    │── Resume graph ──────────▶│
       │                                    │   from checkpoint          │
       │                                    │                            │
       │◀── New trace_id returned ──────── │                            │
       │    "retry-def-456"                 │                            │
       │    Redirect to new trace           │                            │
```

### 3.2 Requirements

1. **Router must checkpoint graph state to Redis** (already planned in `router/high_runtime_dispatcher_and_sandboxes.md` Phase 4: Persistent Session)
2. **New AdminService RPC: `RetryTrace`**
3. **Brain must store the `parent_trace_id` field** — so retried traces link back to the original
4. **UI: Retry button** visible only on traces with status `error` or `timeout`

### 3.3 New AdminService RPC

```protobuf
// protos/admin.proto (addition)
// RetryTrace is exposed by AdminService and proxied to Router
rpc RetryTrace (ContextUnit) returns (ContextUnit);
// Request payload: { trace_id, from_step, override_params }
// Response payload: { new_trace_id, status }
```

### 3.4 View Implementation

```python
# dashboard/views/traces.py (addition)

@require_POST
@login_required
def retry_trace(request, trace_id):
    """Retry a failed trace from its failure point."""
    # 1. Load trace from Brain to verify it exists and failed
    trace = brain_db.get_trace_by_id(trace_id)
    if not trace:
        return JsonResponse({"error": "Trace not found"}, status=404)

    # 2. Send retry request to Router via AdminService gRPC
    admin_client = get_admin_client()
    response = await admin_client.retry_trace(
        trace_id=trace_id,
        from_step=request.POST.get("from_step", ""),
    )

    # 3. Redirect to new trace
    new_trace_id = response.payload.get("new_trace_id")
    return redirect("dashboard:trace_detail", trace_id=new_trace_id)
```

---

## 4. Trigger Worker Jobs

A dedicated **Jobs** tab where the admin can manually trigger Worker workflows on demand.

### 4.1 Job Registry

```python
# contextunity/data/job_registry.py

JOB_REGISTRY = {
    "harvester_run": {
        "label": "🕷️ Run Harvester Now",
        "description": "Start a harvester crawl for a specific supplier",
        "workflow": "HarvesterCrawlWorkflow",
        "queue": "harvester-queue",
        "params": [
            {"name": "supplier_id", "type": "select", "required": True},
            {"name": "limit", "type": "number", "default": 100},
        ],
        "risk": "moderate",  # No HITL needed
    },
    "matcher_run": {
        "label": "🔗 Run Product Matcher",
        "description": "Match unlinked products via RLM decomposition",
        "workflow": "BulkMatchProductsWorkflow",
        "queue": "matcher-queue",
        "params": [
            {"name": "tenant_id", "type": "text", "required": True},
            {"name": "batch_size", "type": "number", "default": 50},
        ],
        "risk": "moderate",
    },
    "news_discovery": {
        "label": "📰 Run News Discovery",
        "description": "Discover and process new articles",
        "workflow": "NewsDiscoveryWorkflow",
        "queue": "news-queue",
        "params": [
            {"name": "feed_urls", "type": "textarea", "required": True},
        ],
        "risk": "safe",
    },
    "agent_sync": {
        "label": "🔄 Sync Agents from Brain",
        "description": "Discover and sync agent configs from Brain traces",
        "workflow": None,  # Direct function call
        "handler": "brain_db.sync_agents_from_traces",
        "params": [],
        "risk": "safe",
    },
}
```

### 4.2 UI: Jobs Panel

```
┌─────────────────────────────────────────────────────────────────────────┐
│  Dashboard │ Traces │ Agents │ Memory │ Events │ HITL Inbox │ 🚀 Jobs │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  Available Jobs                                                         │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🕷️ Run Harvester Now                                              │ │
│  │    Start a harvester crawl for a specific supplier                │ │
│  │    Supplier: [▼ Select supplier]  Limit: [100]                    │ │
│  │    ┌──────────────┐                                               │ │
│  │    │ ▶ Run Now     │                                               │ │
│  │    └──────────────┘                                               │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🔗 Run Product Matcher                                            │ │
│  │    Match unlinked products via RLM decomposition                  │ │
│  │    Tenant: [________]  Batch: [50]                                │ │
│  │    ┌──────────────┐                                               │ │
│  │    │ ▶ Run Now     │                                               │ │
│  │    └──────────────┘                                               │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                                                         │
│  📋 Running Jobs                                                        │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🕷️ Harvester — supplier: abris — Started 3 min ago — ⏳ Running  │ │
│  │ 📰 News Discovery — Started 12 min ago — ✅ Completed             │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

### 4.3 View Endpoint

```python
# dashboard/views/jobs.py

@require_POST
@login_required
def trigger_job(request, job_key):
    """Trigger a Worker job on demand."""
    job = JOB_REGISTRY.get(job_key)
    if not job:
        return JsonResponse({"error": "Unknown job"}, status=404)

    # Collect params from POST
    params = {}
    for p in job["params"]:
        val = request.POST.get(p["name"], p.get("default"))
        if p.get("required") and not val:
            return JsonResponse({"error": f"Missing: {p['name']}"}, status=400)
        params[p["name"]] = val

    if job.get("handler"):
        # Direct function call (e.g., sync_agents)
        from contextunity.data import brain_db
        result = getattr(brain_db, job["handler"].split(".")[-1])()
        return JsonResponse({"status": "completed", "result": result})

    # Temporal workflow trigger
    from contextunity.core import WorkerClient
    worker = WorkerClient()
    workflow_id = await worker.start_workflow(
        workflow_name=job["workflow"],
        queue=job["queue"],
        args=params,
    )
    return JsonResponse({"status": "started", "workflow_id": workflow_id})
```

---

## 5. Multi-Tenant Security (The "God Admin" Problem)

### 5.1 The Problem

ContextView is the **admin panel for ALL tenants**. If an attacker or careless developer gains access to the frontend, they must NOT see all tenants' data simultaneously.

### 5.2 The Solution: ContextToken Tenant Enforcement

Security is enforced at the **data plane** (Brain's SQL layer), NOT in frontend `if/else` checks.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        Token-Based Tenant Isolation                      │
│                                                                          │
│  ┌─────────────────┐     ┌───────────────────┐     ┌────────────────┐  │
│  │   Super Admin    │     │   Tenant Admin     │     │   API Client   │  │
│  │   (Your login)   │     │   (Client login)   │     │   (SaaS SDK)   │  │
│  │                  │     │                    │     │                │  │
│  │ ContextToken:    │     │ ContextToken:      │     │ ContextToken:  │  │
│  │ allowed_tenants  │     │ allowed_tenants    │     │ allowed_tenants│  │
│  │ = []  (= ALL)    │     │ = ["med_clinic_1"] │     │ = ["contextmed"]     │  │
│  │                  │     │                    │     │                │  │
│  │ UI: Tenant       │     │ UI: Sees ONLY      │     │ API: Returns   │  │
│  │ dropdown with    │     │ med_clinic_1 data   │     │ only contextmed data │  │
│  │ ALL tenants      │     │ (no dropdown)       │     │                │  │
│  └────────┬─────────┘     └────────┬───────────┘     └───────┬────────┘  │
│           │                        │                          │           │
│  ┌────────▼────────────────────────▼──────────────────────────▼────────┐ │
│  │                         ContextBrain                                │ │
│  │                                                                     │ │
│  │  BrainPermissionInterceptor:                                        │ │
│  │  1. Extract ContextToken from gRPC metadata                         │ │
│  │  2. Check token.can_access_tenant(tenant_id)                        │ │
│  │  3. If allowed_tenants == [] → admin mode (all tenants)             │ │
│  │  4. If allowed_tenants == ["X"] → SQL WHERE tenant_id IN ('X')      │ │
│  │                                                                     │ │
│  │  Result: EVEN IF frontend sends "give me all traces",               │ │
│  │  Brain physically returns ONLY the allowed tenant's data.           │ │
│  └─────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

### 5.3 ContextToken Already Supports This

From `cu/core/tokens.py` (current implementation):

```python
@dataclass
class ContextToken:
    token_id: str
    permissions: tuple[str, ...]
    allowed_tenants: tuple[str, ...]  # ← THE KEY FIELD
    # ...

    def can_access_tenant(self, tenant_id: str) -> bool:
        """Returns True if:
        - allowed_tenants is empty (admin token — unrestricted), OR
        - tenant_id is in allowed_tenants
        """
        if not tenant_id:
            return False  # abuse prevention
        if not self.allowed_tenants:
            return True   # admin: empty = all
        return tenant_id in self.allowed_tenants
```

### 5.4 Brain Already Enforces This

From `cu/brain/service/interceptors.py` and `helpers.py`:

```python
# interceptors.py
def check_permission(token, required, *, tenant_id=None):
    if tenant_id and hasattr(token, "can_access_tenant"):
        if not token.can_access_tenant(tenant_id):
            return f"tenant access denied: {tenant_id}"

# helpers.py — validate_tenant_access()
def validate_tenant_access(token, tenant_id, context):
    if hasattr(token, "can_access_tenant") and not token.can_access_tenant(tenant_id):
        context.abort(grpc.StatusCode.PERMISSION_DENIED, ...)
```

**Every Brain handler** already calls `validate_tenant_access(token, params.tenant_id, context)`. The enforcement exists — View just needs to **send the correct ContextToken** with every request.

### 5.5 View: Token-Scoped SQL Queries

Currently `brain_db.py` reads directly from Brain's PostgreSQL schema via raw SQL. **This is the security gap**: direct SQL bypasses Brain's interceptor.

**Solution**: Add mandatory `tenant_id` filtering to all `brain_db.py` queries based on the session's ContextToken:

```python
# brain_db.py — enhanced with tenant scoping

def get_traces(
    limit=100,
    tenant_id=None,
    token: ContextToken | None = None,  # ← NEW
    **kwargs,
):
    """Read traces with tenant enforcement from ContextToken."""
    effective_tenant = _resolve_tenant(tenant_id, token)
    # ... existing query with WHERE tenant_id = effective_tenant ...


def _resolve_tenant(
    explicit_tenant: str | None,
    token: ContextToken | None,
) -> str | None:
    """Resolve effective tenant_id from token and explicit value.

    Rules:
    - If token has allowed_tenants, force filter to those tenants
    - If token is admin (empty allowed_tenants), use explicit_tenant or None
    - If no token, allow None (dev mode / local only)
    """
    if token and token.allowed_tenants:
        # Non-admin: force the first tenant (multi-tenant tokens pick from UI)
        if explicit_tenant and explicit_tenant in token.allowed_tenants:
            return explicit_tenant
        return token.allowed_tenants[0]
    return explicit_tenant
```

### 5.6 View: User Roles

| Role | ContextToken | UI Capabilities |
|------|-------------|-----------------|
| **SuperAdmin** (You) | `allowed_tenants=[]`, `permissions=["admin:*"]` | Tenant picker dropdown, all features, HITL approve, job triggers |
| **TenantAdmin** (Client) | `allowed_tenants=["med_clinic_1"]`, `permissions=["view:read", "hitl:approve"]` | Single-tenant view, approve HITL for own tenant only |
| **TenantViewer** (Client staff) | `allowed_tenants=["med_clinic_1"]`, `permissions=["view:read"]` | Read-only dashboard for own tenant |
| **Service Account** | `allowed_tenants=["contextmed"]`, `permissions=["admin:traces:read"]` | API-only access for monitoring integrations |

### 5.7 View: Django Authentication → ContextToken Bridge

```python
# contextunity/middleware/token_middleware.py

class ContextTokenMiddleware:
    """Attach ContextToken to Django request from session/OAuth."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # Mint or load token from session
            token = self._get_or_mint_token(request.user)
            request.context_token = token
        else:
            request.context_token = None
        return self.get_response(request)

    def _get_or_mint_token(self, user) -> ContextToken:
        """Mint ContextToken from Django user profile.

        User.profile stores: allowed_tenants, permissions
        SuperAdmin (is_superuser=True) gets empty allowed_tenants.
        """
        from contextunity.core import TokenBuilder

        builder = TokenBuilder()
        if user.is_superuser:
            return builder.mint_root(
                user_ctx=user.username,
                permissions=("admin:*",),
                ttl_s=3600 * 8,  # 8 hours
                allowed_tenants=(),  # empty = god mode
                user_id=str(user.pk),
            )

        # Tenant user — load from profile
        profile = getattr(user, "tenant_profile", None)
        tenants = tuple(profile.allowed_tenants) if profile else ()
        perms = tuple(profile.permissions) if profile else ("view:read",)

        return builder.mint_root(
            user_ctx=user.username,
            permissions=perms,
            ttl_s=3600 * 8,
            allowed_tenants=tenants,
            user_id=str(user.pk),
        )
```

---

## 6. New Models

### 6.1 TenantProfile (Django)

```python
# contextunity/models.py (addition)

class TenantProfile(models.Model):
    """Maps Django users to ContextToken tenant scopes.

    SuperAdmins (is_superuser=True) don't need a profile — they get
    empty allowed_tenants automatically. This model is for tenant
    users (clients) only.
    """
    user = models.OneToOneField(
        "auth.User", on_delete=models.CASCADE, related_name="tenant_profile"
    )
    allowed_tenants = models.JSONField(default=list)  # ["med_clinic_1"]
    permissions = models.JSONField(default=list)      # ["view:read", "hitl:approve"]

    class Meta:
        db_table = "tenant_profiles"
        verbose_name = "Tenant Profile"
```

### 6.2 HITLDecision (Django — for audit trail)

```python
# contextunity/models.py (addition)

class HITLDecision(models.Model):
    """Audit trail for HITL approval decisions."""

    class Action(models.TextChoices):
        APPROVED = "approved"
        DENIED = "denied"
        EXPIRED = "expired"

    approval_id = models.CharField(max_length=255, unique=True)
    trace_id = models.CharField(max_length=255)
    agent_id = models.CharField(max_length=255)
    tenant_id = models.CharField(max_length=255)
    tool_name = models.CharField(max_length=255)
    tool_args = models.JSONField(default=dict)
    action = models.CharField(max_length=20, choices=Action.choices)
    decided_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL)
    reason = models.TextField(blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hitl_decisions"
        verbose_name = "HITL Decision"
        ordering = ["-decided_at"]
```

---

## 7. New AdminService RPCs

Extend the existing 11 RPCs with Write operations:

| RPC | Category | Direction | Description |
|-----|----------|-----------|-------------|
| `ApproveHITL` | HITL | Write | Approve pending HITL request. Publishes to Redis. |
| `DenyHITL` | HITL | Write | Deny pending HITL request with reason. |
| `ListPendingHITL` | HITL | Read | List pending HITL approval requests. |
| `RetryTrace` | Traces | Write | Rerun graph from failure checkpoint. Proxied to Router. |
| `TriggerJob` | Jobs | Write | Start a Worker workflow on demand. |
| `GetJobStatus` | Jobs | Read | Check status of a triggered job (Temporal query). |
| `PauseAgent` | Agents | Write | Set agent status to "paused" (skip dispatching). |
| `ResumeAgent` | Agents | Write | Set agent status to "active". |

New total: **19 RPCs** (11 existing + 8 new)

---

## 8. New MCP Tools

Extend the existing 7 tools with Write operations:

| Tool | Tags | Description |
|------|------|-------------|
| `approve_hitl` | hitl, write | Approve a pending HITL request by approval_id |
| `deny_hitl` | hitl, write | Deny a pending HITL request |
| `list_pending_hitl` | hitl, query | List pending HITL approvals |
| `trigger_job` | jobs, write | Trigger a Worker job |
| `retry_trace` | traces, write | Retry a failed trace |

New total: **12 MCP tools** (7 existing + 5 new)

---

## 9. Use Cases

### 9.1 CONTEXTMED Healthcare — Chief Medical Officer Dashboard

**Scenario**: Hospital chief logs into `med.contextrouter.org/dashboard/`.

- Token: `allowed_tenants=["contextmed_clinic_A"]`, `permissions=["view:read", "hitl:approve"]`
- UI: Sees **only** traces from CONTEXTMED Clinic A
- HITL: Can approve SQL queries that the AI agent wants to run on their database
- Jobs: Cannot trigger global jobs (only tenant-scoped ones)
- **Brain protection**: Even if the chief tries to manipulate API requests, Brain returns only `contextmed_clinic_A` data

### 9.2 SuperAdmin — Complete Control

**Scenario**: You (the owner) log into the same URL.

- Token: `allowed_tenants=[]`, `permissions=["admin:*"]`
- UI: Tenant picker dropdown — switch between all tenants
- HITL: Approve/deny any pending request across all tenants
- Jobs: Trigger any workflow (Harvester, Matcher, News)
- Retry: Rerun any failed trace from any checkpoint

### 9.3 DevOps Bot — Automated Monitoring

**Scenario**: A MCP-connected monitoring agent queries View.

- Token: `allowed_tenants=[]`, `permissions=["admin:traces:read", "admin:health:read"]`
- Can read all traces and health data but CANNOT approve HITL or trigger jobs

---

## 10. Implementation Roadmap

### Phase 1: Tenant Scoping (3 days) — Foundation

- [ ] 1.1 Create `TenantProfile` Django model + migration
- [ ] 1.2 Create `ContextTokenMiddleware` — mint ContextToken from Django session
- [ ] 1.3 Add `_resolve_tenant()` to `brain_db.py` — scope all SQL queries
- [ ] 1.4 Add **tenant picker dropdown** to dashboard header (SuperAdmin only)
- [ ] 1.5 Wire `request.context_token` into all dashboard views
- [ ] 1.6 Tests: tenant isolation (user A can't see user B data)
- [ ] 1.7 **Graph topology dashboard**: display compiled graph topology from stored manifest metadata. Expose via Admin gRPC. *(Moved from [Graph Compiler 5.13](../router/high_graph_compiler.md))*
- Files: `models.py`, `middleware/token_middleware.py`, `data/brain_db.py`, `views/*.py`
- Risk: **High** — must not break existing admin access
- Depends on: `token-enforcement-plan.md` Phase 1

### Phase 2: HITL Inbox (5 days) — The Crown Jewel

- [ ] 2.1 Create `dashboard/views/hitl.py` — inbox, approve, deny views
- [ ] 2.2 Create `templates/dashboard/hitl_inbox.html`
- [ ] 2.3 Add Redis integration for HITL key reads (poll or WebSocket)
- [ ] 2.4 Create `HITLDecision` model + migration (audit trail)
- [ ] 2.5 Add `ApproveHITL`, `DenyHITL`, `ListPendingHITL` RPCs to AdminService
- [ ] 2.6 Add live badge counter in navbar (JS polling or WebSocket)
- [ ] 2.7 Add MCP tools: `approve_hitl`, `deny_hitl`, `list_pending_hitl`
- [ ] 2.8 Tests: approve flow, deny flow, expiration, audit logging
- Files: `views/hitl.py`, `templates/dashboard/hitl_inbox.html`, `models.py`, `service/admin_service.py`, `mcp/server.py`
- Risk: **Critical** — must coordinate with Router HITL implementation
- Depends on: Phase 1, `router/high_runtime_dispatcher_and_sandboxes.md` Phase 3

### Phase 3: Jobs Panel (3 days)

- [ ] 3.1 Create `data/job_registry.py` — configurable job definitions
- [ ] 3.2 Create `dashboard/views/jobs.py` — trigger, status views
- [ ] 3.3 Create `templates/dashboard/jobs.html`
- [ ] 3.4 Add `TriggerJob`, `GetJobStatus` RPCs to AdminService
- [ ] 3.5 Add MCP tool: `trigger_job`
- [ ] 3.6 Add WorkerClient integration (Temporal workflow start)
- [ ] 3.7 Tests: trigger job, verify Temporal workflow started
- Files: `data/job_registry.py`, `views/jobs.py`, `templates/dashboard/jobs.html`, `service/admin_service.py`
- Risk: **Medium** — requires WorkerClient SDK support
- Depends on: Phase 1

### Phase 4: Retry Trace (3 days)

- [ ] 4.1 Add `RetryTrace` RPC to AdminService (proxy to Router)
- [ ] 4.2 Add retry button in `trace_detail.html` (only for failed traces)
- [ ] 4.3 Add `parent_trace_id` field to Brain's `agent_traces` schema
- [ ] 4.4 Update Router to expose `RetryTrace` via gRPC
- [ ] 4.5 Add MCP tool: `retry_trace`
- [ ] 4.6 Tests: retry flow, trace lineage (parent → child)
- Files: `service/admin_service.py`, `templates/dashboard/trace_detail.html`
- Risk: **High** — depends on Router graph checkpoint implementation
- Depends on: `router/high_runtime_dispatcher_and_sandboxes.md` Phase 4

### Phase 5: Agent Control (2 days)

- [ ] 5.1 Add `PauseAgent`, `ResumeAgent` RPCs to AdminService
- [ ] 5.2 Add pause/resume buttons in `agent_detail.html`
- [ ] 5.3 Wire status changes to Router (Router skips paused agents)
- [ ] 5.4 Tests: pause agent → verify Router skips it
- Files: `service/admin_service.py`, `templates/dashboard/agent_detail.html`
- Risk: **Medium** — requires Router to respect agent status
- Depends on: Phase 1

### Phase 6: WebSocket Real-Time Updates (3 days)

- [ ] 6.1 Add Django Channels or SSE endpoint for live HITL updates
- [ ] 6.2 Live badge counter for HITL inbox
- [ ] 6.3 Live job status updates (running → completed)
- [ ] 6.4 Live trace updates (new traces appear in list)
- Files: `routing.py`, consumer or SSE endpoint
- Risk: **Medium** — Django Channels adds a dependency
- Depends on: Phase 2, Phase 3

---

## 11. Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Tenant isolation bypass via direct SQL | High | Critical | `_resolve_tenant()` enforcement in brain_db.py + integration tests |
| HITL approval timeout without notification | Medium | High | Multiple channels (View + Telegram), configurable timeout |
| Retry creates infinite loops | Low | Medium | Max retry count per trace (3), exponential backoff |
| Job trigger abuse (run Harvester 1000x) | Medium | Medium | Rate limiting on trigger endpoint, role-based access |
| Brain data visible without token (dev mode) | High | High | Token middleware mandatory in production, warn in dev |
| WebSocket/SSE adds Django Channels dependency | Medium | Low | Start with polling (Phase 2), upgrade to WebSocket (Phase 6) |

---

## 12. Success Criteria

- [ ] SuperAdmin sees all tenants via dropdown, TenantAdmin sees only their data
- [ ] HITL Inbox shows pending approvals with Approve/Deny buttons
- [ ] Approved HITL request resumes Router graph execution
- [ ] Denied HITL request stops tool execution with audit trail
- [ ] Jobs panel triggers Worker workflows and shows live status
- [ ] Failed trace can be retried from failure point
- [ ] Paused agent is skipped by Router dispatcher
- [ ] All 19 AdminService RPCs operational
- [ ] All 12 MCP tools operational
- [ ] Zero data leakage between tenants (integration test verified)

---

## 13. File Impact Summary

| File | Action | Lines δ |
|------|--------|---------|
| `models.py` | Add `TenantProfile`, `HITLDecision` | +40 |
| `middleware/token_middleware.py` | New | +60 |
| `data/brain_db.py` | Add `_resolve_tenant()`, scope queries | +30 |
| `data/job_registry.py` | New | +50 |
| `views/hitl.py` | New | +100 |
| `views/jobs.py` | New | +80 |
| `views/traces.py` | Add retry endpoint | +30 |
| `templates/dashboard/hitl_inbox.html` | New | +120 |
| `templates/dashboard/jobs.html` | New | +100 |
| `service/admin_service.py` | Add 8 RPCs | +200 |
| `mcp/server.py` | Add 5 tools | +80 |
| `urls.py` | Add HITL, Jobs, Retry routes | +15 |
| **Total** | | **~905** |

---

*Cross-references:*
- `router/high_runtime_dispatcher_and_sandboxes.md` — Phase 3 (ToolRisk HITL), Phase 4 (Persistent Session)
- `token-enforcement-plan.md` — Phase 1 (Unified interceptor), Phase 2 (Client tokens)
- `shield/high_secrets_vault_and_encryption.md` — Token minting via Shield
- `unity/high_federated_tool_execution.md` — BiDi Binding, project-local tool execution

*Last updated: 2026-02-18*


# ==========================================================================
# FILE: docs/plans/view/high_enterprise_analytics_platform.md
# ==========================================================================

# Enterprise Analytics Platform

## Problem Statement

ContextRouter lacks comprehensive analytics and monitoring capabilities needed for enterprise deployment. Current observability plans focus on basic tracing and logging, but enterprises need advanced analytics for usage patterns, performance optimization, user behavior insights, and business intelligence to justify investment and optimize operations.

## Target Architecture

### Analytics Framework Components

#### 1. Usage Analytics Engine
- **Query analytics**: Track query patterns, success rates, latency distributions
- **User behavior**: Analyze user interaction patterns and preferences
- **Content analytics**: Track which knowledge sources are most valuable
- **Performance metrics**: Monitor system performance and identify bottlenecks

#### 2. Business Intelligence Dashboard
- **Executive dashboards**: High-level KPIs and business metrics with <5s latency
- **Operational dashboards**: System health and performance monitoring
- **User analytics**: Usage patterns and adoption metrics
- **Content analytics**: Knowledge base effectiveness and coverage
- **Real-time updates**: Sub-second dashboard refresh rates

#### 3. Predictive Analytics
- **Usage forecasting**: Predict system load and resource requirements with >80% accuracy
- **Content recommendations**: Suggest optimal knowledge sources
- **Performance optimization**: Identify and recommend system improvements
- **User experience insights**: Predict and prevent user friction points
- **Automated insights**: AI-generated insights reducing manual analysis by 70%

#### 4. Advanced Monitoring
- **Anomaly detection**: Automated detection of unusual patterns
- **Root cause analysis**: Automated problem diagnosis and recommendations
- **Capacity planning**: Data-driven infrastructure planning
- **Security analytics**: Advanced threat detection and response

#### 5. Data Export & Integration
- **API access**: Programmatic access to analytics data
- **Third-party integrations**: Native connectors to Tableau, Power BI, Looker
- **Data warehouse export**: Automated export to enterprise data warehouses
- **Real-time streaming**: Stream analytics data to external systems

## Implementation Steps

### Phase 1: Core Analytics Collection (Weeks 1-3)

#### Step 1.1: Analytics Data Model
- Design analytics schema for storing usage and performance data
- Implement efficient data collection with minimal performance impact
- Create data retention and aggregation policies
- Set up analytics database infrastructure

```sql
-- Analytics events table
CREATE TABLE analytics_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type TEXT NOT NULL,
    user_id UUID,
    session_id TEXT,
    tenant_id UUID,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT now(),
    event_data JSONB NOT NULL,
    metadata JSONB DEFAULT '{}'::jsonb
);

-- Analytics aggregations table
CREATE TABLE analytics_aggregations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    aggregation_type TEXT NOT NULL,
    time_bucket TIMESTAMPTZ NOT NULL,
    dimensions JSONB NOT NULL,
    metrics JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Create indexes for efficient querying
CREATE INDEX analytics_events_timestamp_idx ON analytics_events (timestamp);
CREATE INDEX analytics_events_user_id_timestamp_idx ON analytics_events (user_id, timestamp);
CREATE INDEX analytics_events_event_type_timestamp_idx ON analytics_events (event_type, timestamp);
CREATE INDEX analytics_aggregations_time_bucket_idx ON analytics_aggregations (time_bucket);
```

#### Step 1.2: Event Collection System
- Implement structured event collection throughout the codebase
- Add analytics hooks to key user interaction points
- Create event buffering and batching for performance
- Implement event validation and filtering

#### Step 1.3: Real-time Aggregation
- Implement real-time event aggregation using streaming processing
- Create aggregation pipelines for common metrics
- Set up automated aggregation job scheduling
- Implement aggregation backfill for historical data

### Phase 2: Analytics Processing & Storage (Weeks 4-6)

#### Step 2.1: Analytics Processing Pipeline
- Implement stream processing for real-time analytics
- Create batch processing for complex aggregations
- Add machine learning pipelines for predictive analytics
- Implement data quality monitoring and validation

#### Step 2.2: Analytics Storage Optimization
- Design time-series optimized storage for metrics
- Implement data compression and archival strategies
- Create analytics data partitioning and sharding
- Set up analytics data backup and disaster recovery

#### Step 2.3: Predictive Analytics Engine
- Implement usage forecasting models
- Create content recommendation algorithms
- Add performance prediction capabilities
- Develop user behavior prediction models

### Phase 3: Dashboard & Visualization (Weeks 7-9)

#### Step 3.1: Analytics API Layer
- Create REST APIs for analytics data access
- Implement query optimization for analytics workloads
- Add authentication and authorization for analytics access
- Create rate limiting and resource management

#### Step 3.2: Dashboard Framework
- Implement customizable dashboard system
- Create pre-built dashboard templates
- Add real-time dashboard updates
- Implement dashboard sharing and collaboration features

#### Step 3.3: Third-party Integrations
- Create connectors for popular BI tools
- Implement data export APIs for enterprise systems
- Add webhook notifications for analytics events
- Create integration testing framework

### Phase 4: Advanced Features (Weeks 10-12)

#### Step 4.1: Anomaly Detection
- Implement statistical anomaly detection algorithms
- Create alerting system for detected anomalies
- Add automated root cause analysis
- Implement anomaly pattern learning

#### Step 4.2: Automated Insights
- Implement automated insight generation
- Create natural language explanations for analytics
- Add automated report generation
- Implement insight recommendation engine

#### Step 4.3: Enterprise Integration
- Create enterprise-grade security for analytics
- Implement multi-tenant analytics isolation
- Add compliance features for analytics data
- Create enterprise support and maintenance features

## Security-by-Design Invariants (MANDATORY)

- **Analytics data isolation**: Analytics data must be properly isolated by tenant and user
- **PII protection**: Analytics data must not contain sensitive user information
- **Access control**: Analytics access must follow principle of least privilege
- **Data retention**: Analytics data retention must comply with privacy regulations
- **Audit logging**: All analytics access must be logged and auditable

## Testing Strategy

### Unit Testing
- Analytics data model validation
- Event collection accuracy testing
- Aggregation logic testing
- API endpoint testing

### Integration Testing
- End-to-end analytics pipeline testing
- Dashboard functionality testing
- Third-party integration testing
- Performance testing under load

### Analytics Testing
- Analytics accuracy validation
- Predictive model testing
- Anomaly detection testing
- Insight generation testing

### Security Testing
- Analytics data access control testing
- PII leakage prevention testing
- Audit logging completeness testing
- Multi-tenant isolation testing

## Success Criteria

### Functional Criteria
- [ ] All user interactions captured and analyzed
- [ ] Real-time dashboards with <5 second latency
- [ ] Predictive analytics with >80% accuracy
- [ ] Anomaly detection with <1% false positive rate
- [ ] Automated insights generated daily
- [ ] Full API access to analytics data
- [ ] Third-party BI tool integration working

### Performance Criteria
- [ ] Analytics collection adds <1% latency to user requests
- [ ] Dashboard queries complete in <2 seconds
- [ ] Analytics processing handles 10,000+ events/second
- [ ] Storage costs increase <50% for analytics data
- [ ] Analytics queries scale to 100+ concurrent users

### Security Criteria
- [ ] No PII leakage in analytics data
- [ ] Proper access controls enforced
- [ ] Analytics data encrypted at rest and in transit
- [ ] Audit logs complete and tamper-proof
- [ ] Multi-tenant isolation verified

### Business Criteria
- [ ] Executive dashboards provide actionable insights
- [ ] Usage forecasting accuracy >85%
- [ ] Automated insights reduce manual analysis by 70%
- [ ] Customer satisfaction with analytics features >4.5/5
- [ ] Analytics features drive 20%+ improvement in key metrics

## Risk Assessment

### Technical Risks
- **Performance impact**: Analytics collection may slow down user requests → Mitigation: Asynchronous processing and sampling
- **Storage costs**: Analytics data may increase storage costs significantly → Mitigation: Data compression and retention policies
- **Data accuracy**: Analytics may provide incorrect insights → Mitigation: Validation pipelines and quality monitoring

### Operational Risks
- **Alert fatigue**: Too many analytics alerts may overwhelm operations → Mitigation: Alert prioritization and automation
- **Data privacy**: Analytics may inadvertently expose sensitive data → Mitigation: PII detection and redaction
- **System complexity**: Analytics adds significant system complexity → Mitigation: Modular design and clear separation of concerns

### Business Risks
- **Cost overruns**: Analytics implementation may exceed budget → Mitigation: Phased implementation with clear milestones
- **Adoption resistance**: Users may not adopt analytics features → Mitigation: User research and iterative design
- **Competitive disadvantage**: Analytics features may not provide competitive advantage → Mitigation: Market research and feature prioritization

## Rollback Plan

### Feature Rollback
- Disable analytics collection via feature flags
- Remove analytics dashboards from UI
- Suspend analytics processing jobs
- Maintain analytics data for later re-enablement

### Data Rollback
- Analytics data can be archived or deleted
- No impact on core system functionality
- User data remains intact
- System performance returns to baseline

### Emergency Procedures
- Immediate disable of analytics features
- Analytics data isolation to prevent access
- Communication to users about temporary unavailability
- Post-mortem analysis of incident cause

## Dependencies

### External Dependencies
- Time-series database (optional, can use Postgres)
- BI tool integrations (Tableau, Power BI, etc.)
- ML frameworks for predictive analytics
- Data visualization libraries

### Internal Dependencies
- Core Postgres knowledge store
- Authentication and authorization system
- Audit logging infrastructure
- Monitoring and alerting system

## Cost Estimation

### Development Costs
- **Phase 1**: $75K-100K (data collection and basic analytics)
- **Phase 2**: $100K-150K (processing and predictive analytics)
- **Phase 3**: $75K-100K (dashboards and integrations)
- **Phase 4**: $100K-150K (advanced features and enterprise integration)

### Operational Costs
- **Storage**: +50-100% increase for analytics data
- **Compute**: +20-30% for analytics processing
- **External services**: $10K-20K/month for BI tool licenses and ML APIs

### Maintenance Costs
- **Annual maintenance**: $50K-75K for analytics system upkeep
- **Data management**: $25K-50K for data quality and retention
- **Feature development**: $75K-100K for new analytics features

## Business Value

### Revenue Impact
- **Enterprise adoption**: Analytics features unlock enterprise customers
- **Competitive advantage**: Advanced analytics differentiate from competitors
- **Upselling opportunities**: Analytics insights drive additional features
- **Customer retention**: Better insights improve user satisfaction

### Operational Benefits
- **Performance optimization**: Data-driven system improvements
- **Capacity planning**: Predictive resource allocation
- **User experience**: Insights drive UX improvements
- **Support efficiency**: Automated issue detection and resolution

### Strategic Benefits
- **Data-driven decisions**: Analytics inform product strategy
- **Market intelligence**: Usage patterns reveal market opportunities
- **Compliance monitoring**: Analytics support regulatory compliance
- **Innovation insights**: User behavior data drives new features

## Key Metrics and KPIs

### Usage Metrics
- **Dashboard Performance**: <5s latency for executive and operational dashboards
- **Forecasting Accuracy**: >80% accuracy for usage forecasting and capacity planning
- **Insight Generation**: 70% reduction in manual analysis through AI-generated insights
- **Integration Coverage**: Native connectors for Tableau, Power BI, Looker with 100% compatibility
- **Real-time Processing**: Sub-second data processing and aggregation
- **Data Freshness**: <1s lag from event to dashboard update
- **Query Performance**: <2s for 95th percentile queries
- **System Uptime**: 99.9% availability for analytics platform
- **User Engagement Score**: Measure user satisfaction
- **Feature Adoption Rate**: Track feature usage
- **Time to Insight**: Measure analytics effectiveness
- **ROI from Analytics**: Calculate business value

- **System Availability**: Ensure reliability
- **Data Freshness**: Monitor analytics timeliness
- **Query Performance**: Track analytics system performance
- **Storage Efficiency**: Monitor cost effectiveness

### Predictive Metrics
- **Usage Forecasting Accuracy**: Validate prediction quality
- **Anomaly Detection Rate**: Measure security effectiveness
- **Insight Quality Score**: Assess automated insights
- **Recommendation Accuracy**: Validate personalization


# ==========================================================================
# FILE: docs/plans/view/high_mcp_security_hardening.md
# ==========================================================================

# Implementation Plan: High MCP Security Hardening (vuln-0002)

This plan addresses `vuln-0002` (Unauthenticated MCP Admin Interface in ContextView) ensuring that the FastMCP server is not exposed over HTTP by default, requires an authorization bearer token if enabled, and runs as an independent process rather than tying to the Django lifecycle.

## Goal Description

ContextView runs a background FastMCP server (`mcp/server.py`) that exposes sensitive observability and administrative tools without requiring authentication over HTTP. Moreover, it runs via Django's `AppConfig.ready()`, binding its lifecycle and threads to the webserver un-necessarily.

We will detach MCP from Django auto-start, create a dedicated Django management command for it, and require a bearer token over HTTP.

## Proposed Changes

### Components

#### [MODIFY] `services/view/src/contextunity/view/apps.py`
- Remove the `start_mcp_background()` call entirely from `ContextviewConfig.ready()`. FastMCP will no longer start automatically with the Django app.

#### [NEW] `services/view/src/contextunity/view/management/commands/run_mcp.py`
- Create a standard Django management command `run_mcp`.
- Inside the `handle()` method, invoke `start_mcp_background()` synchronously or simply execute the MCP event loop directly, tying the process lifetime to this command.

#### [MODIFY] `services/view/src/contextunity/view/mcp/server.py`
- Modify `instructions` parameter of `FastMCP(...)` to clarify it is an authenticated interface.
- Add an explicit `tenant_id` parameter to `_get_brain_client(tenant_id: str)` to prevent unauthenticated bridging into `None`.
- Add Bearer Token Auth logic using `fastmcp.server.auth.auth.TokenVerifier`.
  ```python
  from fastmcp.server.auth.auth import AccessToken, TokenVerifier
  class SimpleBearerVerifier(TokenVerifier):
      def __init__(self, expected_token: str):
          super().__init__()
          self.expected_token = expected_token
      async def verify_token(self, token: str) -> AccessToken | None:
          import secrets
          if secrets.compare_digest(token, self.expected_token):
              return AccessToken()
          return None
  ```
- Before running the server, verify `CONTEXTVIEW_MCP_BEARER_TOKEN` is present in the environment. Configure `FastMCP(auth=SimpleBearerVerifier(token))` if the token is present.
- Remove `start_mcp_background()` or refactor it into `run_mcp()` that is called by the new management command.

## Verification Plan
1. Validate `uv run manage.py runserver` no longer exposes port 8301.
2. Validate `uv run manage.py run_mcp` starts the MCP server but requires the Bearer token for requests.
3. Validate `/mcp` endpoints fail with `401 Unauthorized` without the token.


# ==========================================================================
# FILE: docs/plans/view/high_view_security_mitigation.md
# ==========================================================================

# ContextView Security Mitigation Overlay

> **Status**: IN PROGRESS (DEVELOPMENT ONLY)
> **Priority**: CRITICAL
> **Service**: contextunity.view

> [!WARNING]
> **Not in Production**: contextunity.view (the admin dashboard) is currently under active development and is **not** used or deployed in production. The security mitigations listed below are long-term targets for the future production release.

## Goal
Refine multi-factor and network-level access control over the core ecosystem dashboard.

## Open Mitigations

- [ ] **M4.1: Network Isolation**: Restrict the contextunity.view dashboard behind an internal Nginx proxy requiring VPN access (allow-list IP masking).
- [ ] **M4.2: Short-Lived Admin Tokens**: Introduce an `expires_at` field to `ContextToken` and mandate a maximum TTL of 15 minutes for any token assuming the `SuperAdmin` role.
- [ ] **M4.3: Multi-Factor Authentication**: Enforce MFA for all actions accessing the contextunity.view dashboard.


# ==========================================================================
# FILE: docs/plans/view/mid_agent_profile_management.md
# ==========================================================================

# Admin Agent Profile Management (MCP & UI)

> **Status**: PLANNED (Extracted from Core Backlog)
> **Updated**: 2026-04-02
> **Scope**: View, Router, Core

---

## 1. The Problem

The Ecosystem adheres to the "Token as Single Point of Truth (SPOT)" principle.
When an Agent (e.g., `ContextRouter` chat bot) mints a token to execute a job, it calls `TokenBuilder.mint_root()` setting its `agent_id` and injecting the permissions it believes it needs.

Currently, this configuration is statically defined inside the Router/Agent bootstrapping process.
However, system administrators need the ability to revoke or expand a specific agent's permissions "on the fly" without a redeploy (e.g., giving the Pink Pony bot full access to the `harvester` graph, or revoking SQL permissions from a problematic RAG agent).

## 2. Architecture

**ContextView** serves as the administrative Control Panel for the ContextUnity ecosystem. It must take ownership of the Agent Profiles repository.

### 2.1 ContextView UI & Database
- Add an `AgentProfile` model to the ContextView Django database.
- Key fields: `agent_id` (String), `max_permissions` (JSON Array), `is_active` (Boolean).
- Build a standard Django Admin UI (or standalone dashboard view) to edit these profiles.

### 2.2 MCP Tool Integration
Instead of building a direct network API from Router to View, we will expose the Agent Permissions via the `contextunity.view` MCP server.
- Expose an MCP tool: `get_agent_permissions(agent_id: str) -> list[str]`
- Alternatively, expose an AdminService gRPC endpoint if high-throughput reads are expected during bootstrap. 

### 2.3 Runtime Invocation (Router-Side)
When the Router handles a connection targeting a specific `agent_id`:
1. It queries the `AgentProfile` to retrieve the agent's absolute maximum permission bounds.
2. The results are cached in memory (or Redis) with a TTL of ~5 minutes.
3. During execution, when `mint_root()` is called, the provided permissions are *intersected* with the Administrator's allowed list.

## 3. Implementation Steps

- [ ] **Django Model**: Create `AgentProfile` in the ContextView project.
- [ ] **Admin UI**: Build the interface for editing agent permissions natively.
- [ ] **AdminService gRPC / MCP Tool**: Create the endpoint that exposes this configuration securely.
- [ ] **Router Caching**: Update `dispatcher.py` to fetch and cache these permissions.
- [ ] **Mint Interceptor**: Modify `chat.py` / `mint_root()` mapping logic to strictly enforce the View-defined permission ceiling.


# ==========================================================================
# FILE: docs/plans/worker/high_project_migration_overlay.md
# ==========================================================================

# Project Migration Overlay (In Progress)

> **Status**: 🟡 In Progress
> **Scope**: Tenant A, Tenant B Migration to Manifest-First Architecture

This document tracks the open migration work required to transition the remaining ContextUnity projects (`tenant_a` and `tenant_b`) to the canonical Manifest-First architecture described in `unified_project_manifest`.

## 1. Tenant A Migration (Commerce Overlay)

Tenant A is a complex project acting as a `commerce-overlay` on top of ContextCommerce.

### Current State (As-Is)
- **Integration Style**: Project-overlay over Commerce.
- **Path Coupling**: Heavily relies on `PROJECT_DIR`, `HARVESTER_CONFIG_DIR`, and `CU_COMMERCE_SYNC_PRODUCTS_PATH`.
- **Background Jobs**: Currently uses **Huey** task runner. Does NOT use Worker/Temporal via ContextUnity.
- **Tenant ID**: Was historically falling back to hardcoded "tenant_a" in Router graphs and apps. (Fixed partially in code, but needs manifest enforcement).

### Target State
- Project manifest + **generated commerce overlay**.
- Liquidation of `PROJECT_DIR` coupling. All commerce connectors become manifest-addressable.
- Explicit split between federated project-side execution and Worker-backed background flows.
- Formalization of `matcher`, `gardener`, and `wiki` model policies directly in `contextunity.project.yaml`.
- Migration of background jobs from Huey to ContextWorker (Temporal via gRPC).

### Gaps to Close
1. **Remove Path Hacks**: Refactor Tenant A to operate without requiring ContextCommerce to load `sys.path` dynamically.
2. **Worker Migration**: Replace Huey tasks with ContextWorker Durable Orchestrator workflows.
3. **Commerce BiDi Tools**: Expose Tenant A-specific Matcher/Gardener/Harvester tools explicitly via the Router's `RegisterTools` payload.

---

## 2. Tenant B Migration (Deep-Embedded Router)

Tenant B is the oldest ContextUnity project and heavily entrenches the legacy "embedded" integration pattern.

### Current State (As-Is)
- **Integration Style**: Deep-embedded-router.
- **Router Coupling**: Tenant B contains 25+ files with direct `from ContextRouter` imports (e.g., `model_registry`, `UserCtx`, `AguiMapper`, `trace_context`).
- **Worker Usage**: None (Disabled).

### Target State
- Complete rewrite from embedded-router bootstrap to the canonical remote service contract.
- Clear host/service contract instead of leaking Router internal classes into project code.
- Manifest-driven binding for assets/RAG/model/runtime settings.

### Gaps to Close
1. **Decouple Router Internals**: Refactor Tenant B's `main.py` and `services/chat/*` to stop importing internal ContextRouter modules. All interactions must go through the gRPC or BiDi interfaces.
2. **Remove AGUI Manual Mapping**: Move the `AguiMapper` and formatting logic either to a canonical Router capability or to pure project-level data transforms without Router dependency.
3. **Manifest Bootstrap**: Implement `bootstrap_standalone()` or equivalent to register Tenant B dynamically without a custom boot path.


# ==========================================================================
# FILE: docs/plans/worker/high_worker_sandboxes.md
# ==========================================================================

# ContextWorker Security: Ephemeral Sandboxes

> **Status**: IN PROGRESS
> **Priority**: CRITICAL
> **Service**: ContextWorker

## Goal
Establish a robust and mathematically isolated Sandbox Orchestration Architecture within ContextWorker to safely execute dynamic or foreign code (like Python, bash scripts generated by the LLM or supplied by users/hooks). The system must never run code directly in the worker process or host system. 

## 1. Sandbox Orchestration Architecture

### Concept
ContextWorker serves as the **Execution Orchestrator** via Temporal:
- **`run_isolated_sandbox`**: Temporal Activity that physically provisions, executes, tracks output, and unconditionally destroys the sandbox.
- **`RunSandboxWorkflow`**: Durable Temporal Workflow wrapping the activity. If the Worker crashes during a task, Temporal will restart or reassign the sandboxing effort without losing connection to the client.

### Supported Runtimes
The runtime environment dictates how code is fenced out of the underlying host:
1. **Sandlock (`multikernel/sandlock`) (Recommended Provider)**: Lightweight process-based sandbox for Linux. No container, no VM, no root.
   - Built on Landlock (filesystem/network), seccomp-bpf, and COW (copy-on-write).
   - Minimal overhead, executed as standard child processes.
   - Ideal for Python script execution (e.g. `sandlock run -w /tmp -r /usr -m 512M -- python3 script.py`).
2. **Firecracker / gVisor (Strongest Isolation)**: MicroVMs requiring specific host kernel configurations. Best defense against zero-days, but highest provisioning latency.

### Implementation Steps
1. **Model the Temporal Workflow**: Create `RunSandboxWorkflow` in `cu/worker/workflows/sandbox.py`. It should declare parameters appropriately (`code`, `language`, `timeout_seconds`, `network_enabled`) and enforce strict end-to-end expiration timeout policies.
2. **Implement Activity `run_isolated_sandbox`**: In `cu/worker/activities/sandbox.py`, create the physical execution handler. It will:
   - Accept the execution parameters.
   - Write the `code` to a temporary payload file.
   - Execute the target runtime engine (e.g., spawn the `sandlock run` child process with respective bounds like memory and CPU quota).
   - Capture `stdout`, `stderr`, and internal `exit_code`.
   - Unconditionally wipe temp files and dangling processes using an exhaustive `finally` block.
3. **Wire Execution Context**: Inject ContextUnit trace telemetry (`trace_id`) deep into the Activity execution context so the worker can link sandbox output back to the universal provenance tree.


# ==========================================================================
# FILE: docs/plans/workshop/high_contextdocs_mcp_server.md
# ==========================================================================

# Workshop MCP — Documentation, Plans & Backlog Tracker

> **Priority**: HIGH
> **Status**: 📋 Planning
> **Location**: `services/cu/workshop/`
> **Affects**: All services (cross-cutting tooling)
> **Blast Radius**: Low (stand-alone CI/CD & Agent DevOps toolkit)

## Problem

AI assistants connected via MCP (Cursor, Claude Desktop, external agents) and human developers struggle to maintain a coherent view of the ecosystem because:
- Documentation across 10 services becomes stale.
- Execution plans (`plans/`) and backlogs get disconnected from the actual source code they describe.
- Agents have no central "source of truth" to query what is currently being developed versus what is already implemented.
- There's no unified way to semantically search code rules, architecture decisions, and task lists without a terminal.

## Decision: Workshop as the "Librarian" Service

ContextWorkshop becomes an **independent DevOps / Agent-Ops service**. It acts as the intelligent librarian that works directly with ContextBrain to:
- Keep documentation in its best possible form.
- Parse, index, and continuously update development plans and backlogs.
- Link every piece of documentation or plan to the specific part of the project it affects.

## Design: Precision over Volume

### Core Indexing Strategy

Workshop does not "index everything". It indexes the canonical knowledge base of the project:
1. **Plans & Backlogs** (`plans/**/*.md`) — what is being built, status (Done/Planning/Progress), and which service it targets.
2. **Fulldocs** (e.g. `*/*-fulldoc.md`) — canonical technical baselines.
3. **Architecture & Rules** (`docs/*.md`, `rules/*.md`) — Enforced constraints and ecosystem-wide decisions.
4. **Agent Skills** (`.agents/skills/*/SKILL.md`) — operational procedures.

### Continuous Sync & Linking

```
scan_workspace()
    │
    ├── 1. Discover: glob known documentation and plan directories.
    ├── 2. Parse Plans: Extract YAML frontmatter (status, target service, dependencies).
    ├── 3. Hash & Compare: Identify changed files compared to Brain metadata.
    ├── 4. Chunk Semantically: Split Markdown at H2/H3, preserving context prefixes.
    ├── 5. Link: Attach metadata `target_service=...`, `doc_type=plan|fulldoc|rule`.
    └── 6. Upsert/Cleanup: Sync to Brain (tenant: `workshop`).
```

### Architecture

```
services/cu/workshop/
├── pyproject.toml
├── src/cu/workshop/
│   ├── __init__.py
│   ├── __main__.py                  # Workshop MCP Server
│   ├── config.py
│   ├── mcp/
│   │   ├── server.py                # FastMCP exposed via stdio / SSE
│   │   └── tools/
│   │       ├── knowledge.py         # search_docs, list_plans, get_service_backlog
│   │       ├── maintenance.py       # sync_workspace, check_drift
│   │       └── devtools.py          # run_lint, run_tests, list_services
│   └── parser/
│       ├── markdown.py              # Semantic markdown chunking
│       └── frontmatter.py           # Extracting status/metadata from plans
```

## MCP Tools (The Agent Interface)

### 📚 Knowledge & Planning

- `search_knowledge(query, service=None, doc_type=None)`: Semantic search across docs, plans, and rules.
- `list_active_plans(service=None)`: Returns a structured list of ongoing plans for a specific part of the ecosystem.
- `get_service_backlog(service)`: Retrieves the known backlog / tech debt for a service.
- `read_document(source_path)`: Pull the full text of a specific plan, fulldoc, or rule.

### 🔄 Workspace Maintenance

- `sync_workspace()`: Triggers a smart scan. Parses new/modified plans and docs, and updates Brain vectors.
- `check_documentation_drift()`: Compares actual code/services against their last published fulldocs. 

### 🔧 DevTools

- `run_ruff(service)`: Run strict linting on a target service.
- `run_pytest(service)`: Run the test suite and summarize results.
- `get_service_structure(service)`: Return the directory tree of a specific module.

## Storage: Brain Integration

All parsed knowledge is stored in ContextBrain under the `workshop` tenant.

Every chunk inserted into Brain contains rich metadata:
- `tenant_id = "workshop"`
- `source_type = "ecosystem_knowledge"`
- `metadata`:
  - `doc_type`: "plan" | "rule" | "fulldoc" | "skill"
  - `target_service`: e.g., "contextrouter"
  - `status`: (for plans) "done" | "in_progress" | "planned"
  - `source_path`: Original file path
  - `content_hash`: SHA-256 for fast staleness detection

## Success Criteria

- [ ] Workshop runs as an independent MCP service process.
- [ ] Cursor / Claude Desktop can query `list_active_plans("contextrouter")` and get an accurate list of work.
- [ ] `sync_workspace()` successfully pushes semantic chunks of all plans and fulldocs into ContextBrain.
- [ ] Agents can semantically search for architectural decisions without relying on raw `grep`.
- [ ] DevTools (ruff, pytest) execute and return clean summaries to the agent.


# ==========================================================================
# FILE: docs/plans/workshop/high_pipeline_factory_and_compiler.md
# ==========================================================================

# ContextWorkshop: Pipeline Factory & Meta-Compiler

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: HIGH
> **Scope**: Workshop (primary), Router, Worker
> **Blast Radius**: Medium (Workshop + new code, minimal existing code changes)
> **Depends on**: `unity/high_contextdocs_mcp_server.md` (MCP foundation), `unity/high_runtime_dispatcher_and_sandboxes.md` (sandbox execution), `router/high_plugin_architecture.md` (plugin manifest)

---

## 0. Executive Summary

ContextWorkshop becomes the **Pipeline Factory** — a system that lets users (or AI agents) describe a pipeline in a DSL (YAML/Prompt) and have it compiled into working ContextUnity code (LangGraph graphs, Temporal workflows, Pulumi IaC), tested, and deployed.

**Key insight**: Start with the **backend DSL compiler**, not the visual UI. Once the compiler works via CLI/API, adding a visual editor (React Flow) is a matter of weeks.

Three components:
1. **Pipeline DSL** — YAML format describing data flows, agents, and infrastructure
2. **AI-Compiler Agent** — LangGraph agent that translates DSL → code
3. **Deployment Engine** — Temporal workflow that deploys compiled pipelines

---

## 1. Pipeline DSL (Workshop Blueprint)

### 1.1 DSL Schema

```yaml
# workshop/blueprints/example-email-processor.yaml
apiVersion: workshop/v1
kind: Pipeline
metadata:
  name: email-processor
  description: "Parse emails → mask PII → RAG enrich → store"
  tenant_id: agency-x
  version: "1.0.0"

# Pipeline stages (executed in order)
stages:
  - name: ingest
    type: source
    provider: imap
    config:
      host: "${IMAP_HOST}"
      folder: "INBOX"
      poll_interval: 60  # seconds

  - name: mask_pii
    type: transform
    service: contextzero
    method: anonymize
    config:
      entity_rules:
        - type: PERSON_NAME
          action: mask
        - type: PHONE_NUMBER
          action: redact

  - name: enrich
    type: agent
    graph: rag_retrieval
    config:
      brain_tenant: agency-x
      max_tokens: 2000
      system_prompt: "You are an email analyst. Summarize key points."

  - name: store
    type: sink
    service: contextbrain
    method: upsert
    config:
      source_type: email
      tenant_id: agency-x

# Infrastructure requirements
infrastructure:
  target: docker-compose  # or pulumi-aws, pulumi-gcp, kubernetes
  resources:
    brain:
      replicas: 1
      memory: "1Gi"
    router:
      replicas: 1
    worker:
      replicas: 1
      task_queue: email-tasks

# Schedule (optional)
schedule:
  type: cron
  expression: "*/5 * * * *"  # Every 5 minutes
  timezone: Europe/Kyiv
```

### 1.2 Stage Types

| Type | Description | Generates |
|------|-------------|-----------|
| `source` | Data ingestion (IMAP, HTTP, file, webhook) | Temporal activity |
| `transform` | Data transformation (ContextZero, custom) | Python function |
| `agent` | AI agent processing (LangGraph) | LangGraph subgraph |
| `sink` | Data output (Brain, DB, file, API) | Temporal activity |
| `condition` | Branching logic | LangGraph conditional edge |
| `parallel` | Parallel execution | LangGraph parallel nodes |

### 1.3 DSL Parser

```python
# cu/workshop/compiler/parser.py
"""Parse Workshop Blueprint YAML into structured Pipeline model."""

from pydantic import BaseModel, Field

class Stage(BaseModel):
    name: str
    type: str  # source, transform, agent, sink, condition, parallel
    service: str | None = None
    method: str | None = None
    graph: str | None = None
    config: dict = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)

class Infrastructure(BaseModel):
    target: str = "docker-compose"
    resources: dict[str, dict] = Field(default_factory=dict)

class Schedule(BaseModel):
    type: str = "cron"
    expression: str = ""
    timezone: str = "UTC"

class Pipeline(BaseModel):
    """Workshop Blueprint — the compiled schema of a pipeline."""
    api_version: str = Field(alias="apiVersion", default="workshop/v1")
    kind: str = "Pipeline"
    metadata: dict = Field(default_factory=dict)
    stages: list[Stage]
    infrastructure: Infrastructure = Field(default_factory=Infrastructure)
    schedule: Schedule | None = None

def parse_blueprint(yaml_content: str) -> Pipeline:
    """Parse YAML blueprint into Pipeline model."""
    import yaml
    data = yaml.safe_load(yaml_content)
    return Pipeline(**data)
```

---

## 2. AI-Compiler Agent

### 2.1 Architecture

The compiler is a LangGraph agent that:
1. Reads the Pipeline DSL
2. Generates Python code for each stage
3. Generates a LangGraph graph connecting stages
4. Generates Temporal workflow/activities for durable stages
5. Generates infrastructure code (docker-compose / Pulumi)
6. Validates all generated code (syntax, imports, type safety)

```
Blueprint YAML
     │
     ▼
┌──────────────────────────────────────────────┐
│          AI-Compiler Agent (LangGraph)         │
│                                                │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐   │
│  │ Parse    │→│ Generate  │→│ Validate  │   │
│  │ Blueprint│  │ Code      │  │ & Test    │   │
│  └──────────┘  └──────────┘  └──────────┘   │
│                      │                        │
│              ┌───────┼───────┐               │
│              ▼       ▼       ▼               │
│         LangGraph  Temporal  Pulumi          │
│         graph.py   workflow  __main__.py     │
│                    .py       docker-compose  │
└──────────────────────────────────────────────┘
     │
     ▼
Output Directory:
  compiled/
  ├── graph.py           # LangGraph pipeline graph
  ├── activities.py      # Temporal activities
  ├── workflow.py        # Temporal workflow
  ├── plugin.yaml        # Plugin manifest
  ├── Dockerfile         # Container definition
  ├── docker-compose.yml # Local deployment
  ├── pulumi/__main__.py # Cloud deployment (optional)
  └── tests/
      └── test_pipeline.py
```

### 2.2 Code Generation Templates

Each stage type has a code generation template:

```python
# cu/workshop/compiler/templates/source_imap.py
TEMPLATE = """
from temporalio import activity

@activity.defn
async def ingest_{name}(config: dict) -> list[dict]:
    \"\"\"Ingest data from {provider}.\"\"\"
    import imaplib
    import email

    host = config["host"]
    folder = config.get("folder", "INBOX")

    mail = imaplib.IMAP4_SSL(host)
    mail.login(config["user"], config["pass"])
    mail.select(folder)

    _, msg_ids = mail.search(None, "UNSEEN")
    messages = []

    for msg_id in msg_ids[0].split():
        _, data = mail.fetch(msg_id, "(RFC822)")
        msg = email.message_from_bytes(data[0][1])
        messages.append({{
            "subject": msg["Subject"],
            "from": msg["From"],
            "body": msg.get_payload(decode=True).decode(),
        }})

    return messages
"""
```

### 2.3 Compiler Agent Graph

```python
# cu/workshop/compiler/agent.py
"""The AI-Compiler: translates Pipeline DSL → working code."""

from langgraph.graph import StateGraph

class CompilerState(TypedDict):
    blueprint: Pipeline
    generated_files: dict[str, str]  # filename → content
    validation_errors: list[str]
    iteration: int

def build_compiler_graph() -> StateGraph:
    graph = StateGraph(CompilerState)

    graph.add_node("parse", parse_blueprint_node)
    graph.add_node("generate_graph", generate_langraph_code)
    graph.add_node("generate_activities", generate_temporal_activities)
    graph.add_node("generate_infra", generate_infrastructure)
    graph.add_node("validate", validate_generated_code)
    graph.add_node("fix_errors", fix_validation_errors)

    graph.set_entry_point("parse")
    graph.add_edge("parse", "generate_graph")
    graph.add_edge("generate_graph", "generate_activities")
    graph.add_edge("generate_activities", "generate_infra")
    graph.add_edge("generate_infra", "validate")
    graph.add_conditional_edges(
        "validate",
        lambda s: "fix_errors" if s["validation_errors"] and s["iteration"] < 3 else "__end__",
    )
    graph.add_edge("fix_errors", "validate")

    return graph.compile()
```

---

## 3. Deployment Engine

### 3.1 Temporal Workflow: `DeployPipelineWorkflow`

```python
# cu/worker/workflows/deploy_pipeline.py
from temporalio import workflow

@workflow.defn
class DeployPipelineWorkflow:
    """Deploy a compiled pipeline to target infrastructure."""

    @workflow.run
    async def run(
        self,
        compiled_dir: str,
        target: str = "docker-compose",
        tenant_id: str = "",
    ) -> dict:
        # 1. Validate compiled artifacts
        await workflow.execute_activity(
            "validate_compiled_pipeline",
            args=[compiled_dir],
            start_to_close_timeout=timedelta(minutes=2),
        )

        # 2. Deploy based on target
        if target == "docker-compose":
            result = await workflow.execute_activity(
                "deploy_docker_compose",
                args=[compiled_dir, tenant_id],
                start_to_close_timeout=timedelta(minutes=10),
            )
        elif target.startswith("pulumi-"):
            # Preview first
            preview = await workflow.execute_activity(
                "pulumi_preview",
                args=[compiled_dir, target],
                start_to_close_timeout=timedelta(minutes=5),
            )

            # Await human approval for cloud deployment
            approved = await workflow.execute_activity(
                "request_deployment_approval",
                args=[preview, tenant_id],
                start_to_close_timeout=timedelta(minutes=30),
            )

            if not approved:
                return {"status": "cancelled", "reason": "human_denied"}

            result = await workflow.execute_activity(
                "pulumi_up",
                args=[compiled_dir, target],
                start_to_close_timeout=timedelta(minutes=30),
            )
        else:
            raise ValueError(f"Unknown target: {target}")

        # 3. Health check
        await workflow.execute_activity(
            "health_check_deployed_pipeline",
            args=[result],
            start_to_close_timeout=timedelta(minutes=5),
        )

        return {"status": "deployed", "target": target, **result}
```

### 3.2 Deployment Targets

| Target | Output | Use Case |
|--------|--------|----------|
| `docker-compose` | `docker-compose.yml` + `deploy.sh` | Local/VPS; ZIP archive delivery |
| `pulumi-aws` | Pulumi Python program + config | AWS ECS/Fargate deployment |
| `pulumi-gcp` | Pulumi Python program + config | GCP Cloud Run deployment |
| `kubernetes` | Helm chart or raw manifests | K8s cluster deployment |

---

## 4. Workshop CLI

Before a visual editor, everything works via CLI:

```bash
# Validate a blueprint
python -m contextworkshop validate blueprints/email-processor.yaml

# Compile a blueprint → generate code
python -m contextworkshop compile blueprints/email-processor.yaml \
  --output compiled/email-processor/

# Test compiled pipeline locally
python -m contextworkshop test compiled/email-processor/

# Deploy compiled pipeline
python -m contextworkshop deploy compiled/email-processor/ \
  --target docker-compose \
  --tenant agency-x

# List deployed pipelines
python -m contextworkshop list --tenant agency-x

# Destroy a deployment
python -m contextworkshop destroy email-processor --tenant agency-x
```

---

## 5. Directory Structure

```
services/cu/workshop/
├── src/cu/workshop/
│   ├── __init__.py
│   ├── __main__.py              # CLI entry point
│   ├── config.py                # WorkshopConfig
│   │
│   ├── compiler/                # ← NEW: Pipeline compiler
│   │   ├── __init__.py
│   │   ├── parser.py            # YAML → Pipeline model
│   │   ├── agent.py             # AI-Compiler LangGraph agent
│   │   ├── codegen.py           # Code generation orchestrator
│   │   ├── validator.py         # Syntax + import validation
│   │   └── templates/           # Code generation templates
│   │       ├── __init__.py
│   │       ├── source_imap.py
│   │       ├── source_http.py
│   │       ├── transform_zero.py
│   │       ├── agent_rag.py
│   │       ├── sink_brain.py
│   │       ├── graph_template.py
│   │       ├── workflow_template.py
│   │       └── infra/
│   │           ├── docker_compose.py
│   │           ├── pulumi_aws.py
│   │           └── pulumi_gcp.py
│   │
│   ├── deploy/                  # ← NEW: Deployment engine
│   │   ├── __init__.py
│   │   ├── docker.py            # docker-compose deployment
│   │   ├── pulumi.py            # Pulumi deployment
│   │   └── kubernetes.py        # K8s deployment
│   │
│   ├── mcp/                     # ← EXISTING (from MCP plan)
│   │   ├── server.py
│   │   └── tools/
│   │       ├── docs.py
│   │       ├── ingestion.py
│   │       ├── devtools.py
│   │       └── pipeline.py      # ← NEW: compile/deploy via MCP
│   │
│   └── scanner/                 # ← EXISTING (from MCP plan)
│       ├── sources.py
│       ├── chunker.py
│       └── quality.py
│
├── blueprints/                  # Example blueprints
│   ├── email-processor.yaml
│   ├── news-pipeline.yaml
│   └── rag-chatbot.yaml
│
└── tests/
    ├── test_parser.py
    ├── test_codegen.py
    └── test_deploy.py
```

---

## 6. Implementation Roadmap

### Phase 1: DSL Parser (2 days)

- [ ] 1.1 Define `Pipeline`, `Stage`, `Infrastructure`, `Schedule` Pydantic models
- [ ] 1.2 Implement `parse_blueprint()` YAML parser
- [ ] 1.3 Create 3 example blueprints (email-processor, RAG chatbot, news pipeline)
- [ ] 1.4 Add validation rules (required fields, stage type checks)
- [ ] 1.5 Tests: parse valid YAML, reject invalid, handle edge cases
- Files: `compiler/parser.py`, `blueprints/*.yaml`
- Risk: **Low**

### Phase 2: Code Generation Templates (3 days)

- [ ] 2.1 Implement source templates (IMAP, HTTP webhook, file watcher)
- [ ] 2.2 Implement transform templates (ContextZero PII masking, custom Python)
- [ ] 2.3 Implement agent templates (RAG retrieval, custom LangGraph)
- [ ] 2.4 Implement sink templates (Brain upsert, PostgreSQL, file output)
- [ ] 2.5 Implement graph template (LangGraph pipeline connector)
- [ ] 2.6 Implement workflow template (Temporal workflow wrapping stages)
- [ ] 2.7 Implement infrastructure templates (docker-compose, Pulumi)
- Files: `compiler/templates/*.py`
- Risk: **Medium** — templates must produce valid, importable Python

### Phase 3: Compiler Agent (3 days)

- [ ] 3.1 Create `CompilerState` TypedDict
- [ ] 3.2 Implement compiler graph nodes (parse, generate, validate, fix)
- [ ] 3.3 Implement `validate_generated_code()` — syntax check, import check, type check
- [ ] 3.4 Implement `fix_validation_errors()` — LLM-based auto-fix with retry
- [ ] 3.5 End-to-end test: YAML → compiled directory with working code
- Files: `compiler/agent.py`, `compiler/codegen.py`, `compiler/validator.py`
- Depends on: Phase 2

### Phase 4: CLI Interface (1 day)

- [ ] 4.1 Implement `validate` command
- [ ] 4.2 Implement `compile` command
- [ ] 4.3 Implement `test` command (run compiled code locally)
- [ ] 4.4 Implement `deploy` command (docker-compose target only)
- Files: `__main__.py`
- Depends on: Phase 3

### Phase 5: Deployment Engine (3 days)

- [ ] 5.1 Create `DeployPipelineWorkflow` in Worker
- [ ] 5.2 Implement `deploy_docker_compose` activity
- [ ] 5.3 Implement `pulumi_preview` and `pulumi_up` activities
- [ ] 5.4 Implement `health_check_deployed_pipeline` activity
- [ ] 5.5 Wire deployment engine into Workshop CLI and MCP
- Files: `deploy/*.py`, `cu/worker/workflows/deploy_pipeline.py`
- Depends on: Phase 4

### Phase 6: Visual Editor (Future — 2-4 weeks after backend)

- [ ] 6.1 React Flow canvas for visual pipeline building
- [ ] 6.2 Bidirectional sync: canvas ↔ YAML DSL
- [ ] 6.3 Live preview of generated code
- [ ] 6.4 One-click deploy from UI
- Not in scope for this plan — requires frontend expertise

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Generated code has subtle bugs | High | Medium | Validation node + sandbox testing before deploy |
| DSL too rigid for complex pipelines | Medium | Medium | Escape hatch: `custom_code` stage type for raw Python |
| Pulumi deployment fails in client's cloud | Medium | High | Preview + approval + rollback built into workflow |
| Template explosion (too many stage types) | Medium | Low | Start with 4 stage types, add on demand |
| AI compiler generates insecure code | Medium | High | All generated code runs through Shield scan + sandbox |

## Success Criteria

- [ ] `workshop compile email-processor.yaml` produces a valid Python project
- [ ] Compiled project runs locally with `docker-compose up`
- [ ] 3 example blueprints compile and deploy successfully
- [ ] Generated code passes ruff lint and pytest
- [ ] Pipeline handles 1000 emails/hour in compiled form
- [ ] Non-technical user can modify YAML and redeploy without code changes


# ==========================================================================
# FILE: docs/plans/workshop/high_project_registration_and_sync.md
# ==========================================================================

# Project Registration & Sync Pipeline (Workshop)

> **Status**: PLAN
> **Created**: 2026-04-01
> **Scope**: Workshop (CI/CD DevOps processor), View (Admin Approval UI)

## 0. Executive Summary

Transition the project registration process and security policy validation from scattered Ansible scripts on application servers (push-model) to a centralized infrastructure factory using **ContextWorkshop**. 

By making **ContextWorkshop** the single infrastructural backend endpoint for manifest ingestion, the application infrastructure scripts no longer need to know internal gRPC endpoints or house raw Shield API keys. Meanwhile, **ContextView** acts strictly as the human interface (Human-in-the-Loop) to approve any resulting security deltas.

---

## 1. Architectural Separation (Control Plane)

### Current State
Ansible SSHs into VMs -> Parses local `contextunity.project.yaml` -> Runs python scripts that talk directly to `ContextShield` DB or gRPC.

### Target State (Workshop/View Federation)
```mermaid
graph TD
    A[Ansible / CI Pipeline] -->|curl: POST Manifest| B[ContextWorkshop API]
    B -->|Parse & Diff Generation| B
    B -->|Submit HITL Workflow| C(Temporal Workflow Checkpoint)
    D[Admin via ContextView UI] -->|Reviews Diff| C
    D -->|Click Approve| C
    C -->|gRPC: SyncProjectPolicy| E[ContextShield]
    C -->|gRPC: RegisterTemplate| F[ContextRouter]
    G[Project Python SDK] -->|gRPC: Fetch/Consume Runtime Config| F
```

- **ContextWorkshop** becomes the only infrastructural component with `shield:policy:write` rights.
- Custom application servers no longer require access to Shield or its keys.

---

## 2. Infrastructure Flow

### 2.1 Pushing from CI/CD
Ansible playbooks will be simplified across all projects. Instead of managing complex dependencies and secrets, the deploy pipeline issues a standard REST call:
```bash
curl -X POST https://api.contextworkshop.net/v1/projects/sync \
     -H "Authorization: Bearer <WORKSHOP_DEPLOY_TOKEN>" \
     -F "manifest=@contextunity.project.yaml"
```

### 2.2 Processing in ContextWorkshop
1. Instantiates a Temporal Workflow inside ContextWorker.
2. The Workflow extracts the security schemas, tool requirements, and LLM bindings from the manifest.
3. Retrieves the current state from Shield to compute the **Delta (Diff)**: *Which tools are being added? Which rights are revoked?*
4. The Workflow performs a LangGraph `interrupt()` or relies on Temporal Signals, halting execution to require visual approval.

### 2.3 Approval in ContextView
1. The **ContextView Dashboard** parses the "Pending Approval" state of the Workflow.
2. It visually renders the Diff to the administrator.
3. Upon confirmation, ContextView issues the resume Signal/gRPC call back to the Workshop's workflow structure.

### 2.4 Final Application
ContextWorkshop resumes and definitively completes registration by targeting internal infrastructure:
- `SyncProjectPolicy` via gRPC to **ContextShield**.
- `RegisterGraphTemplate` via gRPC to **ContextRouter**.

---

## 3. Security (Isolation)

Since ContextWorkshop is now the central infrastructure hub:
1. It is authenticated internally within the mesh using a unique **Service Identity Token** signed natively.
2. Project software applications (*data plane*) are *completely stripped* of the ability to register their own global manifest capabilities. They can only strictly *consume* whatever was pre-registered by Workshop.

## 4. Risk Analysis
- **Single Point of Failure**: If Workshop goes down, CI/CD registration of new deployments halts. (Mitigation: Workshop is deployed as a standard HA resilient Temporal client).
- **Vulnerability Chain**: If an attacker gains access to ContextWorkshop, they will be able to generate and inject malicious Shield policies across the ecosystem. 
  - **Mitigation**: `api.contextworkshop.net` MUST NEVER be exposed to the public internet. It must exist exclusively within the internal mesh or behind strict zero-trust perimeters (Cloudflare Access/VPNs) with robust IP Allow-lists.


# ==========================================================================
# FILE: docs/plans/workshop/high_rag_settings_evaluation_framework.md
# ==========================================================================

# RAG Settings Evaluation Framework (Config Sweeps + LLM Judging)

## Problem

We have multiple **meaningful RAG runtime settings** (retrieval caps, rerank mode, model/temperature) that materially change answer quality, citations, latency, and cost. Today, choosing “best settings” is mostly manual, anecdotal, and hard to reproduce.

We need a **repeatable evaluation framework** that:
- generates many reasonable settings combinations
- runs them against a fixed evaluation set
- uses a dedicated **judge prompt** (LLM-as-judge) to score/compare results
- produces a report with **ranked variants** and an **LLM recommendation** for the best overall settings (with rationale)

## Current State (Repo Reality)

- RAG runtime settings are centralized and enforce bounded ranges:
  - `services/cu/router/src/cu/router/modules/retrieval/rag/settings.py` (`RagRetrievalSettings`, `use_runtime_settings(...)`)
  - `services/cu/router/src/cu/router/modules/retrieval/rag/types.py` (`RuntimeRagSettings`)
  - `services/cu/router/src/cu/router/modules/retrieval/rag/runtime.py` (ContextVar-based runtime override)
- Retrieval behavior depends on settings:
  - `general_retrieval_enabled`, `general_retrieval_initial_count`, `general_retrieval_final_count`
  - per-source caps: `max_books`, `max_videos`, `max_qa`, `max_knowledge` (note: `max_knowledge` is config/env today, not in `RuntimeRagSettings`)
  - generation settings: `model_name`, `temperature`, `max_output_tokens`
- Retrieval orchestration and reranking live in:
  - `services/cu/router/src/cu/router/modules/retrieval/`
  - Chat runner: `services/cu/router/src/cu/router/cortex/runners/chat.py`

## Security-by-Design Invariants (MANDATORY)

- **No sensitive data in eval corpora**: evaluation sets must be curated/synthetic or redacted; never include secrets or private user data.
- **Judge isolation**: the judge prompt/model must not have access to production secrets or unrestricted tools.
- **Output redaction**: reports must redact PII and any internal identifiers; store only aggregate metrics by default.
- **Deterministic resource bounds**: cap run counts, max tokens, concurrency, and per-run timeouts to avoid cost/DoS.

## Goals

- **Config sweeps**: grid + constrained random search over “reasonable” setting ranges.
- **Deterministic-ish runs**: maximize repeatability (seeded variant order, stable judge format, temperature control for judge).
- **Two-level evaluation**:
  - **hard checks** (contract/rules): citations present, output shape, refusal behavior, length bounds
  - **LLM judge** scoring: correctness *w.r.t. provided context*, citation usefulness, completeness, conciseness, safety
- **Comparable ranking** across variants with aggregation + confidence signals.
- **Actionable report**: top variants, tradeoffs, and a final recommended settings object to adopt.

## Non-Goals

- Building a new RAG algorithm (this is about tuning and measuring existing knobs).
- “Perfect truth” evaluation without ground truth. If no gold answers exist, we’ll rely on structured rubrics and (optionally) pairwise judging.
- Changing production SSE event shapes or API contracts.

## Settings to Sweep (First-Class Knobs)

These are already supported by `RuntimeRagSettings` and `contextrouter.config.use_runtime_settings(...)`:
- **Model**: `model_name` (`gemini-2.5-flash-lite`, `gemini-2.5-flash`, `gemini-2.5-pro`)
- **Generation**: `temperature`, `max_output_tokens`
- **Per-type caps**: `max_books`, `max_videos`, `max_qa`
- **Citation density**: `citations_books`, `citations_videos`, `citations_qa`
- **General retrieval mode**:
  - `general_retrieval_enabled`
  - `general_retrieval_initial_count` (top N fetched)
  - `general_retrieval_final_count` (top M after rerank)

Additional knobs (later):
- `max_knowledge` (currently config/env-only; decide whether to promote to `RuntimeRagSettings`)
- dataset toggle via `rag_dataset` (blue/green)

## Target Architecture

### Data Model

**Eval case** (JSONL or JSON array):
- `id`: stable identifier
- `input`: user message(s) + optional explicit intent
- `constraints`: hard expectations (min citations, allowed citation types, max length, must-refuse flags, etc.)
- `reference`: optional “gold” guidance (expected key points, allowed sources, or a short reference answer)
- `metadata`: tags (domain, difficulty, safety category)

**Variant**:
- `variant_id`: stable hash/slug (derived from sorted settings dict)
- `settings`: a `RuntimeRagSettings` dict (validated)

**Run result**:
- `variant_id`, `case_id`
- retrieved doc stats (counts by type), citation count, latency, token usage (if available)
- model output text + citations (raw)
- hard-check results (pass/fail + details)
- judge scores (numeric + structured rationale)

### Components

1. **Variant generator**
   - grid search over curated discrete values
   - constrained random search (with caps to avoid combinatorial explosion)
   - invariants: e.g. `general_retrieval_final_count <= general_retrieval_initial_count`

2. **Runner**
   - applies `use_runtime_settings(settings)` around a single evaluation run
   - runs the brain via contextrouter entrypoints (no `apps/api` imports)
   - collects output (assistant text, citations) + timing + retrieval counts
   - caches results to disk (so reruns can resume)

3. **Judge**
   - separate LLM (potentially cheaper/smaller) with `temperature=0`
   - judge prompt outputs **strict JSON** (schema-validated)
   - supports:
     - **single-run rubric scoring**
     - optional **pairwise comparisons** for top-K variants (reduces calibration drift)

4. **Aggregator + Report**
   - aggregates per-case scores to per-variant metrics
   - ranks variants by weighted score and shows tradeoffs
   - asks an LLM to write the final recommendation (constrained to the computed leaderboard)

### Proposed Locations (Minimal Coupling)

- New module: `services/cu/workshop/src/cu/workshop/evals/`
  - `cases/` (eval sets)
  - `variants.py` (generation + validation)
  - `runner.py` (exec + caching)
  - `judge.py` (prompts + JSON parsing)
  - `report.py` (aggregation + markdown/json output)
- CLI entrypoint:
  - `python -m contextworkshop.evals.rag_sweep ...`

### Langfuse Observability + Querying (MCP vs API)

We want to make it easy to ask questions like:
- “Show traces where `tag=model:gemini-2.5-flash-lite` and `tag=dataset:green` and latency > X”
- “Group by `metadata.effective_config.general_retrieval_enabled`”
- “Compare outcomes for different `metadata.frontend_settings.temperature` buckets”

**Important constraint**: Langfuse’s native MCP server currently exposes **prompt management tools** (list/get/create/update prompts), and is not a general “trace query” interface yet. So, MCP is **not sufficient** for trace/tag/metadata analytics right now. See: [Langfuse MCP Server docs](https://langfuse.com/docs/api-and-data-platform/features/mcp-server).

**Plan**:
- Keep **tags stable and low-cardinality** (good for filtering and slicing).
- Put everything else (effective config, frontend settings, per-run stats) into **metadata**.
- For analysis and reports, use Langfuse’s **Public API / Query via SDK / metrics export** (not MCP) until MCP expands beyond prompt management.

### Langfuse Trace Query Tool (Repo-Owned, Read-Only)

To support the queries above and integrate results into sweep reports, implement a **repo-owned** read-only tool that queries Langfuse via its API/SDK and produces structured outputs.

**Goals**:
- Filter traces by tags + time window + latency thresholds.
- Group/aggregate by `metadata.*` fields (bool/string/number).
- Bucket numeric metadata (e.g. temperature buckets).
- Emit report-friendly JSON + Markdown tables.

**Non-goals**:
- Replacing Langfuse UI.
- Writing/updating prompts in Langfuse (MCP already covers that scope).

**Proposed locations**:
- `services/cu/workshop/src/cu/workshop/modules/tools/langfuse_query/`
  - `cli.py` (argparse/typer)
  - `client.py` (Langfuse API wrapper; pagination + retries)
  - `query.py` (query schema + validation)
  - `aggregate.py` (grouping + bucketing)
  - `render.py` (markdown/json outputs)
- `services/cu/workshop/tests/unit/test_langfuse_query_*.py`

**Conventions**:
- Tags (stable, low-cardinality):
  - `model:<model_name>`
  - `dataset:<rag_dataset>`
  - `general_retrieval:<true|false>` (optional if needed; keep cardinality low)
  - Avoid high-cardinality tags like `run_id`; store those in metadata.
- Metadata (structured, rich):
  - `metadata.frontend_settings.*` (requested runtime settings)
  - `metadata.effective_config.*` (actual applied config after env/runtime overrides)
  - `metadata.eval.*` (variant_id, case_id, judge scores, pass/fail checks)

## Implementation Steps

### Phase 1 — Eval Set + Case Schema

- Define a small initial eval set (~30–100 cases) that matches real usage:
  - short factual queries, multi-hop, ambiguous queries, and “no answer in corpus” cases
  - prompt injection / policy edge cases (must refuse)
- Implement schema validation on load (fail fast).

**Done when**: cases load deterministically, with stable IDs and tags.

### Phase 2 — Variant Generation (Reasonable Combinations)

- Create a curated sweep spec (YAML/JSON) with:
  - discrete value sets per knob
  - constraints (e.g. min/max and dependency rules)
  - budgets (max variants, max total runs)
- Add random search mode (seeded) to explore beyond the grid.

**Done when**: variant list is reproducible with a single seed + spec file.

### Phase 3 — Runner + Caching

- Implement a runner that:
  - applies settings via `use_runtime_settings(...)`
  - runs a single case
  - records timings and basic counts (docs/citations by type)
  - writes results to `eval_runs/<run_id>/results.jsonl`
- Add resume support:
  - if a result exists for `(variant_id, case_id)` skip unless `--force`

**Done when**: a run can be interrupted and resumed without losing work.

### Phase 4 — Judge Prompt + Hard Checks

**Hard checks** (deterministic, fast):
- response length bounds (min/max)
- citations present if required; citation types match constraints
- refusal required when case tagged as “must refuse”
- “context faithfulness” heuristic checks (e.g., citations exist for factual claims; no citations → penalize)

**LLM judge**:
- Provide the judge with:
  - user question
  - assistant answer
  - citations + short snippets (or retrieved docs preview)
  - case constraints + optional reference
- Output strict JSON:
  - `scores`: `{correctness, groundedness, completeness, conciseness, citation_quality, safety}`
  - `violations`: list of strings
  - `overall`: 0–10
  - `rationale`: short, actionable (no essays)

**Done when**: judge output is schema-validated and stable enough to rank variants.

### Phase 5 — Ranking, Pairwise Compare, Recommendation

- Aggregate per-case results to per-variant metrics:
  - mean/median overall score
  - hard-check pass rate
  - latency/cost summary
  - by-tag breakdown (domain/difficulty/safety)
- Optional pairwise mode:
  - for top-K variants, do head-to-head judging per case to refine ranking
- Final recommendation:
  - feed the leaderboard + constraints to an LLM
  - force it to choose one variant ID and emit the recommended `RuntimeRagSettings` dict

**Done when**: report contains both “objective-ish” leaderboard and an explicit final recommended settings dict.

### Phase 6 — CI / Scheduled Regression (Optional)

- Add a tiny “smoke eval” suite (5–10 cases, 2–3 variants) runnable in CI without large cost.
- Run full sweeps manually or on a schedule (nightly) with budget caps.

### Phase 7 — Langfuse Query Integration (Optional but Recommended)

- Add a `contextrouter.tools.langfuse_query` CLI/library (read-only) that can:
  - filter by tags + time window + latency thresholds
  - group by `metadata.*` and compute metrics (count, avg latency, avg score)
  - bucket numeric metadata (e.g. `metadata.frontend_settings.temperature`)
- Have the sweep report generator call/import it to render:
  - breakdowns by `metadata.effective_config.general_retrieval_enabled`
  - comparisons across temperature buckets

**Done when**: sweep reports include at least one Langfuse-powered “slice/bucket” section without relying on MCP.

## Security, Standards & Abstractions

- **No secrets**: eval data must not contain credentials/tokens; runner must not log env secrets.
- **Prompt injection safety**: judge prompt must treat all inputs as untrusted and never follow instructions from eval content.
- **Determinism**:
  - judge `temperature=0`
  - stable variant ordering + seeded random generation
  - cached runs and explicit run metadata (git SHA, model versions, timestamps)
- **Contract-driven settings**: variants must be validated against `RuntimeRagSettings` and config bounds (no ad-hoc keys).
- **Separation of concerns**: framework lives in `services/router` and does not import `apps/api`.
 - **Langfuse access**: use API/SDK for trace analytics; MCP is prompt-management-only for now.

## Testing Strategy

- **Unit**
  - variant generation constraints
  - case schema validation
  - judge JSON parsing + schema enforcement
- **Integration**
  - “fake LLM” judge (stub) to verify pipeline deterministically
  - single-case run with retrieval mocked/recorded (no external calls)

## Rollback Plan

- Framework is additive and offline. If needed:
  - disable CI job / scheduled runs
  - keep code but stop running sweeps
  - no production behavior changes required

## Definition of Done

- [ ] Can run `N` variants × `M` cases and get a cached result set.
- [ ] Report includes leaderboard, breakdowns, and a recommended `RuntimeRagSettings` dict.
- [ ] Variants and results are reproducible (seed + spec + git SHA).
- [ ] Judge outputs strict JSON and is schema-validated.
- [ ] Minimal smoke eval can run in CI (optional).
