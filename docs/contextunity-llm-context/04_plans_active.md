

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

> **Status**: 📋 Planning
> **Priority**: High
> **Blast Radius**: Medium (Brain, Router, Worker)
> **Origin**: Analysis of AI SDK memory engines (Letta, Mem0, Hindsight, Supermemory)
> **Date**: 2026-02-27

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
# FILE: docs/plans/cli/local_execution_mode.md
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
# FILE: docs/plans/cli/mid_sqlite_vec_local_dev.md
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
# FILE: docs/plans/cli/unified_cli.md
# ==========================================================================

# Unified CLI — `contextunity` metapackage

**Status**: 🚧 Planned  
**Package**: `packages/cli/` → PyPI: `contextunity`  
**Command**: `contextunity`

## Goal

Replace the shell-based `start_contextunity_services.sh` with a Python-native CLI that starts Brain, Router, and Worker **in-process** for local development.

## Architecture

```
contextunity up
  └── starts in-process:
      ├── Brain   (contextunity.brain gRPC server on :50051)
      ├── Router  (contextunity.router gRPC server on :50050)
      └── Worker  (contextunity.worker gRPC server on :50052)
```

All services share a single Python process. No separate terminals needed.

## Planned Commands

| Command | Description |
|---------|-------------|
| `contextunity up` | Start all services (Brain, Router, Worker) in-process |
| `contextunity up --only brain,router` | Start specific services |
| `contextunity stop` | Graceful shutdown (via PID file or signal) |
| `contextunity status` | Check health of all services (port + gRPC health check) |
| `contextunity logs` | Tail combined log output |
| `contextunity version` | Show versions of all components |
| `contextunity config` | Show resolved configuration |

## Implementation Phases

### Phase 1: Service launcher
- [ ] `contextunity up` — start Brain, Router, Worker using `asyncio.gather`
- [ ] Graceful shutdown on SIGINT/SIGTERM
- [ ] Combined log output with service-prefixed lines (e.g., `[brain]`, `[router]`)
- [ ] PID file for `contextunity stop`

### Phase 2: Health & status
- [ ] `contextunity status` — check ports + gRPC health
- [ ] `contextunity config` — dump resolved SharedConfig

### Phase 3: Project integration
- [ ] `contextunity init` — scaffold a new project (wraps `new_project` skill)
- [ ] `contextunity connect <project>` — register a project manifest with running Router

### Phase 4: Developer experience
- [ ] `contextunity logs --follow --service brain` — filtered log streams
- [ ] `contextunity shell` — interactive Python REPL with all services imported
- [ ] Auto-detect `contextunity.project.yaml` in CWD and configure accordingly

## Key Design Decisions

1. **In-process, not subprocess** — services share interpreter = faster, lower memory, simpler debugging. For production, use systemd/Docker with individual packages.
2. **Typer + Rich** — consistent with `contextcore` and `contextrouter` CLI conventions.
3. **No new abstractions** — each service already has a `serve()` or equivalent entry point. CLI just orchestrates them.
4. **Config from environment** — same `SharedConfig` / `.env.services` mechanism. No CLI-specific config files.

## Dependencies

```toml
dependencies = [
    "contextunity-core",    # always
    "contextunity-brain",   # Brain gRPC server
    "contextunity-router",  # Router gRPC server  
    "contextunity-worker",  # Worker + Temporal
    "typer>=0.12.0",
    "rich>=13.7.0",
]
```

## Open Questions

- Should Shield and Zero also be included as optional deps (`pip install contextunity[shield,zero]`)?
- Should `contextunity up` also start infrastructure (PostgreSQL, Redis) via Docker if available?
- PyPI name: `contextunity` vs `contextunity-cli`? Current choice: `contextunity` (shorter, canonical).


# ==========================================================================
# FILE: docs/plans/commerce/lexicon-content-generation.md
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
# FILE: docs/plans/commerce/price_list_manager.md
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
# FILE: docs/plans/commerce/product_creation_graph.md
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
# FILE: docs/plans/_infra/high_deployment_orchestration.md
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
# FILE: docs/plans/_infra/high_idempotent_systemd_deployment.md
# ==========================================================================

# Idempotent Deployment: Native systemd (Ansible)

> **Status**: ACTIVE PLAN
> **Created**: 2026-02-16
> **Updated**: 2026-04-01
> **Priority**: HIGH

---

## 1. Problem Statement

Historically, deploying ContextUnity involved convoluted setups. The target architecture strictly enforces a **100% native systemd** deployment managed neutrally via **Ansible**. 
Containers (Docker/LXC) are entirely deprecated for service execution.

---

## 2. Target Architecture (Configuration Management)

1. **Host Environment Prep**: Ansible installs base dependencies (`uv`, Git, system dependencies).
2. **Environment Segregation**: Ansible Vault renders target-specific `.env.services` templates locally, keeping plaintext secrets entirely off Git disks.
3. **Idempotent Application**: Services are reloaded or restated safely natively through Linux capabilities only if structural variables changed.

---

## 3. Thin-Client Philosophy

Previously we attempted to build complex parameterized abstract arrays (`service@commerce` etc.). To maintain sanity:

### Routing Services (Router, Brain)
These maintain consistent standard `systemd` units.

### The Execution Node (contextunity.worker)
**contextunity.worker** is deployed strictly as an intentionally primitive process.
Because the worker is just a remote Temporal client, the infrastructure intentionally avoids over-engineered parameterized systems.
- Utilizes a single generic `contextunity.worker.service` file template.
- Execution payload: `WorkingDirectory=/opt/contextunity/services/worker` and `ExecStart=uv run python -m contextunity.worker`.
- Complex multi-purpose nodes simply define different standard Temporal Task Queues within their individual `.env.services` declaration rather than managing custom daemon template matrices.

---

## 4. Operational Workflow

For minor rapid updates, a decoupled fast-path playbook solely performs a Git checkout, executes `uv sync --frozen` to safely synchronize dependency lockfiles, and sends basic `systemctl restart` events.


