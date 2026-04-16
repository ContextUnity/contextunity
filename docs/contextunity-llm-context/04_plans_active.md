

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
# FILE: docs/plans/_extensions/commerce/high_manifest_integration.md
# ==========================================================================

# Commerce Manifest Integration — Declarative Graph Migration

**Initiative**: extensions/commerce → manifest-driven integration
**Priority**: High
**Status**: 📋 Planning

**Master Plan:** [Unified Graph Architecture](../../router/high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Router: Unified Graph Compiler](../../router/high_graph_compiler.md) — Unified manifest-driven graph compiler with `router_*` platform tools. Key phases:
  - **Phase 5b**: Universal content tools (`router_classify`, `router_generate_content`, etc.) + domain YAML templates (`gardener`, `enricher`)
  - **Phase 5d**: RLM platform tool (`router_rlm_process`) + `rlm_bulk_matcher.yaml` template + commerce matcher migration
  - **Phase 8**: Multi-graph manifest — `router.graph` (map) with per-graph federated tool scoping
- [News Engine: Manifest Integration](../news_engine/high_manifest_integration.md) — Analogous migration for news_engine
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
- See [Graph Compiler Phase 5d](../../router/high_graph_compiler.md) for the detailed 3-stage migration plan

## 4. Dependency: Router Platform Tools (Phase 5) + Multi-Graph (Phase 8)

This plan depends on:
1. [Router: Unified Graph Compiler Phase 5b](../../router/high_graph_compiler.md) — `router_*` platform tools + YAML templates (gardener, enricher) ✅ done
2. [Router: Unified Graph Compiler Phase 5d](../../router/high_graph_compiler.md) — `router_rlm_process` platform tool + `rlm_bulk_matcher.yaml` template ✅ done (Stage 3 commerce delegation blocked by Phase 8)
3. [Router: Unified Graph Compiler Phase 8](../../router/high_graph_compiler.md) — Multi-graph manifest (`router.graph` map) ⭕ pending — **next to implement**

Required Router-side capabilities:
- Real LLM call via `model_registry.create_llm()` ✔️
- `prompt_ref` resolution ✔️
- `response_format` support (structured JSON output) ✔️
- Federated tool execution via `make_federated_node()` (BiDi stream) ✔️
- `router_*` platform tool adapter (Phase 5) ✔️
- Built-in templates: `gardener.yaml`, `enricher.yaml`, `rlm_bulk_matcher.yaml` ✔️ / ⭕
- Multi-graph manifest with per-graph federated tool scoping (Phase 8) ⭕

### Phase 1: Multi-Graph Manifest Migration
*Blocked by: [Unified Graph Compiler Phase 8](../../router/high_graph_compiler.md)*
- [ ] **1.1** Update consumer project `contextunity.project.yaml` to use `router.graph` as a map of graph entries (multi-graph format).
- [ ] **1.2** Gardener graph: `template: "yaml:gardener"` with overrides + scoped federated tools.
- [ ] **1.3** Enricher graph: `template: "yaml:enricher"` with overrides + scoped federated tools.
- [ ] **1.4** Writer graph: `template: "yaml:enricher"` (same pipeline, different prompts) or custom template.
- [ ] **1.5** Matcher graph: `template: "yaml:rlm_bulk_matcher"` with scoped federated tools (see Phase 5d in Graph Compiler).
- [ ] **1.6** RAG chat graph: `template: "yaml:retrieval_augmented"` with catalog search federated tool.
- [ ] **1.7** Validation: all 5 graphs compile and execute identically to imperative code.

### Phase 2: Commerce Federated Tool Handlers
- [ ] **2.1** Extract BiDi clients (GardenerBiDi, EnricherBiDi, MatcherBiDi) into federated tool handler functions.
- [ ] **2.2** Register handlers in consumer project `tool_handler` callback.
- [ ] **2.3** Move domain logic (deterministic_pass, prompt preparation, result parsing) to `commerce/ai/` as pure functions called by federated handlers.
- [ ] **2.4** RLM matcher: `run_brand_matching_loop` handler contains the brand iteration, calls `router_rlm_process` for LLM execution.
- [ ] **2.5** Validation for each graph: federated tools execute correctly via BiDi.

### Phase 3: Cleanup commerce package
- [ ] **3.1** Remove `router_graph/` from commerce (graphs are now YAML templates in Router)
- [ ] **3.2** Remove `contextunity-router`, `langgraph`, `langchain` from `pyproject.toml` dependencies
- [ ] **3.3** Domain helpers (normalizer, deterministic_pass, prompt_preparation) remain in `commerce/ai/`
- [ ] **3.4** Final validation: `pip install contextunity-ext-commerce` without Router.

### Phase 4: Worker integration
- [ ] **4.1** Manifest registers workflows in Worker instead of local Huey
- [ ] **4.2** Commerce Worker workflows (gardener schedule, enrichment schedule) — via manifest `worker:` section
- [ ] **4.3** Remove `contextunity-worker` from commerce hard dependencies (becomes manifest-driven).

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
apiVersion: "contextunity/v1alpha1"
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
  default_graph: retrieval_augmented

  graphs:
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

> [!IMPORTANT]
> **Dependency**: This plan is blocked by [Unified Graph Compiler Phase 5d](../../router/high_graph_compiler.md) (RLM platform tool) and [Phase 8](../../router/high_graph_compiler.md) (multi-graph manifest). Router-side templates (`gardener.yaml`, `enricher.yaml`) are already complete. `rlm_bulk_matcher.yaml` and multi-graph schema are pending.

> [!IMPORTANT]
> **Multi-Graph Manifest**: Commerce uses `router.graph` (map) instead of the old singular `router.graph`. Each graph (gardener, enricher, matcher, chat) has its own template, model overrides, and scoped federated tools. See [Graph Compiler Phase 8](../../router/high_graph_compiler.md) for the schema.

> [!IMPORTANT]
> **RLM Matcher**: The matcher now uses `router_rlm_process` platform tool via `rlm_bulk_matcher.yaml` template. Commerce keeps all domain logic (BiDi, staging, prompts, parsing). Only the LLM execution moves to the platform layer. See [Graph Compiler Phase 5d](../../router/high_graph_compiler.md) for details.

> [!IMPORTANT]
> **Batch API → Worker**. Instead of inline batch mode in graph nodes, batch operations become Worker workflows per the `durable-orchestrator` pattern.

> [!WARNING]
> **Gardener deterministic pass**. Currently `run_deterministic_pass()` executes as part of a graph node. In the manifest model, this becomes a federated tool — Commerce executes deterministic pass locally, returns results via BiDi, Router then supplements with LLM.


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

1. **analyze** — Fetches products from Brain via `BrainClient.get_products()`, builds `ContentRequest` objects
2. **generate** — Calls LLM with product data, parses structured JSON response into `GeneratedContent`
3. **validate** — Quality gates: title ≤ 80 chars, description ≥ 100 chars, features ≥ 2
4. **write_results** — Writes validated content to Brain via `BrainClient.update_enrichment()`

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
# FILE: docs/plans/_extensions/news_engine/high_manifest_integration.md
# ==========================================================================

# News Engine Manifest Integration — Declarative Graph Migration

**Initiative**: extensions/news_engine → manifest-driven integration
**Priority**: High
**Status**: 📋 Planning

**Master Plan:** [Unified Graph Architecture](../../router/high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Commerce: Manifest Integration](../commerce/high_manifest_integration.md) — Analogous migration for commerce (same architectural pattern)
- [Router: Declarative YAML Plugin Architecture](../../router/high_router_plugin_system.md) — Plugin manifest system that provides graph capabilities
- [Router: Unified Graph Compiler](../../router/high_graph_compiler.md) — Unified manifest-driven graph compiler with `router_*` platform tools
- [Unified Project Manifest](../../_platform/done/unified_project_manifest.md) — Canonical project connection contract

## 1. Context & Goal

News Engine extension (`extensions/news_engine`) is a **pure Router graph** — it contains zero Django models, zero project-side code. The entire package is `router_graph/` with LangGraph nodes (harvest, showrunner, archivist) that import `contextunity.router.*` internals.

Unlike commerce (which has both PIM and graphs), news_engine is **100% graph code**. This makes it a fundamentally different case:
- Commerce: needs package separation (PIM stays, graphs migrate to manifest)
- News Engine: the entire extension becomes unnecessary once consumer projects are manifest-driven

**Goal**: Consumer projects using news_engine graphs should connect via `contextunity.project.yaml` with `template: custom`. News_engine node implementations become `router_*` platform tools (same pattern as RAG/SQL in Phase 5). The extension is eliminated once consumer projects are manifest-driven.

**Rationale**:
- News_engine has zero domain infrastructure — no Django models, no DB, no harvester
- Consumer projects already use `template: custom` with declarative nodes/edges
- `compiler/builder.py` already compiles graphs from YAML — this is the news_engine use case exactly
- News_engine dependency on `contextunity-router` creates circular coupling: Router extension depends on Router

**End state**: News_engine extension is either:
- **Option A**: Absorbed into Router as an internal manifest plugin (per [YAML Plugin Architecture Phase 3](../../router/high_router_plugin_system.md))
- **Option B**: Eliminated entirely — consumer projects describe their news pipeline declaratively through `contextunity.project.yaml`

## 2. Boundaries & Invariants

### Current structure
```
extensions/news_engine/
  pyproject.toml              ← depends on contextunity-router
  src/contextunity/news_engine/
    router_graph/
      agents/                 ← language_tool (re-exported from shared module)
      harvest/                ← LLM nodes for content harvesting
      showrunner/             ← LLM nodes for content generation
      archivist/              ← LLM nodes for archival/storage
      graph.py                ← build_news_engine_graph()
      state.py                ← NewsEngineState TypedDict
```

### Key observation
Every node in news_engine follows the same pattern as RAG nodes — substantial business logic beyond "call LLM with prompt":
1. Load prompt from config with persona management
2. Call LLM via `model_registry` with language_tool integration
3. Process structured result with category iteration
4. Optionally call a federated tool (BiDi)

These are **`router_*` platform tools** (same architecture as `router_detect_intent`, `router_generate` in RAG). The compiler dispatches via `PlatformToolRegistry`.

### Must NOT break
- Consumer projects using `template: news_engine` graph — migration must be backward-compatible
- `language_tool` shared module — already migrated to `contextunity.router.modules.text`
- BiDi tool execution — `store_news_results` federated tool contract

## 3. Option Analysis

### Option A: Router Internal Plugin

Convert news_engine to a Router plugin (per [YAML Plugin Architecture Phase 3](../../router/high_router_plugin_system.md)):

```
services/router/plugins/news_engine/
  plugin.yaml
  plugin.py                    ← on_load(ctx): ctx.register_graph("news_engine", build_fn)
  graph.py                     ← build_news_engine_graph()
  nodes/                       ← harvest, showrunner, archivist nodes
```

**Pros**: Graph stays as imperative Python code with full Router access. Simple migration.
**Cons**: Router process still carries domain-specific code. Violates the principle of Router as generic cognition orchestrator.

### Option B: Full Manifest Migration via Router Platform Tools (Recommended)

News_engine node implementations become `router_*` platform tools. Consumer projects compose them via manifest:

```yaml
router:
  graph:
    template: custom
    nodes:
      - name: harvester
        type: platform
        tool_binding: router_harvest
        config:
          categories: ["technology", "environment", "culture"]
      - name: reporter
        type: platform
        tool_binding: router_generate_article
        config:
          model: openai/gpt-5-mini
          language_tool_enabled: true
      - name: store_results
        type: federated
        tool_binding: store_news_results
    edges:
      - from: __start__
        to: harvester
      - from: harvester
        to: reporter
      - from: reporter
        to: store_results
      - from: store_results
        to: __end__
  tools:
    - name: store_news_results
      execution: federated
```

**Pros**: Zero domain code in Router binary. Node logic preserved as `router_*` tools with validated config schemas. Consumer projects own their pipeline topology.
**Cons**: Requires Phase 5 router platform tools infrastructure.

## 4. Dependency: Production-Ready Custom Builder

Both options depend on [Router: Unified Graph Compiler](../../router/high_graph_compiler.md):
- `make_llm_node()` must execute real LLM calls
- `make_federated_node()` must execute real BiDi federated tools
- `response_format` support for structured JSON output
- `prompt_ref` resolution from manifest config

Option B additionally requires the custom builder to handle the full graph complexity that news_engine currently has (conditional edges, multi-category iteration, etc.).

## 5. Execution Steps (Embedded ToDo)

### Phase 1: Register news nodes as router_* platform tools
*Blocked by: [Unified Graph Compiler Phase 5](../../router/high_graph_compiler.md)*
- [ ] **1.1** Audit all news_engine nodes — each becomes a `router_*` platform tool (same adapter pattern as RAG/SQL in Phase 5).
- [ ] **1.2** Register `router_harvest`, `router_generate_article` in `platform_tools/router.py` with Pydantic config schemas (`frozen=True`, `extra="forbid"`) and `router:execute` scope.
- [ ] **1.3** Confirm `language_tool` already handled as separate platform tool (no duplication).

### Phase 2: Migrate consumer project manifest
- [ ] **2.1** Switch consumer project `contextunity.project.yaml` from `template: news_engine` to `template: custom` with equivalent nodes/edges.
- [ ] **2.2** Prompts — transmit via manifest `config` or `prompt_ref`.
- [ ] **2.3** `store_news_results` federated tool — already registered via BiDi, no changes needed.
- [ ] **2.4** Validation: pipeline produces identical output.

### Phase 3: Cleanup
- [ ] **3.1** Decision: Option A (keep as Router plugin) or Option B (remove entirely).
- [ ] **3.2** If Option B: remove `extensions/news_engine/` from monorepo.
- [ ] **3.3** If Option A: move to `services/router/plugins/news_engine/` per [YAML Plugin Architecture](../../router/high_router_plugin_system.md).
- [ ] **3.4** Remove `contextunity-ext-newsengine` from consumer project dependencies.

## 6. User Review Required

> [!IMPORTANT]
> **Option A vs Option B**. News_engine is 100% graph code. Should it become a Router internal plugin (Option A — simpler, keeps imperative Python) or be fully replaced by manifest YAML (Option B — cleaner, zero domain code in Router)?

> [!IMPORTANT]
> **Dependency**: This plan is blocked by [Unified Graph Compiler](../../router/high_graph_compiler.md). The custom builder must handle real LLM calls before migration can begin.

> [!WARNING]
> **Graph complexity**. News_engine has iteration patterns (10 categories × reporters). Need to verify the custom builder can express this, or if it needs extending for loop/fan-out semantics.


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
# FILE: docs/plans/_platform/high_deployment_orchestration.md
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
# FILE: docs/plans/_platform/high_ecosystem_integration_tests.md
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
# FILE: docs/plans/_platform/high_graceful_degradation.md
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
# FILE: docs/plans/_platform/high_openfang_a2a_bridge.md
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
            error=str(e),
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
# FILE: docs/plans/_platform/high_systemd_deployment_architecture.md
# ==========================================================================

# Systemd Deployment Architecture & Configuration Specification

> **Status**: ACTIVE PLAN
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
│  _read_credential() from contextunity.core.           │
│                                             │
│  • SHIELD_MASTER_KEY, SHIELD_ENCRYPTION_KEY │
│  • CU_PROJECT_SECRET, REDIS_SECRET_KEY      │
│  • DJANGO_SECRET_KEY, LANGFUSE_SECRET_KEY   │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 2: YAML Configuration (/etc/contextunity)│
│  Loaded via _read_service_config().          │
│                                             │
│  • gRPC endpoints, TLS certificates         │
│  • Log levels, telemetry endpoints          │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 3: .env (development fallback)        │
│  Default for local dev workflows only.      │
└─────────────────────────────────────────────┘
```

**Priority order**: systemd-creds > YAML > .env > defaults

### 2.1 Systemd-creds Implementation (✅ COMPLETE)
Secrets are placed at `/etc/credstore.encrypted/{svc}_{credential_name}` by Ansible via vault decryption, injected using systemd's `LoadCredentialEncrypted=`. The application physical user cannot read these files; systemd loads them briefly in memory.

### 2.2 YAML Service Configuration (📋 PLANNED)
Configs are structured YAML (e.g., `/etc/contextunity/router.yml`) natively supporting nesting, comments, and typed values.
Implementation involves adding `_read_service_config()` logic in `contextunity.core.config` leveraging `yaml.safe_load`.

*Note: This formally deprecates the usage of systemd `EnvironmentFile=` with root-only `.env` files in production, resolving structural limitations.*

---

## 3. Idempotent Ansible Orchestration

The Ansible deployment uses a thin-client philosophy. To maintain sanity:
1. **Host Prep**: Standard dependencies (`uv`, Git).
2. **Standardized Units**: Daemons (Router, Brain) maintain identical template configurations.
3. **Execution Nodes (Worker)**: `contextunity.worker` uses generic templates focusing strictly on initializing the `temporalio` worker payload (`WorkingDirectory=/opt/contextunity/services/worker` and `ExecStart=uv run python -m contextunity.worker`).
4. **Zero-Downtime Reload**: Fast-path deployment playbooks rely on `uv sync --frozen` to safely lock states without structural container rebuilds.

---

## 4. Native Graceful Shutdown & Health

`systemd` intrinsically monitors process aliveness, negating the need for orchestrated liveness probes. However, we must intercept `systemctl stop` (`SIGTERM`) gracefully.

### 4.1 gRPC Interception (Router, Brain, Shield)
Python processes must wire `SIGTERM` handlers to stop the gRPC server smoothly:
```python
# contextunity.core/health.py
async def serve_with_graceful_shutdown(server: grpc.aio.Server, grace_period_seconds: int = 15):
    await server.start()
    async def _shutdown():
        await server.stop(grace=grace_period_seconds)
    asyncio.get_event_loop().add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(_shutdown()))
    await server.wait_for_termination()
