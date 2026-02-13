# Gardener Enrichment Architecture

## Overview

The Gardener enrichment system uses a **hybrid approach** combining speed and intelligence:

```
┌─────────────────────────────────────────────────────────────────┐
│                    GARDENER ENRICHMENT FLOW                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   ┌──────────────┐    ┌──────────────┐    ┌──────────────┐     │
│   │   BATCH      │    │   AGENTIC    │    │    MANUAL    │     │
│   │  (Fast)      │    │  (Smart)     │    │    (UI)      │     │
│   └──────┬───────┘    └──────┬───────┘    └──────┬───────┘     │
│          │                   │                   │              │
│          ▼                   ▼                   ▼              │
│   ┌──────────────────────────────────────────────────────────┐ │
│   │                   Product Queue                          │ │
│   │   [pending] → [processing] → [enriched|needs_review]     │ │
│   └──────────────────────────────────────────────────────────┘ │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

## Three Processing Modes

### 1. Batch Mode (Default) — Fast, Deterministic

**When:** Scheduled batch jobs, high volume (1000+ products/day)

**Characteristics:**
- Linear pipeline: `fetch → classify → NER → KG → write`
- Single LLM call per step
- ~2-5 seconds per product
- Low cost

**Triggers:**
- Cron scheduler (e.g., every 15 minutes)
- Queue threshold (e.g., >100 pending products)
- API call: `POST /api/gardener/batch`

**Fallback → Agentic:**
If batch enrichment returns `confidence < 0.7` on taxonomy:
```python
if result.taxonomy_confidence < CONFIDENCE_THRESHOLD:
    await queue_for_agentic(product_id, reason="low_confidence")
```

### 2. Agentic Mode — Smart, Adaptive

**When:** Low confidence, complex products, new categories

**Characteristics:**
- ReAct loop: `think → act → observe → repeat`
- LLM decides which tools to call
- Can query Knowledge Graph for disambiguation
- ~10-30 seconds per product
- Higher cost (multiple LLM calls)

**Triggers:**
- Fallback from batch mode (`confidence < 0.7`)
- Manual trigger from UI
- API call: `POST /api/gardener/agentic/{product_id}`

**Fallback → Manual:**
If agentic mode requests human review:
```python
if action == "request_human_review":
    await queue_for_manual_review(product_id, reason=action.reason)
```

### 3. Manual Mode — Human-in-the-Loop

**When:** Ambiguous cases, new category creation, quality assurance

**Characteristics:**
- UI-based review interface
- Human validates/corrects enrichment
- Creates new KG entities if needed
- Trains system for future automation

**Triggers:**
- Agentic mode `request_human_review`
- User clicks "Review" in Commerce UI
- QA sampling (random % of enriched products)

## Decision Flow

```
                    ┌─────────────────┐
                    │  New Product    │
                    └────────┬────────┘
                             ▼
                    ┌─────────────────┐
                    │  Batch Process  │
                    └────────┬────────┘
                             ▼
                   ┌──────────────────┐
                   │ Confidence ≥ 0.7? │
                   └────────┬─────────┘
                      YES   │   NO
                       ↓    │    ↓
               ┌───────────┐│┌───────────────┐
               │  DONE ✅  │││ Agentic Mode  │
               └───────────┘│└───────┬───────┘
                            │        ▼
                            │ ┌────────────────┐
                            │ │ Human Review?  │
                            │ └───────┬────────┘
                            │    NO   │   YES
                            │    ↓    │    ↓
                            │┌───────┐│┌─────────────┐
                            ││DONE ✅│││ Manual UI   │
                            │└───────┘│└──────┬──────┘
                            │         │       ▼
                            │         │   DONE ✅
                            │         │       │
                            └─────────┴───────┘
```

## Configuration

```yaml
# contextrouter.yaml
gardener:
  # Batch mode settings
  batch:
    enabled: true
    schedule: "*/15 * * * *"  # Every 15 minutes
    batch_size: 50
    confidence_threshold: 0.7  # Fallback to agentic if below
    
  # Agentic mode settings
  agentic:
    enabled: true
    max_iterations: 10
    tools:
      - search_taxonomy
      - extract_entities
      - query_knowledge_graph
      - update_product_enrichment
      - request_human_review
      
  # Manual review settings
  manual:
    queue_name: "gardener:manual_review"
    qa_sampling_rate: 0.05  # 5% random QA sampling
```

## API Endpoints

### Commerce API

```
# Batch processing
POST /api/gardener/batch
Body: { "tenant_id": "...", "batch_size": 50 }

# Agentic single product
POST /api/gardener/agentic/{product_id}
Body: { "force": true }  # Skip batch, go straight to agentic

# Manual review queue
GET  /api/gardener/review/queue
POST /api/gardener/review/{product_id}
Body: { "taxonomy": "...", "brand": "...", "approved": true }

# Trigger modes
POST /api/gardener/trigger/batch
POST /api/gardener/trigger/agentic?product_ids=1,2,3
```

### Worker Scheduler

```python
# Scheduled batch job
@scheduler.cron("*/15 * * * *")
async def gardener_batch_job():
    await run_gardener_batch(
        tenant_id="default",
        batch_size=50,
        fallback_to_agentic=True,
    )

# Queue-based agentic processing
@worker.task("gardener:agentic")
async def process_agentic(product_id: int):
    await run_agentic_enrichment(product_id)
```

## Metrics & Monitoring

Track these metrics to optimize the hybrid approach:

| Metric | Description | Target |
|--------|-------------|--------|
| `gardener.batch.processed` | Products processed in batch | - |
| `gardener.batch.confidence_avg` | Average taxonomy confidence | > 0.8 |
| `gardener.agentic.fallback_rate` | % falling back to agentic | < 10% |
| `gardener.agentic.iterations_avg` | Avg iterations per product | < 5 |
| `gardener.manual.queue_size` | Products awaiting review | < 100 |
| `gardener.manual.review_time_avg` | Avg time to review | < 2 min |

## Cost Optimization

| Mode | LLM Calls | Cost per Product | When to Use |
|------|-----------|------------------|-------------|
| Batch | 3-5 | ~$0.002 | Standard products |
| Agentic | 5-15 | ~$0.01-0.05 | Complex/uncertain |
| Manual | 0 | Labor cost | Ambiguous/new |

**Recommendation:** Tune `confidence_threshold` based on:
- If manual queue grows too fast → increase threshold (more agentic)
- If costs too high → decrease threshold (less agentic)
- If quality drops → decrease threshold (more agentic)