# ==========================================================================
# FILE: docs/plans/_infra/high_postgres_production_hardening.md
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
# FILE: docs/plans/_infra/high_public_upstream_sync.md
# ==========================================================================

# Auto-Deploy Plan: Public Upstream Sync

## Strategy: "Public Upstream"

Push curated snapshots of monorepo services to individual public GitHub repositories.

### Repositories

| Repository | Monorepo Path | GitHub Destination |
|---|---|---|
| ContextCore | `services/cu/core/` | `github.com/ContextUnity/contextcore` |
| ContextBrain | `services/cu/brain/` | `github.com/ContextUnity/contextbrain` |
| ContextRouter | `services/cu/router/` | `github.com/ContextUnity/contextrouter` |
| ContextWorker | `services/cu/worker/` | `github.com/ContextUnity/contextworker` |

---

## Architecture

```
contextunity (monorepo)                    GitHub (public upstream)
┌────────────────────────┐                 ┌─────────────────────────┐
│ services/cu/core/  │ ──── sync ────► │ ContextUnity/contextcore│
│ services/cu/brain/ │ ──── sync ────► │ ContextUnity/contextbrain│
│ services/cu/router/│ ──── sync ────► │ ContextUnity/contextrouter│
│ services/cu/worker/│ ──── sync ────► │ ContextUnity/contextworker│
└────────────────────────┘                 └─────────────────────────┘
```

### Sync Direction

**Monorepo → GitHub (one-way)**. Public repos are read-only mirrors.
External PRs are accepted on GitHub and manually cherry-picked into monorepo.

---

## Phase 1: Manual Sync (`cicd/scripts/sync_upstream.sh`)

### Script Behavior

For each repository:

1. **Create temp worktree** — isolate service directory
2. **Copy service files** — `services/<name>/` → temp root
3. **Copy shared files** — `LICENSE.md`, root `.github/` templates
4. **Copy contextcore protos** — `services/cu/core/protos/` → `protos/` (for Brain, Router, Worker)
5. **Strip monorepo-specific files** — remove `uv.lock`, `.venv/`, workspace refs
6. **Rewrite pyproject.toml** — remove `[tool.uv.sources]` workspace references, pin `contextunity.core` to PyPI version
7. **Commit & push** — force-push to `upstream-sync` branch on GitHub
8. **Create PR** — automated PR from `upstream-sync` → `main`

### Script Template

```bash
#!/usr/bin/env bash
set -euo pipefail

MONOREPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SERVICES=("contextcore" "contextbrain" "contextrouter" "contextworker")
GITHUB_ORG="ContextUnity"

for svc in "${SERVICES[@]}"; do
    echo "=== Syncing $svc ==="

    SVC_DIR="$MONOREPO_ROOT/services/$svc"
    TEMP_DIR=$(mktemp -d)
    REPO_URL="git@github.com:$GITHUB_ORG/$svc.git"

    # Clone target repo
    git clone --depth 1 "$REPO_URL" "$TEMP_DIR/repo" 2>/dev/null || {
        echo "Creating new repository for $svc"
        mkdir -p "$TEMP_DIR/repo"
        cd "$TEMP_DIR/repo"
        git init
        git remote add origin "$REPO_URL"
    }

    cd "$TEMP_DIR/repo"
    git checkout -B upstream-sync

    # Sync service files (preserve .git)
    rsync -av --delete \
        --exclude='.git' \
        --exclude='.venv' \
        --exclude='uv.lock' \
        --exclude='__pycache__' \
        --exclude='*.pyc' \
        --exclude='.ruff_cache' \
        "$SVC_DIR/" "$TEMP_DIR/repo/"

    # Copy shared files from monorepo root
    cp "$MONOREPO_ROOT/LICENSE.md" "$TEMP_DIR/repo/" 2>/dev/null || true

    # For non-core services, copy protos
    if [ "$svc" != "contextcore" ]; then
        mkdir -p "$TEMP_DIR/repo/protos"
        cp -r "$MONOREPO_ROOT/services/cu/core/protos/"* "$TEMP_DIR/repo/protos/"
    fi

    # Rewrite pyproject.toml: remove workspace sources
    if [ -f "$TEMP_DIR/repo/pyproject.toml" ]; then
        python3 -c "
import re, sys
content = open('$TEMP_DIR/repo/pyproject.toml').read()
# Remove [tool.uv.sources] section
content = re.sub(r'\[tool\.uv\.sources\].*?(?=\n\[|\Z)', '', content, flags=re.DOTALL)
# Remove [tool.uv.workspace] section
content = re.sub(r'\[tool\.uv\.workspace\].*?(?=\n\[|\Z)', '', content, flags=re.DOTALL)
open('$TEMP_DIR/repo/pyproject.toml', 'w').write(content.strip() + '\n')
"
    fi

    # Commit and push
    git add -A
    git commit -m "sync: upstream from monorepo $(date +%Y-%m-%d)" || echo "No changes"
    git push -u origin upstream-sync --force

    # Cleanup
    rm -rf "$TEMP_DIR"
    echo "=== Done: $svc ==="
done
```

### Usage

```bash
# Manual sync
./cicd/scripts/sync_upstream.sh

# Sync single service
./cicd/scripts/sync_upstream.sh contextcore
```

---

## Phase 2: GitHub Actions Automation

### Trigger

```yaml
# .github/workflows/upstream-sync.yml
name: Upstream Sync
on:
  push:
    branches: [main]
    paths:
      - 'services/cu/core/**'
      - 'services/cu/brain/**'
      - 'services/cu/router/**'
      - 'services/cu/worker/**'
  workflow_dispatch:
    inputs:
      service:
        description: 'Service to sync (or "all")'
        required: true
        default: 'all'
        type: choice
        options: [all, contextcore, contextbrain, contextrouter, contextworker]
```

### Jobs