```

### 4.2 Temporal Worker Draining
`contextunity.worker` triggers its internal cancellation token to finalize active workflow/activity boundaries before shutting down.

### 4.3 Systemd Integration
Unit files must allow the python grace period to clear:
```ini
[Service]
# Allow up to 30 seconds for gracefully draining queries before SIGKILL
TimeoutStopSec=30
```


# ==========================================================================
# FILE: docs/plans/_platform/local_execution_mode.md
# ==========================================================================

# ContextUnity Local Execution Mode (DuckDB + Huey)

This document outlines the architectural changes required to support a zero-dependency, lightweight local development mode (`contextunity up --local`) for the ContextUnity ecosystem, bypassing heavy infrastructure overhead (Temporal, PostgreSQL, Redis).

## 1. Goal

Provide a frictionless, offline-capable developer experience identical to the production environment in behavior, powered by embedded Python engines: **DuckDB** for Brain (vectors + metadata) and **Huey** for Worker (queues + scheduling).

## 2. ContextBrain: Local Vector Storage (DuckDB)

In local mode, the system replaces PostgreSQL + pgvector + Redis with a single file-backed database: `.contextunity/brain_local.duckdb`.

### Zero-config Bootstrap
When Brain starts with `CU_BRAIN_MODE=local`:
1. Connects to `brain_local.duckdb`.
2. Automatically installs and loads the `vss` vector extension (`INSTALL vss; LOAD vss;`) which downloads OS-specific precompiled binaries.
3. Automatically executes DDL logic using `IF NOT EXISTS` to create tables such as `episodic_memory` and `knowledge_items`, mapping `FLOAT[384]` for MiniLM embeddings.
4. Uses `asyncio.to_thread` for all operations to ensure the synchronous DuckDB python driver does not block the asynchronous gRPC framework.

## 3. ContextWorker: Zero-config Planner (Huey)

Temporal is substituted with **Huey**, a lightweight task queue solution. 

### Local Worker Storage (SqliteHuey)
By defaulting to `huey.SqliteHuey(filename='.contextunity/worker_local.db')`, we entirely skip the Redis requirement. This saves runtime state for background jobs into an isolated, discardable SQLite file alongside the Brain database.

## 4. ContextRouter: Seamless Compatibility

The LangGraph-powered Router runs entirely in-memory and dynamically connects to the Local Worker and Local Brain over gRPC. No internal refactoring is required for Router other than environment propagation.

## 5. Orchestration (`contextunity up --local`)

The unified CLI `up` command injects the environment configuration to trigger these fallback engines:
```python
os.environ["WORKER_ENGINE"] = "huey"
os.environ["CU_BRAIN_MODE"] = "local"
os.environ["EMBEDDER_TYPE"] = "local" # Sentinel for SentenceTransformers invocation 
```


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
- Introduces new `.agent/skills/git_hygiene/SKILL.md` that must align with the global rule of "NEVER COMMIT WITHOUT APPROVAL".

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
  - *Action*: Update `AGENTS.md` and create `.agent/skills/git_hygiene/SKILL.md`.
  - *Rationale*: AI Agents write a significant portion of ContextUnity code. If they natively understand atomic grouping (e.g., separating doc updates from core patches), the PR review process accelerates massively.
- [ ] **Phase 3: Repository Settings & Audit**
  - *Action*: Ensure repository rules enforce linear history. Instruct the user to audit the last 50 commits for retrospective learning.
  - *Rationale*: Ensures the server rejects anything that bypassed local hooks.

## 5. User Review Required
> [!IMPORTANT]
> Summarize any high-risk changes or boundary crossings here.
> Please review this plan, particularly the scope of `.pre-commit-config.yaml` changes. Shall we enforce strict conventional commits locally right now?


# ==========================================================================
# FILE: docs/plans/_platform/mid_sqlite_vec_local_dev.md
# ==========================================================================

# Local Vector Storage with SQLite-Vec & Postgres Export

A feature implementation plan to add local development vector storage using `sqlite-vec` (replacing the need to always run PostgreSQL + pgvector locally) and a CLI utility to seamlessly export local knowledge bases to a production PostgreSQL database.

## Objective
1. Make the ContextUnity local developer experience frictionless by enabling vector search natively through SQLite.
2. Abstract the Brain service's vector logic so it can transparently switch between `pgvector` (production) and `sqlite-vec` (local dev).
3. Provide a robust Typer CLI tool (`cu brain export-vectors`) to migrate successfully embedded knowledge graphs and vectors from a local developer's machine to the staging/production PostgreSQL cluster.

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

### Phase 3: Export Utility (`cu brain export-vectors`)
1. **[NEW] `services/brain/src/contextunity/brain/cli/export.py`**:
   - Create a new Typer command: `cu brain export-vectors`.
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
1. Run `cu brain start` with an empty `.env` and verify the RAG pipeline stores vectors locally in `brain.sqlite3`.
2. Run `cu brain export-vectors --target postgresql://...` and verify the remote database correctly inserts the embeddings without duplication errors.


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
> **Purpose**: Global roadmap mapping all pending architectural plans by execution phases.
> **Last Updated**: 2026-04-14
> **Current Focus**: Router Graph Compiler + Brain Flat Memory + Worker prerequisites
> **Phase 1A Progress**: Compiler Phase 1 core executors done (llm, federated, platform). Dead graphs cleaned (analytics, self_healing, tool_executor). `custom/` → `compiler/` rename done.

---

## Phase 1: Router Graph Compiler (Core Bundle)

> **Branch**: `feature/router-unified-graph-architecture`
> **Status**: IN PROGRESS

These plans are **tightly coupled** and must ship together — the compiler needs Brain RPCs for platform tools, and Brain needs the compiler's node system for memory auto-injection.

### 1A: Graph Compiler Phases 1–3

Build the declarative compiler that turns YAML manifests into LangGraph `StateGraph` objects. Security items from the [absorbed Security Mitigation plan](./router/done/high_security_mitigation.md) are tracked as per-phase DoD gates **inside** the compiler spec.

- [`router/high_unified_graph_architecture.md`](./router/high_unified_graph_architecture.md) — Master coordination, governing principles, decision matrix
- [`router/high_graph_compiler.md`](./router/high_graph_compiler.md) — **Core spec** — node types, `PlatformToolRegistry`, config hierarchy, templates, security DoD (Phases 1–6)

### 1B: Brain Flat Memory — Phases A–B

Blackboard records and experience memory that the Graph Compiler's `PlatformToolRegistry` depends on (`brain_blackboard_*`, `brain_experience_*` tools). Q-value credit assignment for agent learning.

- [`brain/high_flat_memory_architecture.md`](./brain/high_flat_memory_architecture.md) — Blackboard, Q-values, episodic/semantic/procedural/working memory

### 1C: Worker Prerequisites

The Worker services needed for Flat Memory TTL pruning, synthesis workflows, and `worker_execute_code` sandbox:

- [`worker/high_worker_sandboxes.md`](./worker/high_worker_sandboxes.md) — `ExecuteCode` sandbox (nsjail/bubblewrap) for safe code execution
- [`worker/high_project_migration_overlay.md`](./worker/high_project_migration_overlay.md) — Cross-version migration tooling

### 1D: Extension Migration (Blocked by Compiler Phase 4)

> ⚠️ **Dependency**: Domain graphs (`commerce/`, `news_engine/`, `rag_retrieval/`, `sql_analytics/`) currently live inside Router at `cortex/graphs/`. They **cannot be removed** until the compiler's template system (Phase 4) can load and compile their manifest equivalents. The extension plans describe the full migration path.

- [`_extensions/commerce/high_manifest_integration.md`](./_extensions/commerce/high_manifest_integration.md) — Commerce graphs → manifest templates
- [`_extensions/news_engine/high_manifest_integration.md`](./_extensions/news_engine/high_manifest_integration.md) — News Engine graphs → manifest templates

### Implementation Order (within Phase 1)

```
1. ✅ Compiler Phase 1 (Core Node Executors)    ←── DONE: llm, federated, platform executors
   + ✅ Brain Phase A (Blackboard + RPCs)        ←── DONE: WriteBlackboard, ReadBlackboard, RLS
   ↓
2. Compiler Phase 2 (PlatformToolRegistry)      ←── registers Brain/Shield/Zero/Worker tools
   + Brain Phase B (Experience Memory)           ←── brain_experience_query/record
   ↓
3. Compiler Phase 3 (Config + State Routing)
   + Brain Phase C (Compiler Memory Injection)   ←── pipeline: memory: true
   ↓
4. Compiler Phase 4 (Template System)            ←── UNLOCK: extension manifest migration
   + Extension Manifest Migration                ←── commerce + news → YAML templates
   + DELETE cortex/graphs/{commerce,news_engine}  ←── Router no longer owns domain graphs
   ↓
5. Compiler Phase 5 (Internal Graph Migration)   ←── rag_retrieval + sql_analytics → templates
   + DELETE cortex/graphs/{rag_retrieval,sql_analytics}
```

---

## Phase 2: Core Platform & Infrastructure Hardening

**Focus**: Deployment stability, testing, configuration pipelines. Can proceed in parallel with Phase 1 where independent.

- [`_platform/high_deployment_orchestration.md`](./_platform/high_deployment_orchestration.md)
- [`_platform/high_systemd_deployment_architecture.md`](./_platform/high_systemd_deployment_architecture.md) — Unified 3-Tier Configuration, Idempotent Deploys
- [`_platform/mid_git_culture.md`](./_platform/mid_git_culture.md)
- [`_platform/high_ecosystem_integration_tests.md`](./_platform/high_ecosystem_integration_tests.md)
- [`_platform/high_service_mesh_tailscale.md`](./_platform/high_service_mesh_tailscale.md)

---

## Phase 3: Independent Enhancement Tracks

Can be executed in parallel or after Phase 1 — no blocking dependencies.

### 3A: Router Enhancements (Independent)

- [`router/high_drop_langchain.md`](./router/high_drop_langchain.md) — Remove langchain-core, keep langgraph. **No blocking dependencies** — can ship anytime.

### 3B: Brain Enhancements

- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — Embedded columnar analytics via DuckDB. Offloads OLAP from hot Postgres.
- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Implementation reference for Flat Memory phases (retained for code patterns).

### 3C: Service Security Hardening

- [`shield/high_security_mitigation.md`](./shield/high_security_mitigation.md) — Core token, secret, and policy mitigations
- [`shield/high_rust_pyo3_performance_core.md`](./shield/high_rust_pyo3_performance_core.md) — Replacing bottlenecks with Rust extensions
- [`shield/high_secrets_vault_and_encryption.md`](./shield/high_secrets_vault_and_encryption.md) — Centralized secrets proxy
- [`_platform/high_postgres_production_hardening.md`](./_platform/high_postgres_production_hardening.md)
- [`view/high_view_security_mitigation.md`](./view/high_view_security_mitigation.md) — Dashboard authentication
- [`zero/high_security_mitigation.md`](./zero/high_security_mitigation.md) — Data masking and privacy
- [`zero/high_zero_trust_egress_proxy.md`](./zero/high_zero_trust_egress_proxy.md) — Agent egress isolation
- [`_platform/high_platform_security_and_licensing.md`](./_platform/high_platform_security_and_licensing.md)

---

## Phase 4: Deferred (Blocked by Phase 1)

These require a working compiler + Flat Memory before they can start.

- [`router/high_autonomous_graph_generation.md`](./router/high_autonomous_graph_generation.md) — Self-evolving agents, Phase 7 of compiler. **Blocked by**: Compiler Phases 1–3
- [`router/high_autonomous_model_distillation.md`](./router/high_autonomous_model_distillation.md) — Teacher-Student LoRA pipeline. **Blocked by**: Flat Memory Phase B (Q-values as training signal)

---

## Phase 5: Developer Experience, View & Tooling

- [`view/high_autonomous_control_panel.md`](./view/high_autonomous_control_panel.md)
- [`view/high_enterprise_analytics_platform.md`](./view/high_enterprise_analytics_platform.md)
- [`view/mid_agent_profile_management.md`](./view/mid_agent_profile_management.md)
- [`workshop/high_contextdocs_mcp_server.md`](./workshop/high_contextdocs_mcp_server.md)
- [`workshop/high_pipeline_factory_and_compiler.md`](./workshop/high_pipeline_factory_and_compiler.md)
- [`workshop/high_project_registration_and_sync.md`](./workshop/high_project_registration_and_sync.md)
- [`workshop/high_rag_settings_evaluation_framework.md`](./workshop/high_rag_settings_evaluation_framework.md)
- [`_platform/high_graceful_degradation.md`](./_platform/high_graceful_degradation.md) — Local Supervisor, SQLite-vec, Nano mode
- [`_platform/unified_cli.md`](./_platform/unified_cli.md) — Unified CLI (`contextunity`)

---

## Phase 6: Future Domains & Extended Capabilities

- [`_platform/high_openfang_a2a_bridge.md`](./_platform/high_openfang_a2a_bridge.md)
- [`spatial/concept_geospatial_intelligence.md`](./spatial/concept_geospatial_intelligence.md)
- [`spatial/high_google_voice_personal_assistant.md`](./spatial/high_google_voice_personal_assistant.md)
- [`spatial/high_voice_ai_livekit_telephony.md`](./spatial/high_voice_ai_livekit_telephony.md)
- [`spatial/mid_spatial_indexing.md`](./spatial/mid_spatial_indexing.md)
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md)
- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md)
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md)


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
Graph Compiler (existing `build_custom_graph()`)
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
    attenuate(permissions=["graph:execute", "worker:execute"], TTL: 10min, agent_id: "planner")
    ↓
Planner → Worker.ExecuteCode()
    attenuate(permissions=["worker:execute"], TTL: 60s, agent_id: "sandbox_executor")
    ↓
Worker sandbox (isolated process)
    ├── Token has: worker:execute ONLY
    ├── Token cannot: brain:write, router:execute, admin:* — permissions stripped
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
| `compile_and_execute_graph` | Calls `build_custom_graph()` and executes the result within the current session context |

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
| YAML graph definition | ✅ `build_custom_graph()` accepts `nodes[]` + `edges[]` | None |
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
    
    # Per-graph overrides
    graphs:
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
- [ ] Check `.agent/lessons.md` for LangGraph/LangChain quirks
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
# FILE: docs/plans/router/high_graph_compiler.md
# ==========================================================================

# Unified Graph Compiler — Production Readiness

**Initiative**: services/router → unified manifest-driven graph architecture
**Priority**: High
**Status**: 🚧 In Progress (Phase 1-8b done, Phase 6.1/6.5/6.7 done, Phase 6.2-6.4/6.6 next)

**Master Plan:** [Unified Graph Architecture](./high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Commerce: Manifest Integration](../_extensions/commerce/high_manifest_integration.md) — Blocked by this plan
- [News Engine: Manifest Integration](../_extensions/news_engine/high_manifest_integration.md) — Blocked by this plan
- [Router: Declarative YAML Plugin Architecture](./high_router_plugin_system.md) — Plugin system providing graph capabilities
- [Unified Project Manifest](../_platform/done/unified_project_manifest.md) — Canonical project connection contract
- [Brain: Flat Memory Architecture](../brain/high_flat_memory_architecture.md) — Memory infrastructure for `pipeline: memory` and experience-based learning

**Absorbed:** ~~mid_rag_manifest_migration.md~~ — RAG template content inlined into Phase 4–5 below

## 1. Context & Goal

Router already has `compiler/builder.py` — a manifest graph compiler that builds LangGraph `StateGraph` from declarative YAML `nodes` and `edges`. However, it's currently a minimal implementation with **mock executors** and a rigid state schema. All other graphs (RAG, sql_analytics, commerce, news_engine) are written as imperative Python code with direct Router internal imports.

**Goal**: Make `compiler/builder.py` the **single graph compiler** for the entire Router. All graphs — RAG, sql_analytics, commerce, news_engine — become manifest configurations compiled by the same engine. Then unify RAG and SQL Analytics into a single `retrieval_augmented` template with pluggable data sources.

**Rationale**:
- Graphs are configuration, not code. Each node is: "call LLM with prompt" or "call tool with args"
- Router provides **modules** (model_registry, Brain client, retrieval pipeline, Shield). Graphs compose these modules declaratively
- One compiler reduces maintenance surface, ensures consistency, enables template-based customization
- Extensions (commerce, news_engine) can integrate without importing Router internals
- Consumer projects can fine-tune graph behavior entirely through manifest config
- RAG and SQL Analytics are the same pattern (understand → fetch → synthesize → verify → format) with different data sources

**End state**: 

```
compiler/builder.py compiles ALL graphs from manifest:

  type: llm            → model_registry.create_llm() → real LLM call
  type: federated      → BiDi stream → execution in consumer project
  type: platform       → platform service (Brain, Shield, Zero, Worker)

One universal template (retrieval_augmented) with pluggable data sources replaces
separate rag_retrieval and sql_analytics templates.
```

## 2. Node Type Taxonomy

### `type: llm` — LLM Invocation
Uses `model_registry.create_llm()` to call a language model. The workhorse node.

```yaml
- name: classifier
  type: llm
  model: openai/gpt-5-mini
  model_secret_ref: CU_ROUTER_CLASSIFIER_KEY    # Shield secret resolution
  prompt_ref: gardener_classify                  # resolved from config
  response_format: json                          # structured output
  config:
    temperature: 0.1
    max_tokens: 2000
    reasoning_effort: low                        # provider-specific
    state_input_key: products                    # which state key to read
    state_output_key: classification_results     # where to write results
```

### `type: federated` — Federated Execution (BiDi)
Executes a tool in the consumer project's process via BiDi gRPC stream. Router never sees the actual data — zero-knowledge execution.

```yaml
- name: fetch_products
  type: federated
  tool_binding: export_products_for_normalization    # registered by project
  config:
    timeout: 60
    state_input_key: query_params       # what to pass as tool args
    state_output_key: products          # where to store results
```

### `type: platform` — Platform Service Call
Executes a call to a ContextUnity platform service (Brain, Shield, Zero, Worker) via gRPC from within the Router process. Each platform tool maps to a specific gRPC RPC and has its own validated config schema. The `tool_binding` prefix determines the target service.

