---
id: PLAN-004
title: "Provider CLI Subscriptions, Local Execution, and Transport Virtualization"
doc_type: plan
profile: in_place
status: planned
---

# Provider CLI Subscriptions, Local Execution, and Transport Virtualization

Area: `router` (queued).

## 1. Executive summary and architectural purpose

Developers frequently maintain flat-rate personal or enterprise subscriptions (OpenAI ChatGPT Plus/Pro via `codex` CLI, Anthropic Claude Pro/Team via `claude` CLI, and Google One AI Premium via `antigravity` / Gemini CLI) alongside local open-weight inference backends (Ollama, vLLM). Integrating these subscription-backed tools allows developers to run intensive agentic workflows, code analysis, and refactoring loops locally without burning metered API credits.

However, **project manifests (`contextunity.project.yaml`) must never be polluted with developer-specific CLI paths, local host commands, or private credentials**. A project manifest must remain an immutable, declarative specification shared across teams, CI/CD runners, and production deployments.

This document formalizes three architectural integration options for ContextRouter, evaluates their lifecycle trade-offs, and details the necessary security and streaming transport boundaries in accordance with Phase P5-X (ACP & Local-Subscription Adoption) and ADR-0023.

---

## 2. Invariants and operational boundaries (Phase P5-X alignment)

> [!IMPORTANT]
> **INV-OPERATOR-LOCAL-ONLY**: Subscription adapters and CLI subprocess drivers are strictly operator-local, single-user, loopback executions (e.g. `contextunity local` or Zed/ACP ingress). They must fail closed for shared server deployments, multi-tenant cloud runners, and scheduled Worker queues.

> [!IMPORTANT]
> **INV-SUBSCRIPTION-ACCOUNTING**: Model executions backed by subscription CLIs record `billing_mode: "subscription"`. Token counts (`input_tokens`, `output_tokens`) are recorded in telemetry, but `cost_micros` is recorded as `None` (`unknown`/`not_applicable`), **never $0.00**. Monetary Level 3 budget preflight is bypassed, but Level 1 invocation token ceilings and model context limits remain strictly enforced.

> [!IMPORTANT]
> **INV-CREDENTIAL-ZERO-TOUCH**: Router never accepts or parses raw subscription passwords or OAuth refresh tokens in manifests or gRPC requests. The CLI adapters inherit the operator's active OS login session (`~/.codex/`, `~/.claude/`, OS Keychain, or `gcloud auth`).

> [!IMPORTANT]
> **INV-STREAM-NORMALIZATION**: Subprocess stdout streams (NDJSON or JSON-RPC over stdio) must be parsed into the canonical `AsyncIterator[ModelStreamEvent]` (`TextDeltaEvent`, `ToolCallEvent`, `UsageEvent`, `FinalTextEvent`), ensuring complete behavioral parity with HTTP API providers.

---

## 3. Comparison of three implementation options

```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                        Architectural Options Overview                                  │
├────────────────────┬─────────────────────────────┬─────────────────────────────────────┤
│ Option             │ Resolution Seam             │ Key Characteristic                  │
├────────────────────┼─────────────────────────────┼─────────────────────────────────────┤
│ Option 1: Runtime  │ ModelRegistry.create_llm()  │ Transparent transport swap          │
│ Virtualization     │                             │ (API client -> CLI stdio subprocess)│
├────────────────────┼─────────────────────────────┼─────────────────────────────────────┤
│ Option 2: Compiler │ Manifest Compiler           │ AST/DAG rewrite via local           │
│ Overlay            │ (ConfigResolver deep_merge) │ git-ignored .contextunity/local.yaml│
├────────────────────┼─────────────────────────────┼─────────────────────────────────────┤
│ Option 3: Conductor│ select_model_runtime()      │ Tiers (balanced, fast) prioritize   │
│ Tier Dispatch      │ (CheapestViable engine)     │ 0-cost local CLI over cloud API     │
└────────────────────┴─────────────────────────────┴─────────────────────────────────────┘
```