```yaml
jobs:
  detect-changes:
    runs-on: ubuntu-latest
    outputs:
      services: ${{ steps.detect.outputs.services }}
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 2
      - id: detect
        run: |
          CHANGED=()
          for svc in contextcore contextbrain contextrouter contextworker; do
            if git diff --name-only HEAD~1 HEAD | grep -q "services/$svc/"; then
              CHANGED+=("$svc")
            fi
          done
          echo "services=${CHANGED[*]}" >> "$GITHUB_OUTPUT"

  sync:
    needs: detect-changes
    runs-on: ubuntu-latest
    strategy:
      matrix:
        service: ${{ fromJson(needs.detect-changes.outputs.services) }}
    steps:
      - uses: actions/checkout@v4
      - name: Sync to upstream
        env:
          DEPLOY_KEY: ${{ secrets[format('DEPLOY_KEY_{0}', matrix.service)] }}
        run: |
          ./cicd/scripts/sync_upstream.sh ${{ matrix.service }}
```

### Secrets Required

| Secret | Description |
|---|---|
| `DEPLOY_KEY_contextcore` | SSH deploy key for ContextUnity/contextcore |
| `DEPLOY_KEY_contextbrain` | SSH deploy key for ContextUnity/contextbrain |
| `DEPLOY_KEY_contextrouter` | SSH deploy key for ContextUnity/contextrouter |
| `DEPLOY_KEY_contextworker` | SSH deploy key for ContextUnity/contextworker |

---

## Phase 3: PyPI Publishing

### Trigger

On tag push matching `<service>-v*.*.*`:

```yaml
on:
  push:
    tags:
      - 'contextcore-v*'
      - 'contextbrain-v*'
      - 'contextrouter-v*'
      - 'contextworker-v*'
```

### Build & Publish

```yaml
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - name: Build & publish
        env:
          PYPI_TOKEN: ${{ secrets.PYPI_TOKEN }}
        run: |
          SERVICE=$(echo "${{ github.ref_name }}" | sed 's/-v.*//')
          cd services/$SERVICE
          uv build
          uv publish --token "$PYPI_TOKEN"
```

---

## File Matrix: What Gets Synced

| File/Dir | Core | Brain | Router | Worker | Notes |
|---|---|---|---|---|---|
| `src/` | ✅ | ✅ | ✅ | ✅ | Package source |
| `tests/` | ✅ | ✅ | ✅ | ✅ | Tests |
| `pyproject.toml` | ✅ | ✅ | ✅ | ✅ | Rewritten (no workspace refs) |
| `README.md` | ✅ | ✅ | ✅ | ✅ | — |
| `*-fulldoc.md` | ✅ | ✅ | ✅ | ✅ | Technical reference |
| `CONTRIBUTING.md` | ✅ | ✅ | ✅ | ✅ | — |
| `LICENSE.md` | ✅ | ✅ | ✅ | ✅ | Copied from root |
| `protos/` | ✅ | ✅ | ✅ | ✅ | Core has originals; others get copies |
| `.github/workflows/` | — | — | — | — | Each repo gets its own CI |
| `uv.lock` | ❌ | ❌ | ❌ | ❌ | Excluded |
| `.venv/` | ❌ | ❌ | ❌ | ❌ | Excluded |
| `__pycache__/` | ❌ | ❌ | ❌ | ❌ | Excluded |

---

## Version Sync

Ensure versions in monorepo and upstream repos stay in sync:

1. Bump version in monorepo `services/<svc>/pyproject.toml`
2. Commit to monorepo `main`
3. Auto-sync pushes to upstream repo
4. Tag in monorepo: `git tag contextcore-v0.4.0`
5. Tag triggers PyPI publish

---

## Rollout Plan

1. **Week 1**: Set up deploy keys for all 4 repos, test manual sync script
2. **Week 2**: Run manual sync for all 4 services, verify upstream repos
3. **Week 3**: Add GitHub Actions workflow, test with workflow_dispatch
4. **Week 4**: Enable automatic sync on push to main
5. **Week 5**: Add PyPI publishing workflow, test with pre-release tags


# ==========================================================================
# FILE: docs/plans/_infra/high_systemd_env_files.md
# ==========================================================================

# Production Secret Deployment: Systemd Environment Files

> **Status**: PLANNED (Infrastructure Architecture)
> **Updated**: 2026-04-02
> **Scope**: Ansible Deployment, ContextUnity Services

---

## 1. The Problem with `.env` Files in Production

During local development, storing secrets in `projects/<name>/.env` or `services/<name>/.env` is a highly convenient standard. However, in production deployments on Linux (VPS/Server), keeping `.env` files physically alongside application source code introduces several critical vulnerabilities:
1. **Accidental Commits**: If a developer accesses the server and uses git, secrets might leak.
2. **Path Traversal / LFI**: If a web application (e.g., Django) has a Local File Inclusion vulnerability, attackers often try to read `../../.env`.
3. **Broad Read Permissions**: Application code directories often have relaxed read permissions (e.g., `0644`), meaning any non-root process/user on the container might be able to read the credentials.

## 2. The Native Linux Solution: Systemd Secrets

Instead of relying on application-level `.env` parsers, ContextUnity enforces a **Native Systemd Environment injection** model.

### 2.1 The Secure Storage Path
During deployment, the Ansible playbook creates a highly privileged, root-only directory:
`/etc/contextunity/services/`
The permissions on this directory are strictly `0700` (`chown root:root`). 
Inside, Ansible generates plain-text environment files for each service (e.g., `router.env`, `brain.env`).
These files have `0600` permissions (`chown root:root`). 

**Crucially, the application user (e.g., `www-data` or `contextunity`) CANNOT physically read these files.**

