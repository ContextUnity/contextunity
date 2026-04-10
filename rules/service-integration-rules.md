---
trigger: always_on
---

# Service Integration Rules

## The Golden Rules (From Experience)

These rules came from real implementation errors. Follow them strictly.

### 1. ContextUnit Protocol (Universal Data Contract)

**All gRPC calls MUST use ContextUnit.** Domain-specific data goes in `payload`.

```python
# ✅ CORRECT: Use ContextUnit for all gRPC calls
from contextunity.core import ContextUnit, brain_pb2_grpc, context_unit_pb2

unit = ContextUnit(
    payload={"tenant_id": "abc", "query_text": "search terms", "limit": 10},
    provenance=["my_service:search"],
)
response_pb = await stub.Search(unit.to_protobuf(context_unit_pb2))
result = ContextUnit.from_protobuf(response_pb)

# ❌ WRONG: Using domain-specific proto messages (DEPRECATED)
# request = brain_pb2.SearchRequest(tenant_id="abc", query="term")  # DON'T DO THIS
```

**Before using any gRPC method:**
1. Open `cu.core/protos/{service}.proto`
2. Find the `service` block - all methods use `(ContextUnit) returns (ContextUnit)`
3. Check payloads.py in the service for expected payload fields

### 2. Temporal Schedule vs Worker

**Schedules ≠ Workers.** They are different concepts.

| Concept | What it does |
|---------|-------------|
| **Worker** | Listens for and executes tasks |
| **Schedule** | Triggers workflows at specified times |
| **Workflow** | The actual code that runs |

**Common mistake:** Starting a worker and expecting workflows to run automatically.

**Correct approach:**
```python
# Step 1: Start worker (can run forever)
python -m myapp worker

# Step 2: Create schedule (one-time, or check if exists)
python -m myapp schedule

# Step 3: Optionally trigger manual run
python -m myapp run
```

### 3. Proto Import Fixes

Generated `*_pb2_grpc.py` files need import fixes:

```bash
# After running grpc_tools.protoc, fix imports:
sed -i 's/^import \([a-z_]*\)_pb2 as/from . import \1_pb2 as/' src/cu.core/*_pb2_grpc.py
```

### 4. ContextUnit Field Names

The `ContextUnit` structure uses specific field names:

| Field | Purpose |
|-------|---------|
| `payload` | Actual data content (**NOT** `metadata`) |
| `unit_id` | Unique identifier |
| `trace_id` | Request lifecycle tracking |
| `provenance` | Journey trace |
| `metrics` | Latency, cost, tokens |

**Common mistake:** Using `unit.metadata` instead of `unit.payload`.

### 5. LLM JSON Parsing

LLM responses often contain markdown around JSON. Always:

1. Strip markdown code blocks
2. Find JSON array/object boundaries
3. Handle parse failures with fallback

```python
# Pattern for extracting JSON from LLM response
import re
import json

text = llm_response.text

# Try to find JSON array
match = re.search(r'\[\s*\{', text)
if match:
    start = match.start()
    # Find matching ]
    depth = 0
    for i, char in enumerate(text[start:]):
        if char == '[': depth += 1
        elif char == ']': depth -= 1
        if depth == 0:
            json_str = text[start:start+i+1]
            break

    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        data = fallback_method()
```

### 6. Brain Storage

Brain is the **single source of truth** for persistent data.

| Layer | Use For |
|-------|---------|
| Brain (PostgreSQL + pgvector) | All persistent data, vectors, search |
| Temporal | Workflow state, execution history |
| Local DB | **NEVER** - no local databases in projects |

**Common mistake:** Creating local `init.sql` with duplicate tables.

**Correct approach:**
- Use Brain's modular schema: `build_schema_sql(include_news_engine=True)`
- Pass `tenant_id` to all Brain operations
- Let Temporal track workflow state

### 7. Embeddings Configuration

Configure embeddings via environment variables:

| Variable | Values | Description |
|----------|--------|-------------|
| `EMBEDDER_TYPE` | `openai`, `local` | Which embedder to use |
| `OPENAI_API_KEY` | `sk-...` | Required for OpenAI |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small` | Model choice |

**Vector dimensions must match schema:**
- OpenAI `text-embedding-3-small`: 1536
- OpenAI `text-embedding-3-large`: 3072
- Local `all-mpnet-base-v2`: 768

### 8. Service Architecture Pattern

Every ContextUnity project follows this pattern:

```
┌─────────────────────────────────────────┐
│           YOUR PROJECT                   │
│  (Temporal Worker + UI/Bot)             │
└─────────────────────────────────────────┘
              │           │
              ▼           ▼
┌──────────────────┐  ┌──────────────────┐
│  CONTEXT ROUTER  │  │    TEMPORAL      │
│  (LLM Logic)     │  │  (Orchestration) │
│  - Graphs        │  │  - Schedules     │
│  - Agents        │  │  - History       │
└──────────────────┘  └──────────────────┘
              │
              ▼
┌─────────────────────────────────────────┐
│           CONTEXT BRAIN                  │
│  (Data Storage)                          │
│  - PostgreSQL + pgvector                │
│  - Modular schema per project           │
└─────────────────────────────────────────┘
```

**Key rules:**
1. **Router** = All LLM/AI logic (graphs, agents, prompts)
2. **Brain** = All data storage (vectors, facts, posts)
3. **Temporal** = All workflow orchestration (not manual scheduling)
4. **Your Project** = Activities, UI, and project-specific config

### 9. Error Handling (Centralized)

All service exceptions MUST inherit from `cu.core.exceptions.ContextUnityError`.

```python
# ✅ CORRECT: Service-specific error inherits from core hierarchy
from contextunity.core.exceptions import ContextUnityError
class ContextbrainError(ContextUnityError): pass

# ✅ CORRECT: Use gRPC error handler from contextunity.core
from contextunity.core.exceptions import grpc_error_handler

@grpc_error_handler
async def MyMethod(self, request, context):
    raise StorageError("DB failed")  # Auto-mapped to UNAVAILABLE

# ❌ FORBIDDEN: Bare Exception subclass
class MyError(Exception): pass  # WILL NOT be caught by gRPC handler!

# ❌ FORBIDDEN: Copy-pasting ErrorRegistry or gRPC handler code
```