```yaml
# Knowledge search (Brain)
- name: search_knowledge
  type: platform
  tool_binding: brain_search
  config:
    top_k: 10
    similarity_threshold: 0.7
    collection: default
    rerank: true
    rerank_model: cohere/rerank-v3.5
    state_input_key: query
    state_output_key: retrieved_documents

# Durable workflow (Worker)
- name: batch_import
  type: platform
  tool_binding: worker_start_workflow
  config:
    workflow_type: gardener_batch
    task_queue: ${tenant_id}-tasks
    timeout: 300
    state_input_key: products
    state_output_key: workflow_result

# Sandboxed code execution (Worker)
- name: custom_transform
  type: platform
  tool_binding: worker_execute_code
  config:
    language: python
    timeout: 30
    state_input_key: raw_data
    state_output_key: transformed_data
```

### `pii_masking` — Zero Service Integration (per-node)
Not a separate node type — an annotation on any `llm` node. When `pii_masking: true`, the compiler wraps the node to:
1. **Pre-LLM**: Call `Zero.Anonymize()` on the input (replaces PII with tokens)
2. **LLM execution**: LLM sees anonymized text only
3. **Post-LLM**: Call `Zero.Deanonymize()` on the output (restores real values)

```yaml
- name: medical_generator
  type: llm
  model: openai/gpt-5-mini
  pii_masking: true                           # ← Zero.Anonymize/Deanonymize
  prompt_ref: generate_medical_report
  config:
    state_input_key: patient_context           # Contains PII → anonymized before LLM
    state_output_key: report                   # Deanonymized after LLM
```

Token scopes granted: `zero:anonymize`, `zero:deanonymize`, `zero:check_pii`. Already implemented in `make_secure_node()`.

**Compiler validation**: If any node declares `pii_masking: true` but the project manifest has `services.zero.enabled: false` (or zero is absent), the compiler rejects the manifest at registration time with an explicit error. Fail-closed — no silent fallback to unmasked execution.

#### Platform Tool Catalog

**ContextBrain** (Knowledge & Memory):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `brain_search` | Brain vector search | `top_k`, `similarity_threshold`, `collection`, `rerank`, `rerank_model`, `filter_metadata` | `brain:read` |
| `brain_memory_read` | Brain episodic read | `last_n`, `memory_scope` (conversation / session / global) | `memory:read` |
| `brain_memory_write` | Brain episodic write | `memory_scope`, `ttl` | `memory:write` |
| `brain_kg_query` | Brain KG query | `entity`, `direction` (outgoing / incoming / both), `depth` | `brain:read` |
| `brain_upsert` | Brain document upsert | `collection`, `metadata_schema` | `brain:write` |

**ContextShield** (Security & Policy):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `shield_scan` | `Shield.Scan` | `categories` (toxicity / violence / hate_speech) | `shield:scan` |
| `shield_evaluate_policy` | `Shield.EvaluatePolicy` | `policy_ref`, `action` (validate / classify / redact) | `shield:policy` |
| `shield_check_compliance` | `Shield.CheckCompliance` | `regulation` (gdpr / hipaa / ccpa), `data_types` | `shield:compliance` |
| `shield_record_audit` | `Shield.RecordAudit` | `event_type`, `severity` | `shield:audit` |
| `shield_encrypt` | `Shield.Encrypt` | `algorithm`, `key_ref` | `shield:crypto` |
| `shield_decrypt` | `Shield.Decrypt` | `key_ref` | `shield:crypto` |

**ContextZero** (Privacy & PII):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `zero_anonymize` | `Zero.Anonymize` | `entity_types` (name / address / phone / email), `strategy` (mask / hash / synthetic) | `zero:anonymize` |
| `zero_deanonymize` | `Zero.Deanonymize` | `session_id` | `zero:deanonymize` |
| `zero_scan_pii` | `Zero.ScanPII` | `sensitivity_threshold`, `entity_types` | `zero:check_pii` |
| `zero_process_prompt` | `Zero.ProcessPrompt` | `mode` (anonymize / redact / synthetic), `preserve_format` | `zero:anonymize` |

**ContextWorker** (Execution & Durability):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `worker_start_workflow` | `Worker.StartWorkflow` | `workflow_type`, `task_queue`, `timeout`, `args` | `worker:execute` |
| `worker_get_status` | `Worker.GetTaskStatus` | `workflow_id` | `worker:read` |
| `worker_execute_code` | `Worker.ExecuteCode` | `code`, `language`, `timeout` | `worker:execute` |
| `worker_register_schedules` | `Worker.RegisterSchedules` | `schedules[]`, `project_id` | `worker:execute` |

**Text Utilities** (Router-internal, no gRPC):

| Tool Binding | Module | Config Parameters | Token scope |
|:------------|:-------|:-----------------|:------------|
| `language_tool` | `modules.text` | `language` (uk / en), `rules` (grammar / spelling / style), `auto_fix` | — (local) |

**ContextRouter** (Router-internal capabilities — RAG, SQL, News, Commerce):

Router's own domain capabilities, registered as platform tools. Each wraps existing node business logic (taxonomy enrichment, citation formatting, JSON parsing, retrieval pipeline, etc.) behind a validated config schema. Projects compose these capabilities via YAML templates.

| Tool Binding | Source | Config Parameters | Token scope |
|:------------|:-------|:-----------------|:------------|
| `router_extract_query` | `rag_retrieval/extract.py` | — | `router:execute` |
| `router_detect_intent` | `rag_retrieval/intent.py` | `model`, `temperature` | `router:execute` |
| `router_retrieve` | `rag_retrieval/retrieve.py` | `top_k`, `rerank` | `router:execute`, `brain:read` |
| `router_ground` | `rag_retrieval/grounding.py` | `model` | `router:execute` |
| `router_generate` | `rag_retrieval/generate.py` | `model`, `temperature`, `max_tokens` | `router:execute` |
| `router_reflect` | `rag_retrieval/reflect.py` | `model` | `router:execute` |
| `router_suggest` | `rag_retrieval/suggest.py` | — | `router:execute` |
| `router_no_results` | `rag_retrieval/no_results.py` | `model` | `router:execute` |
| `router_sql_plan` | `sql_analytics/nodes.py` | `model`, `pii_masking` | `router:execute` |
| `router_sql_verify` | `sql_analytics/nodes.py` | `model`, `pii_masking` | `router:execute` |
| `router_sql_visualize` | `sql_analytics/nodes.py` | `model`, `pii_masking` | `router:execute` |

Future (extension migration): `router_harvest`, `router_generate_article`, `router_classify_product`, `router_enrich_product`, `router_generate_description`.

**Override model**: Each `router_*` tool has **builtin defaults** (prompt, model, temperature, etc.) embedded in the node implementation. Projects override any config parameter via the manifest `overrides:` section. The 3-level hierarchy (Phase 3) resolves: `manifest override → template default → Router builtin`. Prompts are signed for integrity at bootstrap (see [Security Model — Prompt Integrity](./done/high_security_mitigation.md)).

Each platform tool is a **registered capability** with a validated config schema. Router validates config at manifest registration time — if a project requests `brain_search` with invalid `top_k`, registration fails with a clear error. Token scopes are attenuated automatically by `make_secure_node()`.

New platform tools are added by:
1. Implementing the executor function in the appropriate Router module
2. Registering it in the `PlatformToolRegistry` with its config schema and required token scope
3. No graph code changes needed — the compiler discovers it automatically

### 2.2 Worker ↔ Router Callback Pattern

When a graph node delegates work to Worker (`worker_start_workflow`), the Worker workflow may itself need LLM capabilities. Worker does **not** have its own LLM provider — it calls back Router via gRPC.

**Principle**: Router = LLM orchestration monopoly. Worker = durable execution + compute isolation.

```
Graph execution (Router)
    │
    ▼
[platform: worker_start_workflow]
    │ gRPC: Worker.StartWorkflow(workflow_type, token)
    │
┌───┴──────────────────────────────────────┐
│  Temporal Workflow (Worker process)        │
│                                           │
│  for item in batch:                       │
│    ┌────────────────────────────────────┐ │
│    │ gRPC: Router.ExecuteNode(          │ │  ← callback
│    │   node_config: {type: llm, ...},   │ │
│    │   state: {item_data},              │ │
│    │   token: attenuated                │ │
│    │ ) → result                         │ │
│    └────────────────────────────────────┘ │
│    checkpoint(item.id, result)            │  ← Temporal persistence
│                                           │
│  return aggregated_results                │
└───┬──────────────────────────────────────┘
    │
    ▼ results → state["workflow_result"]
[next node in Router graph]
```

**Router.ExecuteNode gRPC endpoint** (new):
- Accepts: `node_config` (same schema as manifest node), `state` (input data), `token`
- Validates: token scope, tenant isolation, node config schema
- Executes: single node through the same compiler pipeline (`make_llm_node` / `make_platform_node`)
- Returns: node output
- **Security**: token must have `router:execute_node` scope. Worker requests are treated as internal — same `make_secure_node()` wrapping applies.

**Three execution tiers** (when to use which):

| Tier | Node type | Use case | Durability | LLM calls |
|:-----|:---------|:---------|:-----------|:----------|
| **Synchronous** | `type: llm` | Single LLM call within graph | None (in-request) | Router direct |
| **Sandbox** | `type: platform` / `worker_execute_code` | Data transform, aggregation | None (fire-and-forget) | None (pure compute) |
| **Durable** | `type: platform` / `worker_start_workflow` | Batch LLM, long-running, retryable | Temporal checkpointing | Worker → Router callback |

**Token flow for callbacks**:
1. Graph node gets attenuated token: `worker:execute`
2. Worker receives this token, further attenuates for callback: `router:execute_node` + original tenant binding
3. Router validates callback token — ensures it was issued by this Router instance (provenance chain)
4. Each callback LLM call is rate-limited under the original tenant's quotas

## 3. Config Architecture

### Three-level config hierarchy

```yaml
router:
  graph:
    template: retrieval_augmented    # Built-in template (expands to nodes/edges)

    # Level 1: Graph-wide defaults
    config:
      max_retries: 2
      timeout: 300
      default_model: openai/gpt-5-mini
      default_model_secret_ref: CU_ROUTER_DEFAULT_KEY

    # Level 2: Per-node definitions (inline or from template)
    nodes:
      - name: generator
        type: llm
        model: anthropic/claude-sonnet-4-20250514    # overrides default_model
        prompt_ref: custom_generate_prompt
        config:                              # Level 3: Per-node config
          temperature: 0.7
          max_tokens: 4000
          state_input_key: context
          state_output_key: response

    # Level 2: Edge definitions (inline or from template)
    edges:
      - from: __start__
        to: intent_classifier
      - from: generator
        to: __end__
```

### Config resolution order

```
Per-node config  →  Graph-wide config  →  Template defaults  →  Router defaults
(most specific)                                                  (least specific)
```

Example: `model` resolution:
1. Node specifies `model: anthropic/claude-sonnet-4-20250514` → use it
2. Node doesn't specify model → check `config.default_model`
3. No default_model → check template default
4. No template → Router global default from `RouterConfig`

### Template override mechanism

Built-in templates expand to full node/edge definitions. Consumer projects can override individual nodes **without redefining the entire graph**:

```yaml
router:
  graph:
    template: retrieval_augmented
    overrides:
      # Override only the generator node — keep everything else from template
      generator:
        model: anthropic/claude-sonnet-4-20250514
        config:
          temperature: 0.9
      # Override retriever config
      retriever:
        config:
          top_k: 20
          rerank: false
```

The compiler:
1. Loads the template's default nodes/edges
2. Applies overrides (deep merge per-node)
3. Compiles the merged result

### State routing config

Every node defines how it reads from and writes to state:

```yaml
config:
  state_input_key: products           # read state["products"] as input
  state_output_key: results           # write output to state["results"]
  state_input_mapping:                # or fine-grained mapping
    query: "state.user_query"
    context: "state.retrieved_docs"
  state_append: true                  # append to list vs replace
```

This replaces hardcoded `CustomGraphState` keys. State becomes a generic dict with keys defined by the manifest.

## 4. Template Evolution: Separate → Unified

### Phase A (current plan): Separate templates

Initially, RAG and SQL Analytics migrate as separate templates to validate the compiler:

**`rag_retrieval` template:**
```
intent(llm) → retrieve(internal:brain_search) → ground(llm)
  → generate(llm) → reflect(llm) → [retry | done]
  → suggest(llm) → memory_save(internal:brain_memory) → __end__
```

**`sql_analytics` template:**
```
plan(llm) → execute(tool:federated_sql) → verify(llm)
  → [retry | success] → visualize(llm) → __end__
```

### Phase B (target state): Unified `retrieval_augmented`

Once separate templates work, merge into a single universal template with pluggable data sources.

**Key insight**: RAG and SQL Analytics are the same abstract pipeline:

```
understand_intent → fetch_data(source[]) → validate → synthesize → verify → format
```

| Step | RAG today | SQL today | Unified |
|:-----|:---------|:---------|:--------|
| Understand | intent classifier | SQL planner | **`intent_analyzer`** — determines which sources to query and how |
| Fetch | brain_search (vector) | execute_sql (federated) | **`data_sources[]`** — pluggable, parallel |
| Validate | grounding | query verification | **`validator`** — configurable per source type |
| Synthesize | — | — | **`synthesizer`** — merges results from multiple sources |
| Generate | generator | — | **`generator`** — produces final response |
| Verify | reflector | verifier | **`verifier`** — quality check with retry loop |
| Format | suggestion | visualizer | **`formatter`** — adaptive output (markdown / chart / table / JSON) |

#### Unified template manifest

```yaml
router:
  graph:
    template: retrieval_augmented

    # Pluggable data sources — agent decides which to query based on intent
    data_sources:
      - name: knowledge_base
        type: platform
        tool_binding: brain_search
        description: "Semantic search over project knowledge base"
        config:
          top_k: 10
          similarity_threshold: 0.7
          collection: default
          rerank: true

      - name: operational_data
        type: federated                    # federated — SQL runs in consumer project
        tool_binding: execute_sql
        description: "Query operational database for analytics"
        config:
          read_only: true
          max_rows: 500
          schema_description_ref: db_schema

      - name: product_catalog
        type: federated
        tool_binding: search_products
        description: "Search product catalog by filters"
        config:
          timeout: 30

      - name: knowledge_graph
        type: platform
        tool_binding: brain_kg_query
        description: "Entity relationship queries"
        config:
          depth: 2

    # Pipeline feature toggles
    pipeline:
      memory: true                    # conversation context (brain_memory_read/write)
      intent_classification: true     # determine which sources to query
      multi_source: true              # fan-out to multiple sources + synthesize
      reflection: true                # retry with refined query if insufficient
      verification: true              # verify response quality
      suggestions: true               # follow-up question suggestions
      visualization: auto             # auto | always | disabled | per_source

    # Output
    output:
      format: adaptive                # adaptive | markdown | json | structured
      include_sources: true           # cite which data sources contributed
      include_confidence: false       # show confidence scores
```

#### How multi-source works

1. **Intent analysis**: LLM determines which `data_sources` to query based on user message + source descriptions:
   ```
   User: "How many patients with diagnosis X visited last month, 
          and what does the protocol say about this diagnosis?"
   
   Agent intent: 
     → operational_data (SQL query for visit stats)
     → knowledge_base (protocol document search)
   ```

2. **Parallel fan-out**: Compiler generates a `Send()` fan-out to selected sources. Each source runs independently (federated SQL goes to project via BiDi, Brain search runs internally).

3. **Synthesize**: LLM receives results from all sources, merges into unified response. Handles cases where sources give conflicting information.

4. **Format**: Adapts output — tabular data gets table/chart formatting, text gets markdown, mixed gets both.

#### Fan-out/fan-in implementation

LangGraph natively supports this via `Send()`:
```python
# Compiler generates this from data_sources config
def route_to_sources(state):
    intent = state["intent"]
    selected = intent["selected_sources"]  # from intent_analyzer
    return [Send(source_name, state) for source_name in selected]
```

Each data source is a separate node. Results collected via `state_append: true` into `state["source_results"]`. Synthesizer reads all results.

#### Consumer project examples

**Only knowledge base (simple RAG):**
```yaml
data_sources:
  - name: docs
    type: platform
    tool_binding: brain_search
pipeline:
  multi_source: false
  visualization: disabled
```

**SQL + knowledge base (analytics + context):**
```yaml
data_sources:
  - name: database
    type: federated
    tool_binding: execute_sql
  - name: docs
    type: platform
    tool_binding: brain_search
pipeline:
  visualization: auto
```

**Full commerce integration (products + knowledge + federated catalog):**
```yaml
data_sources:
  - name: product_knowledge
    type: platform
    tool_binding: brain_search
    config:
      collection: products
  - name: catalog
    type: federated
    tool_binding: search_products
  - name: analytics
    type: federated
    tool_binding: execute_sql
pipeline:
  visualization: auto
  suggestions: true
```

## 5. Execution Steps (Embedded ToDo)

> [!CAUTION]
> **Security by Construction**: The compiler is physically incapable of producing an unsecured graph. `build_custom_graph()` wraps **every** node with `make_secure_node()` unconditionally — there is no code path, flag, or configuration that bypasses this. Token attenuation, provenance tracking, and prompt integrity verification are not opt-in features; they are structural properties of graph compilation. A graph or plugin that exists in the system is, by definition, secured.