### 2.2 Systemd Injection
By leveraging systemd's natively supported `EnvironmentFile=` directive, we securely bridge the gap.
When systemd launches a service:
```ini
[Unit]
Description=ContextRouter Service

[Service]
User=contextunity
Group=contextunity
WorkingDirectory=/opt/contextunity/services/router
# Systemd reads this file as ROOT before dropping privileges!
EnvironmentFile=/etc/contextunity/services/router.env
ExecStart=/opt/contextunity/.venv/bin/python -m contextrouter.serve
```
1. systemd is a root process. It reads `/etc/contextunity/services/router.env`.
2. It parses the environmental variables into memory.
3. It spawns the Python process and drops privileges to the `contextunity` user.
4. The Python process inherits the environment variables securely in RAM (via `os.environ`), but it **physically lacks the filesystem permissions to read the source `.env` file**.

## 3. Alternative to mTLS
In highly segmented LXC/VPS environments where this pristine root-only security model is applied and physical network isolation (VPC) is guaranteed, operators may optionally omit heavy internal `grpc.secure_channel` mTLS encryption, mitigating performance overhead while maintaining strict credential hygiene.

## 4. Implementation Steps
- [ ] Refactor the Ansible `cu_service` role. Remove the task that templates `.env` into the `/opt/contextunity/services/` path.
- [ ] Create a specific Ansible task block to generate `/etc/contextunity/services/*.env` as strictly `root:root` `0600`.
- [ ] Update all `*.service.j2` templates to point `EnvironmentFile` to the new `/etc/contextunity/...` path.


# ==========================================================================
# FILE: docs/plans/_infra/mid_graceful_shutdown_systemd.md
# ==========================================================================

# Health Checks & Native Graceful Shutdown

> **Status**: PLAN
> **Created**: 2026-02-13
> **Updated**: 2026-04-01
> **Scope**: All Backend Services (Router, Brain, Worker)

---

## 1. Problem Statement

Since migrating away from Docker and Kubernetes to a pure, native **systemd** architecture, complex container orchestration probes (Liveness/Readiness probes) are no longer used. `systemd` intrinsically knows whether the process is alive or crashed.
However, abruptly stopping the Linux process with `systemctl stop` (which issues `SIGTERM`) drops active gRPC queries.

**Goal**: Implement graceful shutdown in our Python gRPC servers so they wait for active tasks to drain before yielding to `systemd` restarts.

---

## 2. Implementation: Core SDK

Add `contextunity.core.health` utility focusing strictly on `SIGTERM` interception gracefully closing `grpc.aio.Server`.

```python
# contextunity.core/health.py

import signal
import asyncio
import logging

logger = logging.getLogger(__name__)

async def serve_with_graceful_shutdown(server: grpc.aio.Server, grace_period_seconds: int = 15):
    """Starts the gRPC server and wires SIGTERM for graceful tear-down."""
    await server.start()

    async def _shutdown():
        logger.info("SIGTERM received. Unbinding port and draining active requests...")
        await server.stop(grace=grace_period_seconds)
        logger.info("Server drained successfully.")

    loop = asyncio.get_event_loop()
    loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(_shutdown()))

    await server.wait_for_termination()
```

---

## 3. Worker (Temporal) Graceful Shutdown

For `contextunity.worker`, we are not running a gRPC server, but rather a `temporalio` worker process. 

1. Catch `SIGTERM` via standard asyncio signals.
2. Trigger the cancellation token injected to the `Worker` runner loop.
3. Await Temporal Worker shutdown (which allows currently running Activities to complete or reach retry boundaries).

---

## 4. Systemd `TimeoutStopSec`

Because Python now handles `SIGTERM` and requests a e.g., 15-second grace period for safe shutdown, the `systemd` unit files must be configured to tolerate this.

For **all** services:
```ini
[Service]
# Ask systemd to wait up to 30 seconds before sending SIGKILL
TimeoutStopSec=30
```

*Note: Docker-compose and Kubernetes YAMLs have been fully decommissioned from this plan in favor of pure systemd service stability.*


# ==========================================================================
# FILE: docs/plans/readme.md
# ==========================================================================

# ContextUnity Plans — Active Inventory

> **Updated**: 2026-02-27
> Automatically aggregated plan inventory.

---

## Summary by Domain

### Brain (2 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/brain/duckdb_analytical_engine.md` | DuckDB Analytical Engine (In-Memory OLAP) | 📋 Planning |
| `plans/brain/high_adaptive_agent_memory.md` | Adaptive Agent Memory (Core Memory, Distillation, Auto-Extract) | 📋 Planning |

### Commerce (1 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/commerce/lexicon-content-generation.md` | Lexicon: AI Content Generation for Products |  Implemented (Phase 1) |

### Root (1 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/SECURITY_MITIGATION_MASTER_PLAN.md` | Security Risk Mitigation — Master Plan (Defense in Depth) | 🟡 In Progress — layers 1–3 implemented, layers 4–6 planned |

### Router (3 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/router/high_rag_settings_evaluation_framework.md` | RAG Settings Evaluation Framework (Config Sweeps + LLM Judging) | Unknown |
| `plans/router/high_runtime_dispatcher_and_sandboxes.md` | Runtime: Always-On Dispatcher & Ephemeral Sandboxes | 📋 Planning |
| `plans/router/rest-gateway-project-persistence.md` | REST Gateway + Redis Persistence for External Projects | Draft |

### Shield (3 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/shield/high_rust_pyo3_performance_core.md` | Rust/PyO3 Performance Core for ContextShield | PLANNED |
| `plans/shield/high_secrets_vault_and_encryption.md` | Secrets Vault & Encryption Engine for ContextShield | PLANNED |
| `plans/shield/mid_grpc_tls_implementation.md` | gRPC TLS Implementation Plan | PLAN |
| *(inline)* | Prompt Integrity — HMAC tamper-proofing & content-addressable versioning | ✅ Implemented (contextcore, contextrouter, contextview) |

