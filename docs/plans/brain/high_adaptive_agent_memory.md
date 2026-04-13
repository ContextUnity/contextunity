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
