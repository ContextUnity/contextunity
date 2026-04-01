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
  - `services/contextrouter/src/contextrouter/modules/retrieval/rag/settings.py` (`RagRetrievalSettings`, `use_runtime_settings(...)`)
  - `services/contextrouter/src/contextrouter/modules/retrieval/rag/types.py` (`RuntimeRagSettings`)
  - `services/contextrouter/src/contextrouter/modules/retrieval/rag/runtime.py` (ContextVar-based runtime override)
- Retrieval behavior depends on settings:
  - `general_retrieval_enabled`, `general_retrieval_initial_count`, `general_retrieval_final_count`
  - per-source caps: `max_books`, `max_videos`, `max_qa`, `max_knowledge` (note: `max_knowledge` is config/env today, not in `RuntimeRagSettings`)
  - generation settings: `model_name`, `temperature`, `max_output_tokens`
- Retrieval orchestration and reranking live in:
  - `services/contextrouter/src/contextrouter/modules/retrieval/`
  - Chat runner: `services/contextrouter/src/contextrouter/cortex/runners/chat.py`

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

- New module: `services/contextworkshop/src/contextworkshop/evals/`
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
- `services/contextworkshop/src/contextworkshop/modules/tools/langfuse_query/`
  - `cli.py` (argparse/typer)
  - `client.py` (Langfuse API wrapper; pagination + retries)
  - `query.py` (query schema + validation)
  - `aggregate.py` (grouping + bucketing)
  - `render.py` (markdown/json outputs)
- `services/contextworkshop/tests/unit/test_langfuse_query_*.py`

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
- **Separation of concerns**: framework lives in `services/contextrouter` and does not import `apps/api`.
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