### Spatial (4 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/spatial/concept_geospatial_intelligence.md` | ContextSpatial: Geospatial Intelligence Service | 📋 Planning (Conceptual) |
| `plans/spatial/high_google_voice_personal_assistant.md` | Google Voice Engine + Personal RAG Assistant (Postgres KG) | Unknown |
| `plans/spatial/high_voice_ai_livekit_telephony.md` | Voice-AI: LiveKit Telephony & Session Envelope | 📋 Planning |
| `plans/spatial/mid_spatial_indexing.md` | Plan: Spatial Indexing & 3D Mapping | Unknown |

### Unity (12 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/unity/_in_progress/cli_backends_integration.md` | CLI Backends Integration Plan | Conflicts with manifest-first integration; being reconciled |
| `plans/unity/_in_progress/high_deployment_orchestration.md` | Deployment Orchestration & Auto-Registration | Conflicts with manifest-first integration; being reconciled |
| `plans/unity/_in_progress/high_federated_tool_execution.md` | Federated Tool Execution (BiDi Binding) | Conflicts with manifest-first integration; being reconciled |
| `plans/unity/_in_progress/high_idempotent_deploy_lxc_vps.md` | Idempotent Deployment: LXC / VPS (Ansible + Pulumi) | Conflicts with manifest-first integration; being reconciled |
| `plans/unity/_in_progress/high_plugin_architecture.md` | Plugin Architecture | Conflicts with manifest-first integration; being reconciled |
| `plans/unity/high_contextdocs_mcp_server.md` | Workshop MCP — Documentation & DevTools | 📋 Planning |
| `plans/unity/high_enterprise_analytics_platform.md` | Enterprise Analytics Platform | Unknown |
| `plans/unity/high_platform_security_and_licensing.md` | Platform Security, Licensing & Commercial Protection | 📋 Planning |
| `plans/unity/high_postgres_production_hardening.md` | PostgreSQL Production Hardening & Disaster Recovery |  PLANNED |
| `plans/unity/high_public_upstream_sync.md` | Auto-Deploy Plan: Public Upstream Sync | Unknown |
| `plans/unity/mid_health_checks_kubernetes.md` | Health Checks & Kubernetes Readiness | PLAN |
| `plans/unity/service-mesh-plan.md` | ContextUnity Service Mesh Plan | Draft |

### View (1 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/view/high_autonomous_control_panel.md` | ContextView: Autonomous Control Panel (Read-Write Dashboard) | 📋 Planning |

### Workshop (1 active plans)

| File | Title | Status |
|------|-------|--------|
| `plans/workshop/high_pipeline_factory_and_compiler.md` | ContextWorkshop: Pipeline Factory & Meta-Compiler | 📋 Planning |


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
# FILE: docs/plans/router/high_security_mitigation.md
# ==========================================================================

# ContextRouter Security Mitigation Overlay

> **Status**: IN PROGRESS
> **Priority**: CRITICAL
> **Service**: ContextRouter

## Goal
Secure the LLM routing graphs against prompt injection and data exfiltration.

## Open Mitigations

- [ ] **M2.1: Untrusted Context Labeling**: Enforce `[UNTRUSTED CONTEXT]` boundary tags in all RAG prompts (especially `rag_retrieval` and `dispatcher`) to prevent prompt injection from retrieved documents.
- [ ] **M2.2: Input Guard Node**: Implement a `guard_input` LangGraph node at the entrypoint of conversational graphs to pre-filter malicious system prompt overrides.
- [ ] **M2.3: Output Guard Node**: Implement a post-generation scan node to prevent data exfiltration.
- [ ] **M2.4: Security Observability**: Emit `security:blocked` Langfuse metadata tags for any traces halted by the input/output guards.
- [ ] **M2.5: Enforce RAGContextValidator**: Enable `RAGContextValidator` by default across all ContextRouter LLM invocations.


# ==========================================================================
# FILE: docs/plans/router/high_yaml_plugins_migration.md
# ==========================================================================

# Declarative YAML Plugin Architecture

> **Status**: ACTIVE PLAN
> **Created**: 2026-04-01
> **Priority**: HIGH
> **Scope**: ContextRouter Extensibility

---

## 1. Executive Summary

ContextRouter incorporates a declarative plugin architecture engineered to separate custom capabilities (extra graphs, specialized tools, connectors) from the core routing logic. This aligns the Router extension pattern with the Manifest-First pattern utilized on the project side.

This architecture explicitly replaces hardcoded Python tool discovery with a strict, metadata-driven `plugin.yaml` manifest. Core graphs (like the `dispatcher`) remain securely embedded within the Router core, while domain-specific capabilities are injected declaratively, creating a robust boundary between the kernel and the extensions.

---

## 2. Rationale & Use Cases

- **Strict Decoupling**: Projects use `contextunity.project.yaml` to declare what capabilities they consume. The Router uses `plugin.yaml` to declare what capabilities it can provide.
- **Zero-Modification Extension**: Adding a generic graph template (e.g., `seo_optimizer`) only requires dropping a folder with a YAML definition and its Python implementation into the `plugins/` directory, without touching the core `registration.py`.
- **Capability-Based Security**: Plugins run with restricted privileges, obtaining access to core ContextRouter services only through explicitly requested capabilities defined in their manifest.

---

## 3. Architecture Design

### 3.1 Plugin Manifest (`plugin.yaml`)

Every plugin must define its metadata and required capabilities before the Router will load it. The schema is structurally enforced at application startup.

```yaml
name: "contextmed_sql_analytics"
version: "1.0.0"
description: "Specialized medical SQL analytics graph"
requires:
  contextrouter: ">=0.9.0"
capabilities:
  - graphs
entry_point: "plugin.py"
```

### 3.2 Plugin Isolation & Context Mediation

Plugins do not receive ambient access to global ContextUnity variables, databases, or secrets. Instead, they interact via a mediated `PluginContext`. 

If a plugin manifest requests the `- graphs` capability, the `PluginContext` injected at startup exposes the `register_graph()` method. If a plugin attempts to register a tool without the `- tools` capability, the action is denied by the Context boundary.

### 3.3 Lifecycle Hooks