### Phase 1: Core Node Executors
- [x] **1.1** `make_llm_node()` — real LLM call via `model_registry.create_llm()`. Config: model, prompt_ref, response_format, temperature, max_tokens, state_input_key, state_output_key. Token attenuated to `shield:secrets:read:{tenant}/api_keys/{ref}`.
- [x] **1.2** `make_federated_node()` — real federated tool call via `stream_executor_manager.execute()`. Config: tool_binding, timeout, state_input_key, state_output_key. Token attenuated to `tool:{binding}` with shortened TTL.
- [x] **1.3** `make_platform_node()` — platform service call. Dispatches to registered platform tool executor based on `tool_binding` prefix (`brain_*`, `shield_*`, `zero_*`, `worker_*`). Token attenuated to the tool's declared scope (e.g. `brain:read` for `brain_search`, `worker:execute` for `worker_start_workflow`). Config: per-tool validated schema.
- [x] **1.4** **AG-UI event emission**: All compiled node executors emit standard `BrainEvent` events — `node_start`/`node_end` in `secure_node.py` (wraps all nodes); `tool_start`/`tool_end`/`tool_error` in `federated.py` and `platform.py`; `llm_start`/`llm_end`/`llm_error` in `llm.py`. No new event types — reuse existing `BrainEvent` protocol. *(2026-04-16)*
- [x] **1.5** **Langfuse callback injection**: `agent.py` already passes `config["callbacks"]` to `graph.ainvoke()` and `graph.astream_events()` via `prepare_execution()`. Unified — no per-graph custom code. *(Already implemented)*
- [x] **1.6** **Zero session cleanup**: `agent.py` (ExecuteAgent + StreamAgent) and `node.py` (ExecuteNode) all have `cleanup_zero_session` in `finally` blocks checking `pii_masking` on project config. *(Already implemented)*
- [x] **1.7** **Error contracts per node type**: Define typed exception hierarchy — `LLMExecutionError`, `FederatedToolTimeout`, `PlatformServiceError` (all under `ContextUnityError`). All compiled node failures propagate as typed exceptions — never silently swallowed.
- [x] **1.8** **Security invariant test**: Assert that `build_custom_graph()` with ANY valid manifest always produces nodes wrapped by `make_secure_node()`. No unwrapped node can exist.
- [x] **1.9** Tests: RED → GREEN for each node type, including token attenuation verification, event emission, and error propagation.

**Cleanup note**: Legacy `make_tool_node()` removed. `type: tool` manifests now route through `make_federated_node()` (backward compatible). PinkPony-specific fields (`raw_items`, `posts`) removed from `CustomGraphState`.

### Phase 2: Platform Tool Registry
- [x] **2.1** Create `PlatformToolRegistry` — maps `tool_binding` → `(executor_fn, config_schema: BaseModel, required_scopes: list[str])`. Each registration includes its token scope.
- [x] **2.2** Register Brain tools (brain_search, brain_memory_read/write, brain_blackboard_write/read, brain_kg_query, brain_upsert).
- [x] **2.3** Register Shield tools (shield_scan, shield_evaluate_policy, shield_check_compliance, shield_record_audit, shield_encrypt, shield_decrypt).
- [x] **2.4** Register Zero tools (zero_anonymize, zero_deanonymize, zero_scan_pii, zero_process_prompt).
- [x] **2.5** Register Worker tools (worker_start_workflow, worker_get_status, worker_execute_code, worker_register_schedules).
- [x] **2.6** Register `language_tool` — text utilities (local, no gRPC). No token scope required.
- [x] **2.7** Implement `Router.ExecuteNode` gRPC endpoint — allows Worker workflows to call back Router for LLM execution (see §2.2). Scope: `router:execute_node`. *(Fixed in audit session 2026-04-16: broken lookup + bare exceptions → `_extract_graph_key()` + `ConfigurationError`/`SecurityError`)*
- [x] **2.8** Implement `router_callbacks` manifest support — workflow definitions can declare which Router node configs they're allowed to invoke. *(Fixed in audit: `_project_router_callbacks` dict persisted during `RegisterManifest`, fail-closed authorization in `ExecuteNode`)*
- [x] **2.9** Config validation at registration time — Pydantic schema enforcement with clear error messages. Fail-closed.
- [x] **2.10** Tests for each platform tool with config edge cases and token scope verification.
- [x] **2.11** **Proto: `Router.ExecuteNode` RPC** — add to `router.proto`. Rebuild stubs. *(Already present in `router.proto:112`)*

**Security DoD (Phase 2)**: ✅ Platform tool configs hardened with `frozen=True`, `extra="forbid"`, `Literal` constraints, regex validation on `key_ref`/`policy_ref`. All 16 models fully hardened.

### Phase 3: Config Resolution & State Routing
- [x] **3.1** Implement 3-level config hierarchy: per-node → graph-wide → Router defaults.
- [x] **3.2** Implement `state_input_key` / `state_output_key` routing — replace hardcoded `CustomGraphState`.
- [x] **3.3** State uses `dynamic: dict[str, Any]` in TypedDict — preserves LangGraph channel reducers.
- [x] **3.4** Implement `state_input_mapping` for fine-grained multi-key input to nodes.
- [x] **3.5** **Atomic graph hot reload**: Compile new graph first → swap in `graph_registry` only on success → deregister old only after swap.
- [x] **3.6** Tests for config resolution, state routing, validation, and atomic swap.
- [x] **3.7** Memory injection (pipeline: memory: true) — auto-injects `_memory_load`/`_memory_save` platform nodes.
- [x] **3.8** Cycle detection (DFS-based, rejects back-edges unless max_retries set).
- [x] **3.9** Provenance HMAC signing (per-graph structural identity).

**Security DoD (Phase 3)**: ✅ M1.4 (provenance HMAC). Memory depth fail-closed validation. `_memory_load`/`_memory_save` in RESERVED_NODE_NAMES. ExperienceLookupConfig/GraphPipelineConfig hardened.

### Phase 4: Template System (Separate Templates)

**Resolved decisions:**
- `_trace` node: platform node calling `brain_upsert` (same pattern as `_memory_save`)
- Prompt parameterization: `str.format_map()` with `ctx_` prefix convention (no Jinja2 dep)

#### 4.A Template Loader (TDD)
- [x] **4.1** RED: `load_template("rag_retrieval")` returns dict with `nodes`, `edges`, `defaults`, `config`
- [x] **4.2** RED: `load_template("nonexistent")` raises `ConfigurationError`
- [x] **4.3** GREEN: Create `compiler/template_loader.py`:
  - `TemplateDefinition` Pydantic model (`frozen=True`, `extra="forbid"`)
  - Template discovery via `importlib.resources` from `cortex/templates/{name}.yaml`
  - Schema validation at load time (fail-closed)
- [x] **4.4** RED: `TemplateDefinition` rejects extra fields, unknown node types, unbounded values
- [x] **4.5** GREEN: Pydantic models with full hardening (`TemplateNode`, `TemplateEdge`, `TemplateDefaults`, `TemplateConfig`)

#### 4.B Override Merge (TDD)
- [x] **4.6** RED: `merge_overrides(template, overrides)` replaces node config while keeping other nodes intact
- [x] **4.7** RED: Overrides for nonexistent nodes raise `ConfigurationError`
- [x] **4.8** RED: Override cannot change node `type` (security — prevents `platform` → `federated` escalation)
- [x] **4.9** GREEN: `merge_overrides()` with per-node deep merge, unknown node rejection, type lock

#### 4.C Builder Integration (TDD)
- [x] **4.10** RED: `build_from_template("rag_retrieval")` produces compiled graph
- [x] **4.11** GREEN: Integrate template expansion into `builder.py` (`build_from_template()` → load → merge → compile)
- [x] **4.12** RED: `_trace` terminal node auto-injected before `__end__` (6 tests)
- [x] **4.13** GREEN: `_trace` platform node injection (brain_upsert with `token_usage`, `timing_ms`, `tool_calls`, `security_flags`)
- [x] **4.14** ADD `_trace` to `RESERVED_NODE_NAMES`

#### 4.D RAG Template + Prompts
- [x] **4.15** Create `cortex/templates/` directory
- [x] **4.16** Create `rag_retrieval.yaml` (6 nodes, 8 edges — declarative equivalent of graph.py)
- [x] **4.17** Auto-discovery: RAG prompts registered from `cortex/prompting/` at module load time (9 built-in prompts)
- [x] **4.18** RED: `resolve_prompt_ref("rag_intent")` returns prompt string (7 tests)
- [x] **4.19** GREEN: Prompt resolver — registry lookup + `str.format_map()` with `ctx_` prefix + _SafeFormatMap fail-closed
- [x] **4.20** RED: Missing prompt → `ConfigurationError`, missing `ctx_` variable → `ConfigurationError`, non-ctx_ vars → blocked

#### 4.E Registration + Verification
- [x] **4.21** RED: `_register_graph()` with `template: "yaml:rag_retrieval"` succeeds (6 tests — routing, overrides, atomic safety)
- [x] **4.22** GREEN: Registration mixin routes `yaml:` prefix manifests through `build_from_template()` (atomic compile-first-then-swap)
- [x] **4.23** `uv run ruff check .` — zero warnings
- [x] **4.24** `uv run pytest services/router/tests/unit/ -x -q` — 512 passed
- [x] **4.25** Security audit: all Pydantic models `frozen=True` + `extra="forbid"` + `Literal`; node name regex; secret_ref traversal prevention; unsafe override key rejection; ValueError → ConfigurationError in registration
- [x] **4.26** Exception audit: no bare `except Exception` in new code; `ValueError` only inside Pydantic `field_validator` (correct pattern)

**✅ Phase 4 COMPLETE** — Template System fully operational.

**Security DoD (Phase 4)**: M3.4 (ManifestGraphSchema Pydantic), M8.1 (immutable node flag), M8.2 (mandatory edge flag), M8.3 (policy-enforced PII). See [Security Mitigation](./done/high_security_mitigation.md).

### Phase 5: Router Platform Tools + Internal Graph Migration

All domain node implementations (RAG, SQL) become `router_*` platform tools in `PlatformToolRegistry`. Each node's business logic (taxonomy enrichment, citation formatting, JSON parsing, retrieval pipeline, etc.) is preserved — only the graph wiring is replaced by YAML templates.

#### 5.A Registry Infrastructure (TDD)
- [x] **5.1** Add `"router_"` to `_KNOWN_PREFIXES` in `platform_registry.py`.
- [x] **5.2** Create `platform_tools/router.py` — register 8 RAG + 3 SQL node functions as `router_*` platform tools with Pydantic config schemas (`frozen=True`, `extra="forbid"`) and `router:execute` scope.
- [x] **5.3** Executor adapter: wrap existing `(state: AgentState) → dict` functions into `(state, validated_config) → dict` contract. Config overrides merged into state for backward compat.
- [x] **5.4** Tests: RED → GREEN for each router tool — registration, config validation, scope check, execution.

#### 5.B Template Migration (TDD)
- [x] **5.5** Update `rag_retrieval.yaml` to v2.0 — all 8 nodes `type: platform` with `tool_binding: router_*` and `output_mode: direct`. Added `output_mode` support to `make_platform_node()` for direct state mutation passthrough. Added `_SELF_HOSTED_PREFIXES` to `validation.py` for `router_`/`language_` tools.
- [x] **5.6** Create `sql_analytics.yaml` v1.0 + `platform_tools/router_sql.py` — 4 SQL nodes (`plan`, `execute_sql`, `verify`, `visualize`) as `router_sql_*` platform tools with retry loop edges. Separate file to respect 400-line limit.
- [x] **5.7** Confirm override mechanism: model swap, retrieval config change, prompt override, tool_binding swap. Security invariants verified: type escalation blocked, phantom node blocked, unsafe key rejected.
- [x] **5.8** Tests: 9 override tests + 8 template compilation + 2 direct output mode + 13 SQL template = 32 new tests. Total suite: 448 passed.

#### 5.C Wiring Cleanup ✅

- [x] **5.9** Dispatcher already routes through `build_from_template()` (done in Phase 5b).
- [x] **5.10** `_register_graph()` now uses YAML-first alias map (`_yaml_template_aliases`) for `rag_retrieval`, `sql_analytics`, `enricher`, `news_pipeline`, `rlm_bulk_matcher`. Imperative builders kept for `gardener`, `dispatcher`, `news_engine`.
- [x] **5.11** Imperative wiring files (`graph.py`, `routing.py`, `agents.py`, `builder.py`) already deleted in earlier phases.
- [x] **5.12** `BUILTIN_AGENTS` cleared — stale entries (pointing to deleted `rag_retrieval.agents`) removed.
- [ ] **5.13** **View dashboard visibility**: compiled graph topology from stored manifest metadata. Expose via Admin gRPC. (Deferred — requires view dashboard.)
- [x] **5.14** Full Router test suite passes: 517 tests, zero regressions.
- [x] **5.15** Architectural isolation verified.

#### 5.C.R Node Logic Relocation ✅

Node business logic files relocated from legacy `rag_retrieval/` and `sql_analytics/` directories to their canonical home alongside the platform tools that consume them:

**Relocated:**
- `rag_retrieval/{extract,intent,retrieve,grounding,generate,reflect,suggest,no_results,memory}.py` → `compiler/platform_tools/_impl/rag/`
- `sql_analytics/{helpers,pii,schemas,state}.py` + `sql_analytics/nodes/{planner,executor,verifier,visualizer,trace}.py` → `compiler/platform_tools/_impl/sql/`

**Cleanup:** Old `rag_retrieval/` and `sql_analytics/` directories deleted entirely (no backward-compat stubs). All relative imports converted to absolute. Docstring examples updated.

**Import updates:** Platform tools (`router.py`, `router_sql.py`) and tests updated to import from `_impl/`.

- [x] 517 tests passing, zero regressions
- [x] `ruff check` clean, `ruff format` clean

**Security DoD (Phase 5)**: All router tools have `required_scopes: ["router:execute"]`. Config schemas use `frozen=True` + `extra="forbid"`. No bare `except Exception` in adapters. Token attenuation preserved via `make_secure_node()`. M2.1–M2.5, M7.4, M10.3 enforced. See [Security Mitigation](./done/high_security_mitigation.md).

### Phase 5e: Platform Tools Restructuring

**Problem**: The current `platform_tools/` directory inherited the old monolithic graph layout. Files were moved without rethinking their purpose. Concrete violations:

1. **Locale-specific string in platform code**: `visualizer.py` line 381 hardcodes `"Висновок"` (Ukrainian for "Conclusion") as a string match for component ordering. Platform code must be language-agnostic — component ordering should be driven by `type` field or consumer-provided config, never by locale-specific content matching.
2. **Federated tool masquerading as platform tool**: `executor.py` receives `sql_tool: BaseTool` from the consumer (e.g., NSZU provides DB access). This is a federated tool handler — the consumer owns the database. It should not be inside `platform_tools/`.
3. **Graph state in platform tools**: `state.py` (`SqlAnalyticsState`) and `schemas.py` (`SqlAnalyticsStateUpdate`) define the graph's state shape. Graph state is a graph-level concern, not a tool concern.
4. **Duplicate functionality**: `trace.py` is an SQL-specific copy of the generic `reflect.py` platform tool. Only difference: hardcoded `agent_id: "sql_analytics"` and extra metadata fields. Should be unified.
5. **PII wrapper in wrong location**: `pii.py` wraps Zero service calls. PII is Zero's responsibility — it's already available as a service tool in manifests. No separate platform wrapper needed.
6. **`_impl/` naming**: vague Java-ism that communicates nothing about contents.

**Goal**: Each platform tool file is self-contained (config + registration + logic). Only genuinely domain-specific nodes get subdirectories. Generic capabilities are top-level and reusable by any project.

#### Target structure

```
platform_tools/
  __init__.py            # PlatformToolRegistry bootstrap

  # ── Universal tools (self-contained: config + registration + adapter + logic) ──
  extract.py             # router_extract_query — parse user input from messages
  intent.py              # router_detect_intent — intent classification/routing
  retrieve.py            # router_retrieve — document retrieval from Brain
  generate.py            # router_generate — LLM response with context
  ground.py              # router_ground — native search grounding
  reflect.py             # router_reflect — execution trace to Brain (absorbs sql/trace.py)
  suggest.py             # router_suggest — follow-up suggestions
  no_results.py          # router_no_results — empty-result handling
  visualize.py           # router_visualize — generic: data → LLM → UI components
  rlm.py                 # router_rlm_process — large-context processing
  content.py             # router_summarize, router_translate, etc.

  # ── SQL-specific (only what's genuinely SQL query planning/verification) ──
  sql/
    __init__.py          # SQL tool configs + registration
    planner.py           # router_sql_plan (schema + question → SQL via LLM)
    verifier.py          # router_sql_verify (result validation via LLM)
    helpers.py           # SQL parsing internals (extract_json, validate_sql_syntax)
```

#### What moves and why

| File | Current | Target | Reason |
|------|---------|--------|--------|
| RAG logic (`extract.py`, `intent.py`, etc.) | `_impl/rag/` | Top-level `platform_tools/` | Not RAG-specific — universal pipeline primitives. Each file becomes self-contained (merges config+adapter from old `router.py`). |
| `visualizer.py` | `_impl/sql/` | Top-level `visualize.py` | Data→LLM→components is generic. Remove `"Висновок"` hardcode — ordering by `type` field or consumer config. |
| `trace.py` | `_impl/sql/` | **Delete** — absorbed by `reflect.py` | Identical to generic reflect with hardcoded `agent_id`. Add configurable metadata fields to `reflect.py` instead. |
| `executor.py` | `_impl/sql/` | **Remove from platform_tools** — federated | Consumer provides DB. Registered as federated tool in SQL template YAML. |
| `pii.py` | `_impl/sql/` | **Remove from platform_tools** | Zero service tool — already in manifest. SQL nodes call Zero tools directly. |
| `state.py` + `schemas.py` | `_impl/sql/` | `cortex/states/sql.py` or alongside template | Graph state ≠ tool. |
| `planner.py`, `verifier.py`, `helpers.py` | `_impl/sql/` | `platform_tools/sql/` | Genuinely SQL-specific (schema-to-SQL, SQL verification). |
| `_impl/` directory | exists | **Delete** | Replaced by meaningful names (`sql/`). |

#### Checklist

