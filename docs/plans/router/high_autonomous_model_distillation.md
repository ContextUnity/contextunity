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