Plugins are strictly managed. The entry point must expose conventional `on_load(ctx)` and configurable `on_unload()` hooks to ensure graceful integration and teardown. This lays the groundwork for future hot-reloading capabilities without requiring full Router restarts.

---

## 4. Implementation Steps

### Phase 1: Core Schema & Scanner Evolution
1. Define a robust Pydantic schema for `PluginManifest` validating the `plugin.yaml` structure.
2. Refactor the existing primitive `scan()` function (which previously just searched for `.py` files) to mandate the presence of a valid `plugin.yaml`.
3. Implement dependency and version compatibility checks before loading the target `entry_point`.

### Phase 2: Capability Mediation
1. Introduce the `PluginContext` class.
2. Ensure the context enforces the capabilities block of the manifest.
3. Update all existing load mechanisms to pass the `PluginContext` to the plugin rather than allowing direct imports of internal registries.

### Phase 3: Migration of Existing Graphs
Migrate domain-specific graphs out of the monolithic `registration.py` and package them into standalone plugins:
- `sql_analytics` -> `plugins/sql_analytics/plugin.yaml`
- `gardener` -> `plugins/gardener/plugin.yaml`
- `rag_retrieval` -> `plugins/rag_retrieval/plugin.yaml`

*(Note: Meta-graphs like the core `dispatcher` remain inside the core source code.)*

### Phase 4: Dynamic Resolution
Update the `RegisterManifest` gRPC handler logic. When a project manifest asks the Router to load specific graphs or tools, the Router resolves this request by querying both its internal core registry and the newly loaded `RouterPlugin` registry dynamically.

---

## 5. Future Considerations

- **Distribution**: Evolving the architecture to support PyPI-based external plugin installation and signature verification for production environments.
- **Sandboxing**: Applying strict execution time limits to plugin-registered tools to prevent external code from halting the async event loop.


# ==========================================================================
# FILE: docs/plans/router/mid_manifest_graph_selection.md
# ==========================================================================

# Dynamic Sub-Graph Injection & Manifest Extension

> **Status**: PLANNED (Extracted from Core Backlog)
> **Updated**: 2026-04-02
> **Scope**: Router, Core SDK

---

## 1. The Goal: Dispatcher as an Extensible Gateway

Initially, the concept was that an Agent could independently pick and invoke different top-level graphs (e.g., calling `graph:medical` or `graph:rag`). However, architecturally, it makes more sense for the Agent to always talk to **one** entrypoint — the `Dispatcher` graph. 

The new goal is to **dynamically inject specific sub-graphs and tools into the Dispatcher** based on the project's requirements. This allows the Dispatcher to act as a universal routing layer that adapts its capabilities (which sub-graphs it can route the user to) based on the specific tenant's manifest configuration.

## 2. Manifest Schema Evolution

Currently, `contextunity.project.yaml` uses the `nodes:` block to define models and basic tools. We will extend the schema so projects can explicitly request entire sub-graphs.

### 2.1 Project Manifest Updates
The `project.yaml` natively supports requesting sub-graphs:
```yaml
graphs:
  - name: "medical_analytics"
    execution: "router" # Loaded inside the Router
  - name: "product_writer"
    execution: "router"
nodes:
  - name: "harvester_tool"
    execution: "federated" # Loaded inside the local project
```

## 3. Router-Side Integration & The Plugins Link

When the Router receives this `RegisterManifest` payload via gRPC:

1. **Plugin Resolution**: The Router checks its available capabilities. The sub-graphs (like `medical_analytics`) are physically provided by the Router's plugin system (see [`high_yaml_plugins_migration.md`](file:///home/oleksii/Projects/contextunity/plans/router/high_yaml_plugins_migration.md)).
2. **Dispatcher Injection**: The `compile_dispatcher_graph()` function becomes dynamic. Instead of a hardcoded set of edges, the Router builds the Dispatcher graph conditionally for that tenant. It injects the `medical_analytics` sub-graph as a callable node/edge within the Dispatcher itself.
3. **Execution Rights**: The `security_guard_node` inside the Dispatcher natively verifies that the incoming `ContextToken` has the `graph:medical_analytics` permission before routing traffic to the injected sub-graph.

## 4. Implementation Steps

- [ ] **Core SDK**: Extend the Manifest Python schema (`contextunity.project.yaml`) to parse and serialize `graphs:` blocks.
- [ ] **AdminService / Registry**: Update the Router's `RegisterManifest` gRPC handler to map requested graphs to locally installed Router Plugins.
- [ ] **Dispatcher Builder**: Modify `compile_dispatcher_graph()` in `builder.py` to accept a list of requested sub-graph implementations and dynamically add them as Sub-Graph nodes.
- [ ] **Security Enforcement**: Ensure token-based permissions intersect with manifest-declared graphs. An agent cannot route to a sub-graph that isn't declared in its project manifest, even if its token allows it.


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
# FILE: docs/plans/_system/high_ecosystem_integration_tests.md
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
# FILE: docs/plans/_system/high_openfang_a2a_bridge.md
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
# FILE: docs/plans/_system/high_platform_security_and_licensing.md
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
# FILE: docs/plans/_system/high_service_mesh_tailscale.md
# ==========================================================================

# ContextUnity Service Mesh & Discovery Architecture

> Created: 2026-02-16
> Updated: 2026-04-02
> Status: Active Architecture
> Location: `plans/unity/`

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
# FILE: docs/plans/_system/high_systemd_creds_and_yaml_config.md
# ==========================================================================

# Systemd-Creds & YAML Service Configuration

> **Priority**: 🟡 HIGH  
> **Status**: 📋 PLANNED (Phase 1 complete)  
> **Created**: 2026-04-11  
> **Scope**: All services (contextunity.core, contextunity.shield, contextunity.router, contextunity.worker, contextunity.view)  
> **Extracted from**: `plans/shield/done/create_project_admin_shield.md` (Part 2)

---