- [x] **5e.1** Merge each RAG logic file with its corresponding config+adapter from `router.py` into self-contained top-level files: `extract.py`, `intent.py`, `retrieve.py`, `generate.py`, `ground.py`, `reflect.py`, `suggest.py`, `no_results.py`.
- [x] **5e.2** Extract visualizer into generic `visualize.py`. Remove `"Висновок"` hardcode — ordering driven by component `type` field or consumer-supplied `component_order` config.
- [x] **5e.3** Absorb `sql/trace.py` into `reflect.py` — add configurable `metadata_fields` to `ReflectConfig` for domain-specific trace data (SQL query text, format, etc.).
- [x] **5e.4** Remove `executor.py` from `platform_tools/` — becomes a federated tool handler in the SQL template YAML. Consumer registers `execute_sql` binding.
- [x] **5e.5** Remove `pii.py` from `platform_tools/` — SQL nodes import `PiiSession` from Zero service toolkit or use Zero tools directly via manifest.
- [x] **5e.6** Move `state.py` + `schemas.py` to `cortex/states/sql.py` (graph-level concern).
- [x] **5e.7** Create `platform_tools/sql/` with only: `planner.py`, `verifier.py`, `helpers.py`.
- [x] **5e.8** Delete `_impl/` directory entirely.
- [x] **5e.9** Delete old `router.py` (split into individual files) and `router_sql.py` (split into `sql/` + generic `reflect`/`visualize`).
- [x] **5e.10** Update all imports: platform tools, tests, YAML templates.
- [x] **5e.11** Full test suite passes. `ruff check` + `ruff format` clean.
- [x] **5e.12** Update `graphs/__init__.py` docstring with final directory tree.

**Security DoD (Phase 5e)**: No change to security surface — restructuring only. All tools retain `required_scopes: ["router:execute"]`, `frozen=True`, `extra="forbid"`. Zero platform boundary violations resolved (no domain words in platform code).

**Dependency**: Independent — can execute before or after Phase 8.

### Phase 5d: RLM Platform Tool + Commerce Matcher Migration

**Problem**: The RLM (Recursive Language Model) capability currently lives entirely inside `commerce/matcher/rlm_bulk/` — 10 files, ~53kB of code, tightly coupled to commerce BiDi calls (`export_unmatched_products`, `export_site_products`, `bulk_link_products`, `report_matcher_progress`). This makes RLM unusable for any other project or task (taxonomy classification, bulk dedup, large-scale analysis). The `RLMLLM` provider (`modules/models/llm/rlm.py`) is already universal, but the **graph-level integration** is commerce-only.

**Goal**: Extract RLM as a universal platform tool (`router_rlm_process`), create a reusable `rlm_bulk_matcher.yaml` template, and migrate the commerce matcher to use both — while preserving exact current behavior throughout.

#### Architecture: What moves where

```
BEFORE (all in commerce/matcher/rlm_bulk/):
  node.py          → brand-by-brand BiDi loop + RLMBulkMatcher calls
  matcher.py       → 3-stage pipeline (exact → normalized → RLM)
  bidi.py          → commerce-specific BiDi client
  stages.py        → deterministic matching (EAN, SKU, Gardener fields)
  prompts.py       → product matching prompts
  parser.py        → RLM response parsing → ProductMatch extraction
  fallback.py      → chunked fallback when RLM unavailable
  types.py         → ProductMatch, BulkMatchResult
  utils.py         → slim_products serialization

AFTER:
  Platform layer (router — zero commerce imports):
    platform_tools/router_rlm.py   → router_rlm_process tool
                                     (wraps model_registry.create_llm("rlm/..."))
                                     Config: rlm_environment, max_iterations, max_timeout,
                                     task_type, custom_tools_schema
    templates/rlm_bulk_matcher.yaml → template with federated + platform nodes

  Domain layer (commerce — stays in commerce/matcher/):
    rlm_bulk/bidi.py         → STAYS (commerce federated tool handlers)
    rlm_bulk/stages.py       → STAYS (commerce deterministic matching)
    rlm_bulk/prompts.py      → STAYS (commerce matching prompt assembly)
    rlm_bulk/parser.py       → STAYS (commerce RLM response → ProductMatch)
    rlm_bulk/matcher.py      → REFACTORED: delegates LLM call to router_rlm_process
    rlm_bulk/node.py         → REFACTORED: brand-by-brand loop uses federated tools
    rlm_bulk/types.py        → STAYS
    rlm_bulk/utils.py        → STAYS
    rlm_bulk/fallback.py     → STAYS
```

#### Migration strategy: 3 stages (backward-compatible at every step)

**Stage 1: Extract `router_rlm_process` platform tool (Router-side)**

The platform tool wraps `model_registry.create_llm("rlm/...")` with a standardized interface. It does NOT know about products, matching, or commerce — it's a generic "run RLM with these items and this prompt" capability.

```python
# platform_tools/router_rlm.py
class RLMProcessConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rlm_environment: str = "docker"    # local | docker | modal | prime
    max_iterations: int = Field(default=15, ge=1, le=50)
    max_timeout: float = Field(default=300.0, ge=10, le=3600)
    task_type: str = "matching"        # matching | classification | dedup | analysis
    verbose: bool = False

@registry.register("router_rlm_process", ...)
async def execute_rlm_process(state, config: RLMProcessConfig) -> dict:
    # 1. Read items from state (state["items_a"], state["items_b"])
    # 2. Read prompt from state (state["rlm_prompt"])
    # 3. Create RLM model via model_registry.create_llm("rlm/...", environment=...)
    # 4. Execute with custom_tools = items as Python variables
    # 5. Return raw RLM output in state["rlm_result"]
```

**Stage 2: Create `rlm_bulk_matcher.yaml` template (Router-side)**

The template orchestrates the flow: federated data fetching → deterministic pre-matching → RLM deep matching → federated result upload. The brand-by-brand iteration stays in the orchestrating node.

```yaml
name: rlm_bulk_matcher
version: "1.0"
description: >
  Brand-by-brand bulk product matcher using deterministic stages + RLM.

defaults:
  model: rlm/gpt-5-mini

nodes:
  - name: fetch_brands
    type: federated
    tool_binding: export_matcher_brands

  - name: iterate_brands
    type: federated
    tool_binding: run_brand_matching_loop
    # This is the orchestrator — runs per-brand:
    # 1. fetch supplier/site products (federated)
    # 2. run exact+normalized stages (local deterministic)
    # 3. call router_rlm_process (platform tool)
    # 4. upload results (federated)

  - name: aggregate_results
    type: federated
    tool_binding: report_final_stats

edges:
  - from: __start__
    to: fetch_brands
  - from: fetch_brands
    to: iterate_brands
  - from: iterate_brands
    to: aggregate_results
  - from: aggregate_results
    to: __end__
```

**Stage 3: Refactor `RLMBulkMatcher.match_all()` to delegate to `router_rlm_process` (Commerce-side)**

Currently `matcher.py` calls `model_registry.create_llm("rlm/...")` directly. After migration, it calls `router_rlm_process` via the platform tool registry, gaining:
- Token scope enforcement (`router:execute` verified)
- Immutable config validation (frozen Pydantic)
- Observability (trace injection, token tracking)
- Config hierarchy (per-node model override via manifest)

The BiDi brand loop (`node.py`) becomes a federated tool handler that the consumer project registers. The loop logic stays identical — only the entry point changes from direct graph execution to federated tool invocation.

#### Checklist

**Stage 1: Platform Tool (Router)** ✅
- [x] **5d.1** Created `platform_tools/router_rlm.py` with `RLMProcessConfig` (frozen, forbid, bounded fields: `max_output_tokens` 64–200k, `temperature` 0–2, `confidence_threshold` 0–1, `reasoning_effort` enum).
- [x] **5d.2** Registered `router_rlm_process` in `PlatformToolRegistry` with `required_scopes: ["router:execute"]`.
- [x] **5d.3** Executor: reads `state[custom_tools_key]` for items, `state["rlm_prompt"]` for prompt, delegates to `model_registry.create_llm("rlm/...")`. Writes `state[output_key]` with response + usage stats.
- [x] **5d.4** `router_` self-hosted prefix validated — skips service dependency check.
- [x] **5d.5** 31 tests (RED→GREEN): config validation (7), registration (4), config schema validation (3), scope enforcement (3), executor contract (7), template loading (7).
- [x] **5d.6** Missing model → `PlatformServiceError`; unexpected errors wrapped in `PlatformServiceError`.

**Stage 2: Template (Router)** ✅
- [x] **5d.7** Created `cortex/templates/rlm_bulk_matcher.yaml` — 3 nodes (fetch_brands, iterate_brands, aggregate_results).
- [x] **5d.8** Template compilation verified via test.
- [x] **5d.9** Added to `builtin_graphs` in `dispatcher.py` and `_yaml_template_aliases` in `registration.py`.
- [x] **5d.10** 7 template tests: loading, node count, node names, tool bindings, federated types, edges, config.

**Stage 3: Commerce Delegation (done together with extension migration)**
- [x] **5d.11** `RLMBulkMatcher.match_all()` already uses `RouterClient.execute_node(graph="rlm_bulk_matcher", node="rlm_process")`. Fixed security bugs: raw `tenant_id` string replaced with `mint_client_token()`, `tenant_id` removed from state payload (SPOT). *(2026-04-16)*
- [x] **5d.12** Created `node.py` — `rlm_bulk_match_node` is a re-export alias of `handlers.run_brand_matching_loop` (already `@federated_tool` registered). Fixes broken `__init__.py` import. *(2026-04-16)*
- [x] **5d.13** Commerce manifest has `rlm_bulk_matcher` graph entry (was already partially present). Completed: *(2026-04-16)*
  - Added `ManifestFederatedToolBinding` model to `core.manifest.models` (avoids cross-layer import)
  - Added `federated_tools: dict[str, ManifestFederatedToolBinding]` to `RouterGraph` (was `extra="forbid"`, missing field caused `ValidationError`)
  - Fixed duplicate `secrets` block in commerce manifest (merged into one canonical block)
  - Manifest now parses cleanly via `ContextUnityProject.model_validate()` with `federated_tools` and `router_callbacks` intact
  - 4 RED→GREEN tests in `TestRouterGraphFederatedTools`: field acceptance, handler preservation, default empty dict, router_callbacks round-trip

- [x] **5d.14** `create_rlm_bulk_matcher_subgraph()` created in `node.py` — dispatches to `rlm_bulk_matcher` graph via `RouterClient.execute_agent()` with minted token. No `tenant_id` in payload. *(2026-04-16)*
- [x] **5d.15** 7 TDD tests (RED→GREEN): execute_node delegation, minted token contract, SPOT payload check, node.py importable, ToolRegistry registration, backward-compat entrypoint importable, entrypoint dispatch. Fixed stale `export_unmatched_products` import in handlers.py. *(2026-04-16)*


**RLM for other use cases (unlocked by Stage 1)**
- [ ] **5d.16** (Future) Taxonomy classification template: `bulk_classifier.yaml` using `router_rlm_process` + `RLMContextHandler.prepare_taxonomy_classification_prompt()`.
- [ ] **5d.17** (Future) Entity deduplication template: `entity_dedup.yaml` using `router_rlm_process` with custom dedup prompts.

**Security DoD (Phase 5d)**:
- `router_rlm_process` requires `router:execute` scope
- Config schema: `frozen=True`, `extra="forbid"`, bounded `max_iterations` (1-50), bounded `max_timeout` (10-3600)
- RLM environment validated against whitelist (`local`, `docker`, `modal`, `prime`)
- No commerce imports in `platform_tools/router_rlm.py`
- Federated tools scoped per-graph (matcher BiDi tools not visible to gardener graph)

**Dependency**: Stage 1-2 (Router-side) can proceed immediately. Stage 3 requires Phase 8 (multi-graph manifest) for the full federated tool scoping. Can start Stage 3 with backward-compatible imperative wiring before Phase 8 lands.

### Phase 6: Unified `retrieval_augmented` Template
- [x] **6.1** Design `data_sources[]` schema — `DataSourceDefinition(type, binding, description, config)` with `type: Literal["vector", "sql", "federated"]`, bounded fields, `frozen=True`, `extra="forbid"`. 7 Pydantic validation tests.
- [x] **6.2** Implement `intent_analyzer` node — LLM receives user query + data source descriptions → outputs `selected_sources[]`.
- [x] **6.3** Implement fan-out compiler — generates LangGraph `Send()` calls for parallel source execution.
- [x] **6.4** Implement `synthesizer` node — LLM merges results from multiple data sources into unified response.
- [x] **6.5** Implement `pipeline` feature toggles — `PipelineToggles(memory, reflection, verification, visualization, suggestions)` as frozen Pydantic model in `TemplateConfig`. Projects toggle stages via manifest config. 5 model tests + 3 integration tests.
- [x] **6.6** Implement `formatter` node — `router_format_output` platform tool. Auto-detects format (table/markdown/json) from intermediate_results, formats tabular data as markdown tables, adds source citations. Registered in `PlatformToolRegistry`, wired in template between reflect → format_output → __end__.
- [x] **6.7** `retrieval_augmented.yaml` template complete — 12 nodes (8 RAG + 4 SQL), conditional intent routing, pipeline toggles. E2E compilation verified (7 tests). Replaces both `rag_retrieval.yaml` and `sql_analytics.yaml`.
- [x] **6.8** Deprecate `rag_retrieval` and `sql_analytics` templates — keep as aliases that expand to `retrieval_augmented` with appropriate defaults:
  - `rag_retrieval` → `data_sources: [brain_search]`, `visualization: disabled`
  - `sql_analytics` → `data_sources: [federated_sql]`, `visualization: auto`
- [x] **6.9** Migrate existing consumer projects to unified template.
- [x] **6.10** Validation: multi-source queries return synthesized results from parallel data sources.
- [x] **6.11** Tests for fan-out, synthesis, adaptive formatting, and source selection.

**Security DoD (Phase 6)**: M7.3 (max_concurrent_sends limit for fan-out). See [Security Mitigation](./done/high_security_mitigation.md).

### Phase 7: Documentation ✅
- [x] **7.1** `services/router/AGENTS.md` — add Graph Compiler section (mandatory knowledge), platform tool categories, template structure, dispatcher routing, SecureNode wrapping, updated golden paths (Adding a Graph Template, Adding a Platform Tool).
- [x] **7.2** `services/router/README.md` — add Graph Compiler section with template example, platform tools table, updated architecture tree showing `compiler/` and `templates/`.
- [x] **7.3** `docs/website/src/content/docs/router/graph-compiler.md` — **[NEW]** comprehensive page: built-in templates (retrieval_augmented, gardener, enricher, news_pipeline), platform tools reference (18 RAG + SQL + content + service tools), template authoring guide, conditional edges, consumer overrides, security model (SecureNode, config immutability, compilation safety), file layout.
- [x] **7.4** `docs/website/src/content/docs/router/cortex.md` — rewrite: graph lifecycle, node types, RAG/SQL/content tool tables, intent routing, domain templates, debugging.
- [x] **7.5** `docs/website/src/content/docs/router/index.mdx` — update cards (Graph Compiler, Platform Tools), architecture tree, add graph-compiler link.

### Phase 8: Multi-Graph Manifest ✅

**Problem**: The original `contextunity.project.yaml` schema supported ONE `router.graph` object + a flat `router.tools[]` bag. Commerce needs multiple entry points (gardener, enricher, matcher, writer, chat), each triggering a different graph with different federated tools. The flat tool bag gives no compile-time validation that a graph's required federated tools are actually registered.

**Solution**: Evolve `router.graph` from a single object to a **map of graph entries**. Each entry declares its own template, overrides, and federated tool bindings. The key name stays `graph` — the value type changes from object to dict.

#### Target manifest shape

```yaml
router:
  default_graph: retrieval_augmented
  graph:
    gardener:
      template: "yaml:gardener"
      overrides:
        defaults:
          model: "vertex/gemini-2.5-flash"
      federated_tools:
        export_products_for_normalization:
          handler: "commerce.gardener.export_products"
        run_deterministic_pass:
          handler: "commerce.gardener.deterministic_normalize"
        update_normalized_products:
          handler: "commerce.gardener.update_products"
    enricher:
      template: "yaml:enricher"
      federated_tools:
        export_product_for_enrichment:
          handler: "commerce.enricher.export_context"
    matcher:
      template: "yaml:rlm_bulk_matcher"
      overrides:
        defaults:
          model: "rlm/gpt-5-mini"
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
    retrieval_augmented:
      template: "yaml:retrieval_augmented"
      federated_tools:
        search_catalog:
          handler: "commerce.search.catalog_search"
```

#### Key semantics

| Property | Meaning |
|:---------|:--------|
| `default_graph` | Graph used by `StreamDispatcher()` when caller doesn't specify |
| `graph.<name>.template` | YAML template to compile (from `cortex/templates/`) |
| `graph.<name>.overrides` | Per-graph config overrides (merged at compile time) |
| `graph.<name>.federated_tools` | Tools scoped to this graph ONLY — not shared across graphs |
| `federated_tools.<binding>.handler` | Consumer-side callable path for BiDi stream dispatch |

#### Registration flow

1. Consumer sends `RegisterManifest` with `bundle.graph` (dict of graph entries)
2. Router iterates `graph` entries:
   - Validate each entry through `GraphEntry` Pydantic schema (`extra='forbid'`)
   - Load template YAML (or compile custom manifest)
   - Extract required `type: federated` tool bindings from template nodes
   - Validate: every federated binding has a declared handler in manifest → **fail-fast on mismatch**
   - Merge consumer overrides with template defaults
   - Compile graph atomically (compile-first-then-swap)
   - Store compiled graph keyed by `project:{project_id}:{graph_name}`
3. Registration succeeds → all graphs validated and compiled
4. Consumer calls:
   - `ExecuteAgent(graph="project_id:gardener")` → Router looks up scoped graph
   - `StreamDispatcher()` → uses `default_graph` entry

#### Checklist