---

### Option 1: Runtime Transport Virtualization in `ModelRegistry` (Recommended)

#### Mechanics
1. **Pristine Manifest**: The project manifest in git continues to declare canonical provider models:
   ```yaml
   router:
     config:
       model_pools:
         general_coding:
           type: llm
           strategy: fallback
           models:
             - name: anthropic/claude-sonnet-5-5
             - name: openai/gpt-6-luna
   ```
2. **C0 Host Environment Resolution**:
   When Router starts in local developer mode (`contextunity local` or ACP), it checks C0 configuration:
   `CU_ROUTER_CLI_SUBSCRIPTIONS=auto` (or `claude,codex,antigravity`).
3. **Transport Swapping in `ModelRegistry.create_llm()`**:
   When a graph node requests `runtime.ports.registry.create_llm("anthropic/claude-sonnet-5-5")`:
   - `ModelRegistry` inspects whether the operator environment has an authenticated, healthy CLI binary for `anthropic` (e.g. `which claude` returns a binary and `~/.claude/` session exists).
   - If **yes**: returns an instance of `ClaudeCodeCLIAdapter` (deriving from `BaseLLM`).
   - If **no** (or in CI/Production): returns the standard `AnthropicLLM` (HTTPS REST API).
4. **Resilient Fallback**:
   If the subscription CLI encounters rate limits or exhaustion, the adapter raises `QuotaExhaustedError`. The existing `ModelPoolExecutor` catches it and immediately falls back to the next candidate (or cloud API).

#### Trade-offs
- **Pros:**
  - Zero manifest pollution; no local configuration files needed for basic developer flow.
  - Dynamic runtime failover: seamless fallback to cloud API if the CLI tool crashes or exhausts message caps.
  - Uniform contract: LangGraph nodes, Cortex executors, and evaluators see identical `BaseLLM` interface.
- **Cons:**
  - Implicit behavior: developers must understand that having a logged-in CLI redirects API calls through local stdio. Requires explicit observability logging on model initialization.

---

### Option 2: Compilation-Time Rewrite via Local Overlay (`.contextunity/local.yaml`)

#### Mechanics
1. **Base Manifest**: Remains clean in repository tracking (`contextunity.project.yaml`).
2. **Local Overlay File**: Developer maintains an untracked (git-ignored) overlay file in `.contextunity/local.yaml` (or passes `--profile=local-subscription` to compiler):
   ```yaml
   # .contextunity/local.yaml (git-ignored)
   router:
     model_overrides:
       "anthropic/claude-sonnet-5-5": "cli/claude/claude-sonnet-5-5"
       "openai/gpt-6-luna": "cli/codex/gpt-6-luna"
   ```
3. **Compiler Pass**:
   The manifest compiler (`CompilerManifestConfig` / `_deep_merge`) substitutes candidate model names before building the LangGraph execution DAG.
4. **Compilation Output**:
   The generated LangGraph node specification explicitly contains `model: "cli/claude/claude-sonnet-5-5"`.

#### Trade-offs
- **Pros:**
  - Completely explicit and auditable: inspection of the compiled graph shows exact CLI bindings.
  - Fail-early validation: compiler rejects the build immediately if the declared CLI is missing, before runtime execution begins.
- **Cons:**
  - Static brittleness: if the subscription expires or hits a rate limit mid-run, the compiled DAG cannot dynamically switch back to the paid API without recompilation or complex explicit fallback pool trees.
  - Requires maintaining local overlay files across developer workstations.

---

### Option 3: Conductor Dynamic Capability-Tier Dispatch

#### Mechanics
1. **Tier Declarations**:
   Nodes in manifests declare capability tiers (codified in ADR-0023) rather than pinned vendor names:
   ```yaml
   router:
     config:
       model_pools:
         general_coding:
           type: llm
           strategy: fallback
           tier: balanced  # ADR-0023 balanced tier
   ```