## Problem Statement

ContextUnity services currently store **all** configuration in flat `.env` files. This creates several issues:

1. **Secrets in plaintext**: API keys, encryption keys, and HMAC secrets sit unencrypted on disk in `.env` files.
2. **No structure**: `.env` files don't support nesting, categories, or comments — leading to long, flat lists that are hard to audit.
3. **No type safety**: Everything is a string. Booleans, integers, and lists require ad-hoc parsing.
4. **DevOps friction**: Operators must manually map between Ansible variables, `.env` templates, and Python config classes.

## Solution: 3-Tier Configuration Architecture

```
┌─────────────────────────────────────────────┐
│  Tier 1: systemd-creds (encrypted on disk)  │
│  Only actual secrets. Read via              │
│  _read_credential() from contextunity.core.           │
│                                             │
│  • SHIELD_MASTER_KEY                        │
│  • SHIELD_ENCRYPTION_KEY                    │
│  • CU_PROJECT_SECRET                        │
│  • REDIS_SECRET_KEY                         │
│  • DJANGO_SECRET_KEY (View)                 │
│  • LANGFUSE_SECRET_KEY (Router)             │
│  • ADMIN_TOKEN (per-project)                │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 2: /etc/contextunity/<svc>.yml        │
│  Structured config. Loaded by               │
│  _read_service_config() from contextunity.core.       │
│                                             │
│  • gRPC endpoints and ports                 │
│  • Service URLs (Brain, Router, Worker)     │
│  • Log level and format                     │
│  • TLS settings                             │
│  • Service-specific non-secret config       │
└─────────────────────────────────────────────┘

┌─────────────────────────────────────────────┐
│  Tier 3: .env (development fallback)        │
│  Default for local dev. No changes needed   │
│  for existing workflows. Overridden by      │
│  Tier 1 and Tier 2 when present.            │
└─────────────────────────────────────────────┘
```

**Priority order**: systemd-creds > YAML > .env > defaults

---

## Part 1: systemd-creds (✅ COMPLETE)

### What was done

1. **`_read_credential()`** added to `contextunity.core.config` — reads from `CREDENTIALS_DIRECTORY` (set by systemd), falls back to env var.
2. **Secrets wired through `_read_credential()`**:
   - `SHIELD_MASTER_KEY` — via `SharedSecurityConfig`
   - `SHIELD_ENCRYPTION_KEY` — via `shield/config.py`
   - `CU_PROJECT_SECRET` — via `SharedSecurityConfig`
   - `REDIS_SECRET_KEY` — via `SharedSecurityConfig`
   - `DJANGO_SECRET_KEY` — via `view/config/settings.py`
3. **Ansible infrastructure**:
   - `deploy_one.yml` — provisions encrypted credentials to `/etc/credstore.encrypted/`
   - `service.j2` — `LoadCredentialEncrypted` directives from `svc_cfg.credentials`
   - `no_log: true` on credential provisioning tasks
4. **Security hardening**:
   - `/etc/credstore.encrypted/` has `0700` permissions
   - Credentials are named `{svc}_{credential_name}` to avoid collisions

### Secret inventory

| Service | Credential Name | Source Env Var |
|---------|----------------|----------------|
| Shield | `shield_master_key` | `SHIELD_MASTER_KEY` |
| Shield | `shield_encryption_key` | `SHIELD_ENCRYPTION_KEY` |
| Router | `cu_project_secret` | `CU_PROJECT_SECRET` |
| Router | `redis_secret_key` | `REDIS_SECRET_KEY` |
| Worker | `redis_secret_key` | `REDIS_SECRET_KEY` |
| View | `django_secret_key` | `SECRET_KEY` |
| View | `cu_project_secret` | `CU_PROJECT_SECRET` |
| View | `redis_secret_key` | `REDIS_SECRET_KEY` |

### Ansible configuration example

```yaml
# In group_vars or host_vars:
cu_services:
  shield:
    credentials:
      - { name: shield_master_key, value: "{{ vault_shield_master_key }}" }
      - { name: shield_encryption_key, value: "{{ vault_shield_encryption_key }}" }
  router:
    credentials:
      - { name: cu_project_secret, value: "{{ vault_cu_project_secret }}" }
      - { name: redis_secret_key, value: "{{ vault_redis_secret_key }}" }
```

---

## Part 2: YAML Service Configuration (📋 PLANNED)

### 2.1 Config file location

```
/etc/contextunity/
├── shield.yml
├── router.yml
├── worker.yml
├── view.yml
├── brain.yml
└── zero.yml          # (future)
```

For development: `~/.config/contextunity/<svc>.yml` or `services/<svc>/config.yml`.

### 2.2 YAML schema (per service)

#### Shield (`/etc/contextunity/shield.yml`)

```yaml
service:
  name: contextshield
  version: 0.4.0

grpc:
  host: 0.0.0.0
  port: 50054
  reuse_port: false

tls:
  enabled: false
  ca_cert: /etc/ssl/contextunity/ca.pem
  server_cert: /etc/ssl/contextunity/server.pem
  server_key: /etc/ssl/contextunity/server.key
  client_cert: ""       # mTLS (optional)
  client_key: ""

pki:
  db_path: /opt/contextshield/data/shield.db
  secret_backend: env   # env | postgres | vault
  secret_dsn: ""        # only if backend=postgres
  audit_log_path: /var/log/contextunity/shield-audit.jsonl

logging:
  level: INFO
  json: true

observability:
  otel_enabled: false
  otel_endpoint: ""
```

#### Router (`/etc/contextunity/router.yml`)

```yaml
service:
  name: contextrouter
  version: 0.8.0

grpc:
  host: 0.0.0.0
  port: 50050

endpoints:
  brain: localhost:50051
  worker: localhost:50052
  shield: localhost:50054  # empty = Shield disabled

redis:
  url: redis://localhost:6379/0

langfuse:
  enabled: false
  host: ""
  public_key: ""          # NOTE: if this is a secret, move to systemd-creds

logging:
  level: INFO
  json: true

observability:
  otel_enabled: false
  otel_endpoint: ""
```