- [x] **8.1** `GraphEntry` Pydantic schema: `template: str`, `overrides: dict`, `federated_tools: dict[str, FederatedToolBinding]`. All with `extra="forbid"`.
- [x] **8.2** `FederatedToolBinding` schema: `handler: str`, validated non-empty.
- [x] **8.3** Update `RegisterManifest` handler: accept `graph` dict, iterate, validate through `GraphEntry`, compile each.
- [x] **8.4** Store compiled graphs keyed by `project:{project_id}:{graph_name}` — `ExecuteAgent` resolves via multi-graph map.
- [x] **8.5** `_deregister_project` handles multi-graph dict cleanup with type guard.
- [x] **8.6** `resolve_graph` in `helpers.py` handles `{project_id}:{graph_key}` scoped lookups and default fallback.
- [x] **8.7** Tests: multi-graph registration, Pydantic validation (extra fields rejected), resolution, deregistration.
- [x] **8.8** Compile-time validation: for each graph, extract `type: federated` nodes from template, verify every `tool_binding` has a matching key in `federated_tools`. `_validate_federated_bindings()` validates before compilation.
- [x] **8.9** Graph isolation: federated tool bindings scoped per-graph. Each graph compiles independently → isolation by construction. `_validate_federated_bindings()` enforces per-graph binding scope.
- [x] **8.10** Update `contextunity.project.yaml` v1alpha schema in unified_project_manifest plan.
- [x] **8.11** Update SDK `register_and_start()` to send `graph` dict format (implemented via ArtifactGenerator).
- [x] **8.12** Documentation: all three layers (AGENTS.md, README.md, docs/website).

### Phase 8b: Legacy Graph Deletion ✅

All imperative graph implementations deleted from Router. Domain graphs now compile exclusively via YAML templates or custom manifests.

- [x] `cortex/graphs/commerce/` — deleted (gardener, enricher, matcher, lexicon, writer, chat, queue)
- [x] `cortex/graphs/news_engine/` — deleted (harvest, showrunner, archivist)
- [x] `graphs/__init__.py` — stripped all commerce/news_engine lazy exports
- [x] `registration.py` — removed hardcoded `elif template == "gardener"` and `"news_engine"` branches
- [x] Stale comments referencing deleted modules cleaned

**Security DoD (Phase 8)**: All graph entries validated via frozen Pydantic schemas (`extra="forbid"`). Registration rejects unknown fields via `ConfigurationError`. All exceptions inherit from `ContextUnityError`. No bare `ValueError` in graph resolution paths.

**Dependency**: Phase 8 depends on Phase 5b (templates exist) and Phase 4 (template loader).

---

## 5.1 RAG Retrieval — Detailed Node Analysis

*(Inlined from former `mid_rag_manifest_migration.md`)*

RAG retrieval graph (`cortex/graphs/rag_retrieval/`) is currently 1,233 LOC of node business logic across 9 modules + ~500 LOC of imperative graph wiring across 4 modules.

**Critical finding**: Nodes are NOT simple "call LLM with prompt" — they contain substantial business logic (taxonomy enrichment, JSON parsing, citation formatting, multi-key state output, pipeline orchestration). The generic `make_llm_node()` executor cannot replicate this. Each node becomes a `router_*` platform tool that preserves its business logic.

### Current Node → Platform Tool Mapping

| Node | Platform Tool | LOC | What it actually does | Why NOT `type: llm` |
|:-----|:-------------|:----|:------------|:-------------------|
| extract | `router_extract_query` | 48 | Initializes 12 default state keys, extracts query from messages | No LLM call — pure state init |
| intent | `router_detect_intent` | 240 | Taxonomy context building (`_build_taxonomy_context`), JSON parsing (`strip_json_fence`), multi-key output (intent, retrieval_queries, language, concepts) | Custom prompt composition + JSON validation |
| retrieve | `router_retrieve` | 46 | Calls `RagPipeline().execute()` — vector search + reranking + citation building + graph facts | NOT `brain_search` — full pipeline |
| grounding | `router_ground` | 229 | Native grounding with Google Search, context assembly from retrieved docs | External API integration |
| generate | `router_generate` | 261 | Multi-source prompt assembly, citation formatting, model fallback chain | Custom prompt composition + citations |
| reflect | `router_reflect` | 159 | Self-evaluation with JSON schema, quality scoring, retry decision | JSON schema validation |
| suggest | `router_suggest` | 133 | Graph service config, search suggestion from retrieved context | Config-driven behavior |
| no_results | `router_no_results` | 94 | Empathetic response with taxonomy awareness | Custom prompt + taxonomy |
| routing | conditional edge | 57 | Routes based on `should_retrieve` | → `condition_key` in YAML |
| memory | `brain_memory_read/write` | 23 | Already a platform tool | Already handled |

**Architecture**: 8 `router_*` platform tools + 2 `brain_*` platform tools + conditional edges. Graph wiring (graph.py, routing.py, agents.py) replaced by YAML template. Node logic files preserved as platform tool implementations.

### Target: `rag_retrieval.yaml` Template (v2.0)

```yaml
# services/router/src/contextunity/router/cortex/templates/rag_retrieval.yaml
name: rag_retrieval
version: "2.0.0"
description: "RAG pipeline — Router capabilities composed as platform tools"

defaults:
  model: openai/gpt-4o
  model_secret_ref: CU_ROUTER_DEFAULT_KEY

nodes:
  - name: extract_query
    type: platform
    tool_binding: router_extract_query

  - name: detect_intent
    type: platform
    tool_binding: router_detect_intent
    config:
      temperature: 0.0

  - name: retrieve
    type: platform
    tool_binding: router_retrieve
    config:
      top_k: 10
      rerank: true

  - name: ground
    type: platform
    tool_binding: router_ground

  - name: generate
    type: platform
    tool_binding: router_generate
    config:
      temperature: 0.7
      max_tokens: 4000

  - name: reflect
    type: platform
    tool_binding: router_reflect

  - name: no_results
    type: platform
    tool_binding: router_no_results

  - name: suggest
    type: platform
    tool_binding: router_suggest

edges:
  - from: __start__
    to: extract_query
  - from: extract_query
    to: detect_intent
  - from: detect_intent
    condition_key: should_retrieve
    condition_map:
      "true": retrieve
      "false": generate
  - from: retrieve
    to: ground
    condition_key: has_results
    condition_value: "true"
  - from: retrieve
    to: no_results
    condition_key: has_results
    condition_value: "false"
  - from: ground
    to: generate
  - from: generate
    to: reflect
  - from: reflect
    to: retrieve
    condition_key: needs_retry
    condition_value: "true"
  - from: reflect
    to: suggest
    condition_key: needs_retry
    condition_value: "false"
  - from: no_results
    to: suggest
  - from: suggest
    to: __end__

config:
  max_retries: 2
  timeout: 120

pipeline:
  memory: true       # auto-injects _memory_load/_memory_save
  suggestions: true
```

### Consumer Project Customization Examples

**Minimal — just use the template:**
```yaml
router:
  graph:
    template: rag_retrieval
```

**Override model globally:**
```yaml
router:
  graph:
    template: rag_retrieval
    config:
      default_model: anthropic/claude-sonnet-4-20250514
```

**Override specific nodes:**
```yaml
router:
  graph:
    template: rag_retrieval
    overrides:
      generate:
        config:
          model: anthropic/claude-sonnet-4-20250514
          temperature: 0.9
          max_tokens: 8000
      retrieve:
        config:
          top_k: 20
          rerank: false
          collection: specialized_docs
```

### RAG → Unified Template Transition (Phase 6)

After Phase 6, `rag_retrieval` becomes a convenience alias:
```yaml
# rag_retrieval.yaml (final form)
extends: retrieval_augmented
data_sources:
  - name: knowledge_base
    type: platform
    tool_binding: brain_search
    config:
      top_k: 10
      similarity_threshold: 0.7
      rerank: true
pipeline:
  visualization: disabled
  suggestions: true
  memory: true
```

Projects using `template: rag_retrieval` automatically benefit from improvements to the unified `retrieval_augmented` template without manifest changes.

---

## 6. Impact on Extension Plans

This plan is the **single blocker** for all downstream migrations:

| Phase | What it unblocks |
|:------|:----------------|
| **Phase 1-3** | Extensions (commerce, news_engine) can define graphs as manifest `template: custom` |
| **Phase 4** | Template system (loader, override merge, prompt resolver) — base infrastructure for YAML graphs |
| **Phase 5** | Internal graphs (RAG, sql_analytics) become `router_*` platform tools + YAML templates. Node business logic preserved, graph wiring replaced |
| **Phase 5b** ✅ | 7 universal `router_*` content tools (classify, generate_content, review_content, filter_content, plan_content, match_semantic, rlm_process) + 3 domain YAML templates (gardener, enricher, news_pipeline). Tools have zero domain imports — pure LLM capabilities reusable by any project. `router_rlm_process` wraps any base LLM with RLM REPL for massive context (50k+ items). |
| **Phase 5c** | Domain internal refactoring: commerce/news_engine node implementations delegate LLM calls to universal platform tools. `elif template ==` branches removed from registration.py. Done together with extension migration. |
| **Phase 5d** | RLM platform tool (`router_rlm_process`) + `rlm_bulk_matcher.yaml` template. Extracts RLM from commerce into a universal capability. Commerce matcher delegates LLM calls to platform tool, keeps BiDi/staging/prompts/parsing as domain logic. Unlocks RLM for taxonomy classification, entity dedup, large-scale analysis. |
| **Phase 6** | Universal `retrieval_augmented` template replaces separate rag/sql templates; consumer projects combine data sources in one pipeline |
| **Phase 7** ✅ | Documentation: AGENTS.md + README.md + docs/website fully cover the compiler, templates, platform tools, and security model |
| **Phase 8** ✅ | Multi-graph manifest: `router.graph` (map) replaces `router.graph` (singular object). Per-graph template + overrides + scoped federated tools. Compile-time validation of tool availability. Enables commerce/news multi-entry-point architecture. |

**Unblocking order**: Phase 1-3 unblock extensions for `template: custom`. Phase 4 adds template system. Phase 5 registers domain nodes as `router_*` tools. Phase 5b provides universal content tools + domain templates. Phase 5c migrates extension internals. Phase 5d extracts RLM as universal tool + commerce matcher migration. Phase 6 is the architectural end-state. Phase 7 documents everything. Phase 8 enables multi-entry-point domain integrations. Phase 8b deletes legacy imperative graphs.

### Security Enforcement (mandatory, all phases)

The compiler enforces platform-native security at every step. This is not a separate phase — it is embedded in every phase above.

| Rule | Mechanism | Where enforced |
|:-----|:----------|:---------------|
| **Every node is security-wrapped** | `make_secure_node()` on ALL compiled nodes — no exceptions | `build_custom_graph()` (Phase 1) |
| **Token attenuation per node** | `TokenBuilder.attenuate(permissions=node.required_permissions, agent_id=node.name)` | Node executor (Phase 1) |
| **Federated nodes get attenuated tokens** | BiDi stream receives a token scoped to `tool_binding` only, with shortened TTL | `make_federated_node()` (Phase 1) |
| **Platform nodes get scoped tokens** | `attenuate(permissions=[\"brain:read\"])` for read-only tools, etc. | `make_platform_node()` (Phase 1) |
| **Tenant isolation at compile time** | `allowed_tenants` from parent token inherited, immutable — graph cannot access other tenants | Template expansion (Phase 4) |
| **Secret references resolved via Shield** | `model_secret_ref` → Shield gRPC `GetSecret()` — Router never stores secrets in memory | `model_registry.create_llm()` (Phase 1) |
| **Provenance chain** | Every token.provenance records `[*user, >dispatcher, >rag_intent, >brain_search]` — full audit trail | All node executors |
| **Config validation at registration** | Invalid tool config → registration rejected, graph not compiled | `PlatformToolRegistry` (Phase 2) |

## 7. User Review Required

> [!IMPORTANT]
> **This is a significant architectural change.** Every graph in Router will eventually be compiled by the same engine. Imperative Python graph code becomes YAML configuration. The complexity shifts from "code per graph" to "one compiler, many templates."

> [!IMPORTANT]
> **Unified template (Phase 6)** merges RAG and SQL Analytics into one `retrieval_augmented` template with pluggable data sources. Consumer projects declare which sources they need — agent decides which to query per request. This requires fan-out/fan-in support in the compiler.

> [!WARNING]
> **Fan-out complexity.** Parallel data source execution requires careful state management. Each source writes to `state["source_results"][source_name]`. Synthesizer must handle partial failures (one source times out, others succeed).

> [!WARNING]
> **State flexibility vs safety.** Moving from typed `CustomGraphState` to generic `dict[str, Any]` gives flexibility but loses compile-time safety. Mitigation: optional Pydantic runtime schema validation referenced in manifest.

> [!IMPORTANT]
> **Template override granularity.** The `overrides` mechanism allows per-node config changes. Adding/removing nodes and edges requires `template: custom` with full definition. The `pipeline` feature toggles (memory, reflection, etc.) control which nodes are included.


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
# FILE: docs/plans/router/high_unified_graph_architecture.md
# ==========================================================================

# Unified Graph Architecture — Master Coordination Plan

> **Status**: ACTIVE — Master Plan
> **Created**: 2026-04-13
> **Priority**: HIGH
> **Scope**: ContextRouter Graph Architecture

This is the **coordination plan** for the Router's transition to a fully manifest-driven graph architecture. It defines governing principles, links subordinate plans, and tracks the overall execution order.

For detailed specifications — node types, config hierarchy, internal tool catalog, template YAML examples, and phased ToDo checklists — refer to the [Graph Compiler](./high_graph_compiler.md).

**Subordinate Plans:**
- [Router: Graph Compiler](./high_graph_compiler.md) — Core compiler specification (Phases 1–6, node types, config, templates, security DoD)
- [Router: Autonomous Graph Generation](./high_autonomous_graph_generation.md) — Self-evolving agents, dynamic graph synthesis (Phase 7)
- [Router: Drop LangChain](./high_drop_langchain.md) — Native SDK migration (deferred, independent track)
- [Commerce: Manifest Integration](../_extensions/commerce/high_manifest_integration.md) — Commerce extension migration
- [News Engine: Manifest Integration](../_extensions/news_engine/high_manifest_integration.md) — News Engine extension migration
- [Brain: Flat Memory Architecture](../brain/high_flat_memory_architecture.md) — Shared cognitive space, Q-learning, Blackboard pattern
- [Router: Autonomous Model Distillation](./high_autonomous_model_distillation.md) — Teacher-Student LoRA pipeline, vLLM hot-swap, experience-driven fine-tuning

**Absorbed Plans:**
- ~~[high_security_mitigation.md](./done/high_security_mitigation.md)~~ — All security items absorbed as per-phase Security DoD in [Graph Compiler](./high_graph_compiler.md)
- ~~[mid_manifest_graph_selection.md](./done/mid_manifest_graph_selection.md)~~ — Dynamic Sub-Graph Injection (content merged here, §2.2)
- ~~[high_yaml_plugins_migration.md](./done/high_yaml_plugins_migration.md)~~ — Plugin architecture (plugin-as-graph model superseded by manifest templates; provider/tool extension concept retained in §1.1)
- ~~[mid_rag_manifest_migration.md](.)~~ — RAG Template Migration (content inlined into [Graph Compiler](./high_graph_compiler.md) Phase 4–5)

---

## 1. Governing Principles

### 1.0 Security by Construction

> **The compiler cannot produce an unsecured graph.** Security is a structural property, not a configuration option.

Every node compiled by `build_custom_graph()` is unconditionally wrapped with `make_secure_node()`. There is no code path, flag, or API that bypasses this. Token attenuation, provenance tracking, tenant isolation, and prompt integrity verification are embedded in the compilation process itself.

A graph or plugin that exists in the system is, by definition, secured by all platform mechanisms: `ContextToken` (permissions + TTL + tenant + provenance), `Worker` (process isolation), `Shield` (policy enforcement + secrets), `Zero` (PII protection).

### 1.1 Plugin vs Manifest — Decision Matrix

> **Manifest YAML defines graphs. Plugins extend Router capabilities.**

These are two complementary layers with **zero overlap**. See [Plugin System](./high_router_plugin_system.md) for plugin architecture, [Graph Compiler §2](./high_graph_compiler.md) for manifest node types.

| Question | Answer |
|:---------|:-------|
| Need a new graph pipeline? | → Manifest YAML in `contextunity.project.yaml` |
| Need a new LLM provider? | → Plugin with `providers` capability |
| Need a new internal tool for graphs? | → Plugin with `tools` capability, or register in `PlatformToolRegistry` |
| Need to customize an existing graph template? | → `overrides:` section in project manifest |
| Need async/durable operations? | → Worker workflow via manifest `worker:` section |
| Need domain-specific graph (e.g., commerce)? | → Manifest YAML owned by the extension/project, **never** a plugin |

### 1.2 Manifest Compatibility Guarantee

Consumer projects that already define `router.graph` in their `contextunity.project.yaml` are in the **target format**. The compiler transition is transparent:

- **Before compiler**: Router resolves `template: sql_analytics` → launches imperative Python-coded graph. Manifest `nodes:` and `edges:` serve as a declarative contract only.
- **After compiler** (Phase 1–3): `build_custom_graph()` compiles `nodes:` and `edges:` directly from YAML → `StateGraph`. Templates become YAML files, `nodes:` become overrides.

**No manifest changes required.** The `bootstrap_django()` / `bootstrap_standalone()` SDK entry points and `SyncRouterClient` / `AsyncRouterClient` remain unchanged. Projects continue to use the same `contextunity.project.yaml` schema.

### 1.3 Manifest Versioning

Manifests declare their schema version via `apiVersion`:

```yaml
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"
```

**Rules:**
- **`v1alpha1`** — current development schema. Breaking changes permitted with migration notes.
- **`v1beta1`** — schema stabilized after compiler Phase 3. Backward-compatible additions only.
- **`v1`** — GA. No breaking changes. New fields additive only. Old fields deprecated with 2-version grace period.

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

