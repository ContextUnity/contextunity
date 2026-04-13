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