#### Worker (`/etc/contextunity/worker.yml`)

```yaml
service:
  name: contextworker
  version: 0.5.0

grpc:
  host: 0.0.0.0
  port: 50052

endpoints:
  brain: localhost:50051
  router: localhost:50050

redis:
  url: redis://localhost:6379/0

temporal:
  host: localhost:7233
  namespace: default

logging:
  level: INFO
  json: true
```

#### View (`/etc/contextunity/view.yml`)

```yaml
service:
  name: contextview
  version: 0.3.0

django:
  debug: false
  allowed_hosts:
    - "*"
  csrf_trusted_origins:
    - "https://admin.example.com"

endpoints:
  brain: localhost:50051
  router: localhost:50050
  worker: localhost:50052

database:
  url: "postgresql://user:pass@localhost/brain"  # shared with Brain

redis:
  url: redis://localhost:6379/0

admin:
  port: 50056

logging:
  level: INFO
  json: true
```

### 2.3 Core implementation

Add to `contextunity.core.config`:

```python
import yaml
from pathlib import Path

_SYSTEM_CONFIG_DIR = Path("/etc/contextunity")
_USER_CONFIG_DIR = Path.home() / ".config" / "contextunity"


def _read_service_config(service: str) -> dict:
    """Load YAML config for a service.
    
    Priority: /etc/contextunity/{service}.yml > ~/.config/contextunity/{service}.yml
    Returns empty dict if no config file found (fall back to env).
    """
    for base in (_SYSTEM_CONFIG_DIR, _USER_CONFIG_DIR):
        path = base / f"{service}.yml"
        if path.is_file():
            return yaml.safe_load(path.read_text()) or {}
    return {}


def _get_nested(config: dict, *keys, default=None):
    """Safely traverse nested YAML config."""
    for key in keys:
        if not isinstance(config, dict):
            return default
        config = config.get(key)
        if config is None:
            return default
    return config
```

Then update `load_shared_config_from_env()`:

```python
def load_shared_config_from_env(service: str = "") -> SharedConfig:
    cfg = _read_service_config(service) if service else {}
    
    return SharedConfig(
        log_level=_get_nested(cfg, "logging", "level", default=os.getenv("LOG_LEVEL", "INFO")),
        log_json=_get_nested(cfg, "logging", "json", default=os.getenv("LOG_JSON", "false")),
        redis_url=_get_nested(cfg, "redis", "url", default=os.getenv("REDIS_URL")),
        # ... etc
    )
```

### 2.4 Ansible template

Create `roles/cu_service/templates/{svc}.yml.j2` per service:

```yaml
# {{ ansible_managed }}
service:
  name: context{{ svc }}

grpc:
  host: {{ svc_cfg.bind_host | default('0.0.0.0') }}
  port: {{ svc_cfg.port }}

{% if svc_cfg.endpoints is defined %}
endpoints:
{% for name, url in svc_cfg.endpoints.items() %}
  {{ name }}: {{ url }}
{% endfor %}
{% endif %}

logging:
  level: {{ svc_cfg.log_level | default('INFO') }}
  json: {{ svc_cfg.log_json | default('true') }}
```

Deploy task:

```yaml
- name: "{{ svc }} - Deploy service config"
  template:
    src: "{{ svc }}.yml.j2"
    dest: "/etc/contextunity/{{ svc }}.yml"
    owner: contextunity
    group: contextunity
    mode: "0644"
  notify: "restart {{ svc }}"
```

### 2.5 Migration strategy

> [!WARNING]
> YAML config is additive. `.env` continues to work unchanged. YAML values take priority when present.

1. **Phase 1** (now): `.env` remains primary. `_read_service_config()` returns `{}`. No behavior change.
2. **Phase 2**: Add `_read_service_config()` to `contextunity.core.config`. Services gain YAML reading with env fallback.
3. **Phase 3**: Create Ansible templates for each service. Deploy YAML alongside `.env`.
4. **Phase 4**: Remove non-secret values from `.env.j2` templates. YAML becomes canonical for config.
5. **Phase 5**: `.env` files contain only developer overrides and local dev defaults.

### 2.6 Files to modify

| File | Change |
|------|--------|
| `core/src/contextunity/core/config.py` | Add `_read_service_config()`, `_get_nested()` |
| `core/pyproject.toml` | Add `pyyaml` dependency |
| `shield/config.py` | Pass `service="shield"` to shared loader |
| `router/core/config/config.py` | Pass `service="router"` to shared loader |
| `worker/config.py` | Pass `service="worker"` to shared loader |
| `view/config/settings.py` | Pass `service="view"` to shared loader |
| `infrastructure/ansible/roles/cu_service/templates/*.yml.j2` | **[NEW]** Per-service YAML templates |
| `infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml` | Add YAML deploy task |

### 2.7 Benefits

- **Structured and auditable**: YAML is self-documenting with categories
- **Type-safe**: Booleans, integers, lists parsed natively
- **Single source of truth**: Ansible generates the YAML → Python reads the YAML
- **Backward compatible**: `.env` remains the fallback, no breaking changes
- **Developer friendly**: Local dev uses `.env`, production uses YAML + systemd-creds

---

## Verification Plan

### Phase 1 (systemd-creds — DONE)

```bash
# Verify _read_credential() fallback logic
uv run python -c "from contextunity.core.config import _read_credential; assert _read_credential('x', 'fb') == 'fb'"

# Verify Shield config reads from shared security
cd services/shield && uv run pytest tests/ -v
```

### Phase 2 (YAML integration — TODO)

```bash
# Unit test: _read_service_config returns empty dict when no file
# Unit test: _read_service_config reads /etc/contextunity/shield.yml
# Unit test: YAML values override env vars
# Integration: service starts with YAML config only (no .env)
```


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