**Rename rationale:**
- `tool` → **`federated`**: "tool" is generic; `federated` immediately communicates that execution happens on the project side via BiDi stream.
- `internal_tool` + `worker` → **`platform`**: Both are calls to ContextUnity platform services via gRPC. The `tool_binding` prefix disambiguates: `brain_*`, `shield_*`, `zero_*`, `worker_*`, `router_*`. One compiler code path, one registry (`PlatformToolRegistry`).
- **`router_*` prefix**: Router's own domain capabilities (RAG, SQL, news, commerce nodes). Each wraps existing node business logic behind a validated config schema. Projects compose these via YAML templates.

---

## 2. Architecture Overview

### 2.1 The Compiler Model

```
contextunity.project.yaml          Router Core                     Platform Services
─────────────────────────          ───────────                     ─────────────────
router:                            ┌─────────────────┐
  graph:                     ──►   │ Graph Compiler   │            ┌──────────────────┐
    template: rag_retrieval        │ (builder.py)     │       ──►  │ Brain (gRPC)     │
    overrides:                     │                  │            │  search, memory,  │
      generator:                   │ Resolves:        │            │  KG, upsert       │
        model: anthropic/...       │  - templates     │            └──────────────────┘
        pii_masking: true          │  - plugins       │            ┌──────────────────┐
                                   │  - platform tools│       ──►  │ Shield (gRPC)    │
  tools:                           │  - state routing │            │  scan, policy,    │
    - name: execute_sql            │  - security      │            │  secrets, crypto  │
      execution: federated         │    (make_secure_ │            └──────────────────┘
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

For node type taxonomy, internal tool catalog, config hierarchy, and template YAML examples — see [Graph Compiler §2–4](./high_graph_compiler.md).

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
    ├── 2. Template resolution (template name → loads YAML from templates/)
    ├── 3. Override merge (deep-merge consumer overrides onto template)
    ├── 4. Plugin resolution (platform tool bindings → PlatformToolRegistry)
    ├── 5. Schema validation (ManifestGraphSchema Pydantic, fail-closed)
    ├── 6. Security validation (reserved names, node limits, secret refs)
    ├── 7. Compilation (build_custom_graph() → LangGraph StateGraph)
    ├── 8. Security wrapping (make_secure_node() on EVERY node)
    │
    ▼
Dispatcher registers compiled graph as routing target
    └── Token permissions (graph:{graph_id}) gate access
```

### 2.3 Hot Reload (planned)

When a project re-registers with an updated manifest (e.g., after config change):

1. Router receives new `RegisterManifest` call for an already-registered `tenant:graph_id`.
2. Validates and compiles the new graph (same pipeline as above).
3. Atomically swaps the old compiled graph for the new one in the Dispatcher registry.
4. In-flight executions on the old graph complete naturally; new requests use the new graph.
5. Old graph is dereferenced and garbage-collected.

No Router restart required. This is the target state for Phase 4+.

---

## 3. Phase Execution Order

```mermaid
graph TD
    P1["Phase 1: Core Node Executors<br/>make_llm_node, make_federated_node, make_platform_node"]
    P2["Phase 2: Platform Tool Registry<br/>PlatformToolRegistry, capability mediation"]
    P3["Phase 3: Config Resolution & State Routing<br/>3-level hierarchy, state_input_key/output_key"]
    P4["Phase 4: Template System<br/>template loader, override merge, prompt resolver"]
    P5["Phase 5: Router Platform Tools + Internal Migration<br/>router_* tools, RAG/SQL YAML templates"]
    P5b["Phase 5b: Universal Content Tools<br/>router_classify, router_generate_content, etc."]
    P5c["Phase 5c: Domain Internal Refactoring<br/>Commerce/News delegation to platform tools"]
    P5d["Phase 5d: RLM Platform Tool<br/>router_rlm_process + rlm_bulk_matcher template"]
    P6["Phase 6: Unified retrieval_augmented<br/>Multi-source fan-out, pluggable data_sources"]
    P7["Phase 7: Documentation<br/>AGENTS.md, README.md, docs/website"]
    P8["Phase 8: Multi-Graph Manifest<br/>router.graph map, per-graph federated tools"]
    EXT["Extension Migration<br/>Commerce → manifest, News Engine → manifest"]
    P9["Phase 9: Autonomous Graph Generation<br/>Meta-planner, task DAG, swarm"]
    S["Security Overlay<br/>(parallel track)"]
    LC["Drop LangChain<br/>(deferred, independent)"]

    P1 --> P2
    P2 --> P3
    P3 --> P4
    P4 --> P5
    P5 --> P5b
    P5b --> P5c
    P5b --> P5d
    P5c --> EXT
    P5d --> EXT
    P8 --> EXT
    P5 --> P6
    P6 --> P9
    P5b --> P7
    P5b --> P8
    S -.-> |parallel| P4

    style P1 fill:#aed6f1
    style P2 fill:#aed6f1
    style P3 fill:#aed6f1
    style P4 fill:#a9dfbf
    style P5 fill:#a9dfbf
    style P5b fill:#a9dfbf
    style P5c fill:#d7bde2
    style P5d fill:#d7bde2
    style P6 fill:#d7bde2
    style P7 fill:#a9dfbf
    style P8 fill:#d7bde2
    style EXT fill:#f9e79f
    style P9 fill:#f7dc6f
    style S fill:#f5b7b1
    style LC fill:#f9e79f
```

| Phase | Detailed Plan | Summary |
|:------|:-------------|:--------|
| **1–3** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 1–3 | Core node executors, platform tool registry, config resolution |
| **4** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 4 | Template system (loader, override merge, prompt resolver) |
| **5** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5 | Router platform tools (`router_*`), RAG/SQL YAML templates |
| **5b** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5b | Universal content tools (7 tools) + domain YAML templates (gardener, enricher, news_pipeline) |
| **5c** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5c | Wiring cleanup — YAML-first resolution, stale agent removal, node logic relocation to `_impl/` |
| **5d** ✅⭕ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5d | RLM platform tool (`router_rlm_process`) + `rlm_bulk_matcher.yaml` ✅. Commerce matcher migration ⭕ (blocked by Phase 8) |
| **5e** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5e | Platform tools restructuring — self-contained files, domain separation, locale violations removed |
| **6** | [Graph Compiler](./high_graph_compiler.md) §5 Phase 6 | Unified `retrieval_augmented` template |
| **7** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 7 | Documentation (AGENTS.md, README.md, docs/website) |
| **8** | [Graph Compiler](./high_graph_compiler.md) §5 Phase 8 | Multi-graph manifest (`router.graph` map, per-graph federated tools) |
| **EXT** | [Commerce](../_extensions/commerce/high_manifest_integration.md), [News Engine](../_extensions/news_engine/high_manifest_integration.md) | Domain extensions → manifest-driven (depends on 5d Stage 3 + 8) |
| **9** | [Autonomous Generation](./high_autonomous_graph_generation.md) | Meta-planner, task DAG, swarm |
| **∥** | [Security Overlay](./done/high_security_mitigation.md) | Parallel: prompt injection, rate limits |
| **⊥** | [Drop LangChain](./high_drop_langchain.md) | Deferred, independent track |

---

## 4. Current State & Immediate Tasks

Phase 1–5e and Phase 7 complete (2026-04-16). Phase 5d Stage 1-2 complete. Core node executors, platform tool registry, config resolution, template system, 7 universal content tools, RLM platform tool, 5 domain YAML templates, platform tools restructuring (self-contained files, locale violations removed, `_impl/` deleted), comprehensive documentation, and wiring cleanup all production-ready. 517 unit tests passing.

**Next** (ordered by priority):
- **Phase 8**: Multi-graph manifest (`router.graph` map). Required by commerce (5 graphs) and news_engine (2 graphs). **Critical path — unlocks all extension migrations.**
- **Phase 5d Stage 3**: Commerce matcher delegation to `router_rlm_process`. Blocked by Phase 8.
- **Phase 6**: Unified `retrieval_augmented` template (independent track).

**Completed cleanup** (pre-Phase 1):
- [x] Fix broken imports in Router core (remove dead references to moved code)
- [x] Move `language_tool` to `contextunity.router.modules.text` (shared utility)
- [x] Remove hardcoded `elif template ==` blocks from `registration.py` → Phase 5.10

---

## 5. Alignment with Canonical Contract

This roadmap is fully aligned with the [Unified Project Manifest](../_platform/done/unified_project_manifest.md):

| Manifest concept | Implementation |
|:---|:---|
| `router.graph.<name>.template` | Compiler resolves template → nodes/edges → StateGraph |
| `router.graph.<name>.overrides` | Deep-merge per-node config onto template defaults |
| `router.graph.<name>.federated_tools` | Scoped per-graph tool bindings (Phase 8) |
| `router.graph.nodes[]` / `edges[]` | `template: custom` — project defines full graph topology (backward compat) |
| `router.tools[*].execution: federated` | `make_federated_node()` → BiDi stream execution (legacy, migrating to per-graph) |
| `worker.mode: durable-orchestrator` | Batch API → Worker workflows (not graph nodes) |
| SDK `register_and_start()` | Manifest compilation → bundle → RegisterManifest gRPC |

### Project Integration Example

A typical consumer project using `sql_analytics` template with custom nodes:

```yaml
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"
project:
  id: "my_project"
  tenant: "my_tenant"

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }

router:
  graph:
    id: "analytics"
    template: "sql_analytics"
    nodes:
      - name: "planner"
        type: "llm"
        model: "openai/gpt-5-mini"
        model_secret_ref: "CU_ROUTER_PLANNER_MODEL_KEY"
        prompt_ref: "src/prompts/planner.py::PLANNER_PROMPT"
        pii_masking: true

      - name: "tool_execution"
        type: "federated"
        tool_binding: "project_sql:execute"

      - name: "verifier"
        type: "llm"
        model: "inception/mercury-2"
        model_secret_ref: "CU_ROUTER_VERIFIER_MODEL_KEY"
        pii_masking: true

    edges:
      - from: "planner"
        to: "tool_execution"
      - from: "tool_execution"
        to: "verifier"
      - from: "verifier"
        condition_key: "status"
        condition_map:
          "success": "__end__"
          "retry": "planner"

    config:
      max_retries: 2

  tools:
    - name: "project_sql"
      type: "sql"
      execution: "federated"
      config:
        read_only: true
        max_rows: 500
```

This manifest works **identically** before and after the compiler transition. The only difference is that after Phase 1–3, the Router compiles `nodes:` and `edges:` directly into a `StateGraph` instead of mapping `template: sql_analytics` to imperative Python code.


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
> **Updated**: 2026-04-02
> **Note**: **🚧 UNDER DEVELOPMENT 🚧** — contextunity.shield is currently under active development. The mitigation systems described here (dynamic threat response, firewall policies) are architectural blueprints and are **NOT YET** active in the production environment.
> 
> **Production Secret Deployment**: During production deployment, secrets (like `SHIELD_MASTER_KEY` or `CU_PROJECT_SECRET`) will NOT be stored in standard project `.env` files. Following Linux best practices, they will be stored in highly restricted `/etc/contextunity/services/` systemd environment files, readable **ONLY by the root user**. See `plans/infra/high_systemd_env_files.md`. Note that in isolated production environments with pure root access, internal TLS may be optionally omitted if physical network isolation is guaranteed.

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
4. **Agent Skills** (`.agent/skills/*/SKILL.md`) — operational procedures.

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


# ==========================================================================
# FILE: docs/plans/zero/high_security_mitigation.md
# ==========================================================================

# ContextZero Security Mitigation Overlay

> **Status**: IN PROGRESS
> **Priority**: CRITICAL
> **Service**: cu.zero

## Goal
Enforce strict boundaries and execution lifetimes on PII anonymization to ensure robust memory isolation.

## Open Mitigations

- [ ] **M3.1: Eager Session Destruction**: Audit `privacy_tools.py` to ensure guaranteed `finally: destroy_session()` blocks exist natively, preventing memory leaks of PII.
- [ ] **M3.2: Hardened TTL**: Enforce a strict `ZERO_SESSION_MAX_TTL=60` within the cu.zero service configuration to forcibly wipe abandoned memory states.
- [ ] **M3.3: Container Hardening**: If cu.zero relies on sub-processes or isolated execution, enforce strict `seccomp` profiles and privilege dropping, while blocking `ptrace` capabilities.
- [ ] **M3.4: Prometheus Metrics**: Expose `zero_sessions_active` metrics to monitor for runaway PII sessions.


# ==========================================================================
# FILE: docs/plans/zero/high_zero_trust_egress_proxy.md
# ==========================================================================

# ContextZero as Zero-Trust Egress Proxy

## source

Enterprise egress control for external API calls via ContextZero + ContextShield.

## summary

Transform ContextZero from a PII-only privacy proxy into a universal zero-trust egress gateway. In Enterprise mode, all outbound HTTP calls to external APIs (Telegram, Slack, Twilio, etc.) flow through ContextZero, which:
1. Optionally anonymizes PII in the request payload.
2. Fetches a short-lived API key from ContextShield's vault (permission-checked, audit-logged).
3. Executes the HTTP request to the external service.
4. Wipes the API key from RAM immediately after use.
5. Optionally deanonymizes the response before returning it to Router.

**No API keys ever enter ContextRouter's process.** Router only emits a tool-call shell with `anonymize_enabled` and `audit_enabled` metadata flags.

## architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│  ContextRouter (AI Gateway)                                                  │
│                                                                              │
│  Dispatcher Graph                                                            │
│  ┌────────────┐      ┌────────────────┐      ┌──────────────────────────┐   │
│  │ LLM Node   │ ──── │ Tool Decision  │ ──── │ emit Tool Shell          │   │
│  │ (decides   │      │ (select tool)  │      │ {tool: "send_telegram",  │   │
│  │  action)   │      │                │      │  args: {chat_id, text},  │   │
│  └────────────┘      └────────────────┘      │  meta: {anonymize: true, │   │
│                                               │         audit: true}}    │   │
│                                               └───────────┬──────────────┘   │
│                                                           │                  │
│                                          gRPC: Zero.Egress│                  │
└──────────────────────────────────────────┬───────────────────────────────────┘
                                           │
┌──────────────────────────────────────────▼───────────────────────────────────┐
│  ContextZero (Privacy + Egress Proxy)                                        │
│                                                                              │
│  Egress Pipeline (LangGraph extension of existing privacy graph):            │
│                                                                              │
│  session_init ─→ anonymize_payload (if meta.anonymize_enabled) ──────────┐   │
│                                                                          │   │
│          ┌───────────────────────────────────────────────────────────────┘   │
│          │                                                                   │
│          ▼                                                                   │
│  fetch_secret ──→ execute_http ──→ wipe_secret ──→ deanonymize_response     │
│  (gRPC to Shield)  (httpx POST)    (overwrite in    (if anonymized)          │
│                                     RAM + gc)                                │
│          │                   │                                               │
│          │ on error          │ on error                                      │
│          ▼                   ▼                                               │
│       audit_and_abort    audit_and_abort                                     │
│                                                                              │
│                          ┌───────────────────────────────────┐              │
│                          │ audit_node (always, logs to Brain │              │
│                          │ + sends RecordAudit to Shield)    │              │
│                          └────────────────┬──────────────────┘              │
│                                           │                                  │
│                          session_cleanup ──┘──→ END                          │
└──────────────────────────────────────────────────────────────────────────────┘
                     │
                     │ gRPC: Shield.GetSecret (permission-checked)
                     │ gRPC: Shield.RecordAudit (audit trail)
                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  ContextShield (Security Authority)                                          │
│                                                                              │
│  ┌─────────────────┐  ┌──────────────────┐  ┌──────────────────────────┐   │
│  │ ShieldPermission │  │ SecretsHandler   │  │ AuditTrail               │   │
│  │ Interceptor      │  │ (GetSecret RPC)  │  │ (RecordAudit RPC)        │   │
│  │ check:           │  │                  │  │                          │   │
│  │ shield:secrets:  │  │ path format:     │  │ event_type:              │   │
│  │ read             │  │ {tenant}/api_keys│  │ egress.api_call          │   │
│  │                  │  │ /{provider}      │  │ egress.secret_fetch      │   │
│  └─────────────────┘  └──────────────────┘  └──────────────────────────┘   │
│                                                                              │
│  Secret backends: EnvStore (dev) | VaultStore (prod) | KMSStore (cloud)     │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Data flow (sequence)

```
Router                    Zero                        Shield               External API
  │                        │                            │                       │
  │  1. EgressRequest      │                            │                       │
  │  (ContextUnit with     │                            │                       │
  │   tool_name, args,     │                            │                       │
  │   meta.anonymize,      │                            │                       │
  │   meta.audit)          │                            │                       │
  │──────gRPC Egress──────▸│                            │                       │
  │                        │                            │                       │
  │                        │ 2. anonymize payload       │                       │
  │                        │    (if meta.anonymize)     │                       │
  │                        │    (reuse existing         │                       │
  │                        │     ProxyService)          │                       │
  │                        │                            │                       │
  │                        │ 3. GetSecret(path=         │                       │
  │                        │    "{tenant}/api_keys/     │                       │
  │                        │    {provider}")            │                       │
  │                        │───────gRPC────────────────▸│                       │
  │                        │                            │                       │
  │                        │                            │ 4. check ContextToken │
  │                        │                            │    has_tool_access()  │
  │                        │                            │    + tenant_access()  │
  │                        │                            │                       │
  │                        │                            │ 5. AuditTrail.record  │
  │                        │                            │    (egress.secret_    │
  │                        │                            │     fetch)            │
  │                        │                            │                       │
  │                        │◂───────secret.value────────│                       │
  │                        │                            │                       │
  │                        │ 6. store key in ephemeral  │                       │
  │                        │    AES-256 session RAM     │                       │
  │                        │                            │                       │
  │                        │ 7. HTTP POST with API key  │                       │
  │                        │────────────────────────────┼──────────────────────▸│
  │                        │                            │                       │
  │                        │◂───────────────────────────┼──────HTTP response────│
  │                        │                            │                       │
  │                        │ 8. wipe key from RAM       │                       │
  │                        │    (destroy_session +      │                       │
  │                        │     gc.collect)            │                       │
  │                        │                            │                       │
  │                        │ 9. deanonymize response    │                       │
  │                        │    (if was anonymized)     │                       │
  │                        │                            │                       │
  │                        │ 10. AuditTrail via Shield  │                       │
  │                        │     (if meta.audit)        │                       │
  │                        │────────gRPC RecordAudit───▸│                       │
  │                        │                            │                       │
  │◂──────gRPC response────│                            │                       │
  │                        │                            │                       │
```