2. **Conductor Catalog Evaluation**:
   At runtime, `select_model_runtime()` inspects candidates matching `tier: balanced`:
   - Production Cloud: Evaluates `openai/gpt-6-luna` ($0.10/$0.50), `anthropic/claude-sonnet-5-5` ($2/$10), `vertex/gemini-3.7-flash` ($0.825/$4.125).
   - Local Operator Mode: Registers virtual candidate `cli/codex/gpt-6-luna` and `cli/claude/claude-sonnet-5-5` with `$0.00 spend` (subscription).
3. **CheapestViable Candidate Selection**:
   The Conductor places the 0-spend local subscription candidates at the head of the fallback chain. The sequential pool executor runs the local CLI first; upon failure, it gracefully advances to the standard cloud candidate.

#### Trade-offs
- **Pros:**
  - Cleanest architectural abstraction: decouples business workflows completely from vendor naming.
  - Integrates natively with the 3-level budget hierarchy and Conductor cost optimization.
- **Cons:**
  - Requires workflows and nodes to be authored using tiers rather than explicit vendor model names.

---

## 4. Subprocess stdio transport normalization

Each CLI vendor outputs streamed execution differently. A unified `BaseCLIAdapter` normalizes these transports into standard ContextUnity events:

```python
class BaseCLIAdapter(BaseLLM):
    """Abstract subprocess stdio bridge for provider CLI agents."""

    def __init__(self, cli_binary: str, base_args: list[str]) -> None:
        self.cli_binary = cli_binary
        self.base_args = base_args

    async def _stream(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        **kwargs: object,
    ) -> AsyncIterator[ModelStreamEvent]:
        cmd = [self.cli_binary, *self.base_args]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            async for raw_line in process.stdout:
                event = self._parse_vendor_event(raw_line.decode("utf-8"))
                if event is not None:
                    yield event
            await process.wait()
            if process.returncode != 0:
                stderr_text = (await process.stderr.read()).decode("utf-8")
                raise ModelTransportError(f"CLI exited with {process.returncode}: {stderr_text}")
        except Exception:
            process.kill()
            raise
```

### Vendor Event Mapping

1. **Claude Code CLI (`claude --output-format stream-json`)**:
   - `{"type": "content_block_delta", "delta": {"text": "..."}}` $\rightarrow$ `TextDeltaEvent(delta=...)`
   - `{"type": "message_delta", "usage": {"output_tokens": 42}}` $\rightarrow$ `UsageEvent(output_tokens=42)`
   - `{"type": "message_stop"}` $\rightarrow$ `FinalTextEvent(...)`

2. **OpenAI Codex CLI (`codex exec --json`)**:
   - NDJSON stream with `{"chunk": "..."}` $\rightarrow$ `TextDeltaEvent(delta=...)`
   - `{"usage": {"prompt_tokens": 120, "completion_tokens": 45}}` $\rightarrow$ `UsageEvent(...)`

3. **Google Antigravity CLI (ACP / stdio JSON-RPC)**:
   - `{"method": "session/update", "params": {"content": "..."}}` $\rightarrow$ `TextDeltaEvent(...)`
   - Notification completion $\rightarrow$ `FinalTextEvent(...)`

---

## 5. Phasing and delivery recommendation

1. **Phase 1 (Recommended Foundation)**:
   Implement **Option 1 (Runtime Transport Virtualization)** in `services/router/src/contextunity/router/modules/models/llm/cli/`.
   - Adds `CodexCLIAdapter`, `ClaudeCodeCLIAdapter`, and `AntigravityCLIAdapter`.
   - Modifies `ModelRegistry.create_llm` to conditionally route to CLI when local subscription mode is active.
   - Requires zero manifest changes, zero compiler modifications, and allows immediate use with existing graphs.

2. **Phase 2 (Declarative Tier Optimization)**:
   Connect CLI candidates to **Option 3 (Conductor Tier Dispatch)** so workflows using `tier: balanced` automatically benefit from local subscriptions with seamless cloud fallback.
