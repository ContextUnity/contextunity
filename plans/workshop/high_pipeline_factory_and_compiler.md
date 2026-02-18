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
# contextworkshop/compiler/parser.py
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
# contextworkshop/compiler/templates/source_imap.py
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
# contextworkshop/compiler/agent.py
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
# contextworker/workflows/deploy_pipeline.py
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
services/contextworkshop/
├── src/contextworkshop/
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
- Files: `deploy/*.py`, `contextworker/workflows/deploy_pipeline.py`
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