## changes in ContextZero

### 1. New graph node: `forward_to_external_api`

Located in `graph.py`. This node replaces or sits alongside the existing `forward_node` depending on the `egress_mode` state flag.

**State extension** — add new fields to `ZeroState`:

```python
class ZeroState(TypedDict):
    # ... existing fields ...

    # Egress-specific fields
    egress_mode: bool                       # True = external API call, False = LLM forward
    egress_tool_name: str                   # e.g. "send_telegram"
    egress_provider: str                    # e.g. "telegram", "slack", "twilio"
    egress_url: str                         # Full endpoint URL
    egress_method: str                      # HTTP method (POST, GET, etc.)
    egress_headers: dict[str, str]          # Additional headers (no auth — injected by node)
    egress_body: dict[str, Any]             # Request body (may be anonymized)
    egress_response: dict[str, Any]         # Raw response from external API
    egress_status_code: int                 # HTTP status code
    audit_enabled: bool                     # Log to Shield AuditTrail
    anonymize_enabled: bool                 # Run PII anonymization pipeline
```

**New node implementation:**

```python
async def fetch_secret_node(state: ZeroState) -> dict[str, Any]:
    """Fetch API key from ContextShield via gRPC GetSecret.

    Secret path convention: {tenant_id}/api_keys/{provider}
    e.g. "acme/api_keys/telegram"

    The secret is stored in the ephemeral AES-256 session —
    it never touches disk and is wiped after use.
    """
    if state.get("error"):
        return {}

    tenant_id = state.get("tenant_id", "default")
    provider = state["egress_provider"]
    secret_path = f"{tenant_id}/api_keys/{provider}"

    try:
        from contextunity.core.sdk.clients.shield import ShieldClient

        shield = ShieldClient()
        secret = await shield.get_secret(
            path=secret_path,
            tenant_id=tenant_id,
        )

        if not secret or not secret.get("value"):
            return {"error": f"Secret not found: {secret_path}"}

        # Store in ephemeral AES-256 session (reuse ProxyService sessions)
        service = _ensure_service()
        session = service._get_or_create_session(state["session_id"])
        encrypted_key = session.store.encrypt(secret["value"])

        return {"_encrypted_api_key": encrypted_key}

    except Exception as e:
        logger.error("Failed to fetch secret from Shield: %s", e)
        return {"error": f"Shield secret fetch failed: {e}"}


async def execute_http_node(state: ZeroState) -> dict[str, Any]:
    """Execute HTTP request to external API.

    - Decrypts API key from ephemeral session
    - Injects key into Authorization header
    - Executes request via httpx (async, with timeout)
    - Returns response body and status code
    """
    if state.get("error"):
        return {}

    # Decrypt API key from session
    service = _ensure_service()
    session = service._get_or_create_session(state["session_id"])
    api_key = session.store.decrypt(state["_encrypted_api_key"])

    url = state["egress_url"]
    method = state.get("egress_method", "POST").upper()
    headers = {
        **(state.get("egress_headers") or {}),
        "Authorization": f"Bearer {api_key}",
    }
    body = state.get("egress_body") or {}

    try:
        import httpx

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                method=method,
                url=url,
                json=body,
                headers=headers,
            )

        return {
            "egress_response": response.json() if response.headers.get("content-type", "").startswith("application/json") else {"text": response.text},
            "egress_status_code": response.status_code,
        }

    except Exception as e:
        logger.error("External API call failed: %s", e)
        return {"error": f"HTTP request failed: {e}"}

    finally:
        # Wipe API key from local scope immediately
        api_key = None  # noqa: F841
        del api_key


async def wipe_secret_node(state: ZeroState) -> dict[str, Any]:
    """Destroy the ephemeral session containing the API key.

    After this node, the API key cannot be recovered from
    ContextZero's process memory.
    """
    service = _ensure_service()
    service.destroy_session(state["session_id"])

    # Force garbage collection to wipe any lingering references
    import gc
    gc.collect()

    logger.info(
        "Egress secret wiped: session=%s provider=%s",
        state["session_id"],
        state.get("egress_provider", "unknown"),
    )
    return {}
```

### 2. Extended graph: `build_egress_graph()`

Extends the existing privacy graph with the egress-specific nodes. The existing `build_zero_graph()` remains unchanged — the egress graph is a new, separate graph.

```python
def build_egress_graph() -> StateGraph:
    """Build the ContextZero egress proxy graph.

    Graph flow:
        session_init → [anonymize_payload] → fetch_secret →
        execute_http → wipe_secret → [deanonymize_response] →
        audit → session_cleanup → END

    Anonymize/deanonymize steps are conditional on state.anonymize_enabled.
    """
    workflow = StateGraph(ZeroState)

    workflow.add_node("session_init", session_init_node)           # existing
    workflow.add_node("anonymize_payload", anonymize_node)         # existing (reused)
    workflow.add_node("fetch_secret", fetch_secret_node)           # NEW
    workflow.add_node("execute_http", execute_http_node)           # NEW
    workflow.add_node("wipe_secret", wipe_secret_node)             # NEW
    workflow.add_node("deanonymize_response", deanonymize_node)    # existing (reused)
    workflow.add_node("audit", audit_node)                         # existing
    workflow.add_node("session_cleanup", session_cleanup_node)     # existing

    workflow.set_entry_point("session_init")

    # Conditional anonymization
    workflow.add_conditional_edges(
        "session_init",
        lambda s: "anonymize" if s.get("anonymize_enabled") else "fetch_secret",
        {"anonymize": "anonymize_payload", "fetch_secret": "fetch_secret"},
    )

    workflow.add_edge("anonymize_payload", "fetch_secret")
    workflow.add_edge("fetch_secret", "execute_http")
    workflow.add_edge("execute_http", "wipe_secret")

    # Conditional deanonymization
    workflow.add_conditional_edges(
        "wipe_secret",
        lambda s: "deanonymize" if s.get("anonymize_enabled") else "audit",
        {"deanonymize": "deanonymize_response", "audit": "audit"},
    )

    workflow.add_edge("deanonymize_response", "audit")
    workflow.add_edge("audit", "session_cleanup")
    workflow.add_edge("session_cleanup", END)

    return workflow
```

### 3. New gRPC RPC: `Egress`

Added to `zero.proto` and implemented in `ZeroServicer`:

```protobuf
// zero.proto — add to ZeroService:
// Egress — Execute an external API call through the zero-trust proxy
// Request payload: {
//   tool_name: string,
//   provider: string,
//   url: string,
//   method?: string (default POST),
//   headers?: {string: string},
//   body?: {arbitrary JSON},
//   anonymize_enabled?: bool,
//   audit_enabled?: bool,
//   tenant_id?: string,
//   session_id?: string,
// }
// Response payload: {
//   status_code: int,
//   response: {arbitrary JSON},
//   anonymized: bool,
//   latency_ms: float,
// }
rpc Egress(contextcore.ContextUnit) returns (contextcore.ContextUnit);
```

**Servicer implementation** in `service/__init__.py`:

```python
async def Egress(self, request, context):
    """Execute external API call through zero-trust egress pipeline."""
    req_unit = None
    try:
        req_unit = self._parse_unit(request)
        data = req_unit.payload or {}

        provider = data.get("provider", "")
        url = data.get("url", "")
        if not provider or not url:
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            return self._build_error("Missing 'provider' or 'url'", "zero:egress:error", req_unit)

        graph = compile_egress_graph()
        state = {
            "session_id": data.get("session_id", f"egress-{uuid.uuid4().hex[:12]}"),
            "tenant_id": data.get("tenant_id", "default"),
            "raw_prompt": "",
            "egress_mode": True,
            "egress_tool_name": data.get("tool_name", ""),
            "egress_provider": provider,
            "egress_url": url,
            "egress_method": data.get("method", "POST"),
            "egress_headers": data.get("headers", {}),
            "egress_body": data.get("body", {}),
            "anonymize_enabled": data.get("anonymize_enabled", False),
            "audit_enabled": data.get("audit_enabled", True),
        }

        result = await graph.ainvoke(state)

        return self._build_response(
            {
                "status_code": result.get("egress_status_code", 0),
                "response": result.get("egress_response", {}),
                "anonymized": result.get("anonymize_enabled", False),
                "latency_ms": result.get("latency_ms", 0.0),
                "error": result.get("error", ""),
            },
            "zero:egress",
            req_unit,
        )

    except Exception as e:
        logger.error("Egress failed: %s", e, exc_info=True)
        context.set_code(grpc.StatusCode.INTERNAL)
        return self._build_error(str(e), "zero:egress:error", req_unit)
```

## changes in ContextShield

### 1. New audit event types

Add to `AuditEventType` enum in `audit.py`:

```python
class AuditEventType(str, Enum):
    # ... existing types ...

    # Egress proxy events
    EGRESS_SECRET_FETCH = "egress.secret_fetch"
    EGRESS_API_CALL = "egress.api_call"
    EGRESS_API_ERROR = "egress.api_error"
    EGRESS_SECRET_DENIED = "egress.secret_denied"
```

### 2. New audit helper on `AuditTrail`

```python
def log_egress_event(
    self,
    *,
    event_type: AuditEventType,
    tool_name: str = "",
    provider: str = "",
    target_url: str = "",
    status_code: int = 0,
    latency_ms: float = 0.0,
    request_id: str = "",
    actor: str = "",
    tenant: str = "",
    anonymized: bool = False,
) -> None:
    """Log an egress proxy event."""
    self.record(
        AuditEvent(
            event_type=event_type,
            request_id=request_id,
            actor=actor,
            tenant=tenant,
            severity="info" if event_type == AuditEventType.EGRESS_API_CALL else "warning",
            duration_ms=latency_ms,
            details={
                "tool_name": tool_name,
                "provider": provider,
                "target_url": target_url,
                "status_code": status_code,
                "anonymized": anonymized,
                "summary": f"{tool_name} → {provider} ({status_code})",
            },
        )
    )
```

### 3. Permission mapping update

Add to `interceptors.py` (Zero doesn't call a new Shield RPC — it uses existing `GetSecret` and `RecordAudit`). No Shield-side changes needed for permissions. The existing `shield:secrets:read` and `shield:audit:write` scopes are sufficient.

ContextZero's ContextToken must include:
```python
permissions = [
    "shield:secrets:read",   # fetch API keys from vault
    "shield:audit:write",    # write egress audit events
]
```

This is set during Zero's bootstrap when it requests a session token from Shield.

## changes in ContextRouter

### 1. ContextUnit metadata flags

When Router's Dispatcher graph decides to call an external API tool, it sets metadata flags in the `ContextUnit` before forwarding to Zero:

```python
# In tool_factory.py or the egress tool wrapper:
unit = ContextUnit(
    payload={
        "tool_name": "send_telegram",
        "provider": "telegram",
        "url": "https://api.telegram.org/bot{token}/sendMessage",
        "method": "POST",
        "body": {"chat_id": chat_id, "text": message},
        "anonymize_enabled": True,    # strip PII before external call
        "audit_enabled": True,        # log to Shield AuditTrail
    },
    provenance=["router:dispatcher", "router:egress"],
)
```

### 2. New tool type in `tool_factory.py`: `egress`

```python
def _create_egress_tool(
    name: str,
    description: str,
    config: dict[str, Any],
) -> list[BaseTool]:
    """Create an egress tool that delegates to ContextZero.

    Router never handles API keys. The tool:
    1. Builds a ContextUnit with egress metadata
    2. Sends it to ContextZero via gRPC Egress RPC
    3. Returns the response to the graph

    Config keys:
        provider: External service name (telegram, slack, etc.)
        url: API endpoint URL (may contain {token} placeholder — resolved by Zero)
        method: HTTP method (default POST)
        anonymize_enabled: bool (default False)
        audit_enabled: bool (default True)
        tenant_id: Tenant for secret resolution
    """
    provider = config.get("provider", "")
    url = config.get("url", "")
    anonymize = config.get("anonymize_enabled", False)
    audit = config.get("audit_enabled", True)
    tenant_id = config.get("tenant_id", config.get("project_id", ""))

    def egress_executor(**kwargs: Any) -> dict[str, Any]:
        from contextunity.core.sdk.clients.zero import ZeroClient

        client = ZeroClient()
        result = client.egress(
            tool_name=name,
            provider=provider,
            url=url,
            method=config.get("method", "POST"),
            body=kwargs,
            anonymize_enabled=anonymize,
            audit_enabled=audit,
            tenant_id=tenant_id,
        )
        return result

    from langchain_core.tools import StructuredTool

    tool = StructuredTool.from_function(
        func=egress_executor,
        name=name,
        description=description or f"Egress tool: {name} via {provider}",
    )
    return [tool]
```

Add to `create_tool_from_config()`:
```python
elif tool_type == "egress":
    return _create_egress_tool(name, description, config)
```

### 3. Tool registration via manifest

Projects declare egress tools in `contextunity.project.yaml`:

```yaml
tools:
  - name: send_telegram
    type: egress
    description: "Send a Telegram message"
    config:
      provider: telegram
      url: "https://api.telegram.org/sendMessage"
      method: POST
      anonymize_enabled: true
      audit_enabled: true

  - name: send_slack
    type: egress
    description: "Send a Slack message"
    config:
      provider: slack
      url: "https://slack.com/api/chat.postMessage"
      method: POST
      audit_enabled: true
```

The API key is stored in Shield's vault at `{tenant}/api_keys/telegram`, `{tenant}/api_keys/slack`, etc. — managed via `mise run mint-shield` or the `PutSecret` RPC.

## security checklist

| # | Concern | Mitigation | Verification |
|---|---------|-----------|--------------|
| 1 | API key in Router memory | Router never receives API keys. The `egress` tool type sends only tool name + args to Zero via gRPC. | Grep Router codebase for `api_key`, `Authorization`, `Bearer` — zero hits in tool_factory path |
| 2 | API key in Zero memory after use | `wipe_secret_node` calls `destroy_session()` → `EphemeralAES256Backend.destroy_all_keys()` → `gc.collect()` | Unit test: assert `session._keys` dict is empty after wipe_secret_node |
| 3 | API key in logs | Shield uses `safe_log_value()` for all secret values. Zero never logs the decrypted key. | Audit: zero instances of secret values in structured logs |
| 4 | API key in transit | gRPC TLS between Zero↔Shield (enforced by `grpc_tls_enabled: true` in Ansible). Key in GetSecret response is encrypted at transport layer. | Verify TLS cert pinning in gRPC channel options |
| 5 | Unauthorized secret access | Shield's `ShieldPermissionInterceptor` checks `shield:secrets:read` on the ContextToken before returning any secret | Integration test: token without `shield:secrets:read` → PERMISSION_DENIED |
| 6 | Tenant isolation | `_validate_tenant_access()` in Shield verifies `token.can_access_tenant(tenant_id)`. Secret paths are prefixed with `{tenant_id}/` | Unit test: tenant A cannot fetch tenant B's secrets |
| 7 | PII in external API calls | Anonymization pipeline runs before `fetch_secret` if `anonymize_enabled=true`. PostMaskScanner verifies no PII leaked. | End-to-end test: send prompt with PII → verify external API receives only anonymized tokens |
| 8 | Audit completeness | Both `egress.secret_fetch` and `egress.api_call` events are logged. Even on error, the audit node runs. | Verify JSON-lines audit log contains entries for all test calls |

## dependencies

ContextZero needs `httpx` for async HTTP calls:

```toml
# cu/zero/pyproject.toml — add to [project.dependencies]
"httpx>=0.27.0",
```

## implementation milestones

1. ⬜ Add `egress_*` fields to `ZeroState` in `graph.py`
2. ⬜ Implement `fetch_secret_node` (gRPC client to Shield `GetSecret`)
3. ⬜ Implement `execute_http_node` (httpx async client)
4. ⬜ Implement `wipe_secret_node` (session + key destruction + gc)
5. ⬜ Build `build_egress_graph()` with conditional anonymize/deanonymize edges
6. ⬜ Add `Egress` RPC to `zero.proto` and regenerate stubs
7. ⬜ Implement `Egress` method in `ZeroServicer`
8. ⬜ Add `EGRESS_*` event types to `AuditEventType` in Shield
9. ⬜ Add `log_egress_event` helper to `AuditTrail`
10. ⬜ Add `egress` tool type to Router's `tool_factory.py`
11. ⬜ Create `ZeroClient.egress()` in `contextcore.sdk.clients.zero`
12. ⬜ Update Zero's service ContextToken to include `shield:secrets:read`
13. ⬜ Unit tests: secret wipe verification, tenant isolation, permission checks
14. ⬜ Integration test: Router → Zero → Shield → external API (mocked httpx)
15. ⬜ Update `contextzero-fulldoc.md` with egress proxy documentation

## done criteria

- Router can register an `egress`-type tool via manifest and dispatch external API calls without ever holding an API key
- Zero fetches API keys from Shield, executes the HTTP call, and wipes the key — verifiable via empty `_keys` dict post-call
- Shield records `egress.secret_fetch` and `egress.api_call` audit events in JSON-lines format
- Existing privacy pipeline (`build_zero_graph()`) is unchanged and all 108 tests continue to pass
- PII anonymization works correctly in egress mode when `anonymize_enabled=true`
- All new nodes have unit tests; end-to-end test covers the full Router→Zero→Shield→API flow
