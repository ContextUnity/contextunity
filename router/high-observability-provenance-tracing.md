# Observability: End-to-End Provenance + Structured Tracing (Enterprise)

## Problem Statement

Enterprise deployments need:
- audits (“why did the agent do this?”),
- fast debugging (node/tool/LLM spans),
- regression detection (changes in retrieval, tool routing, safety decisions),
without leaking secrets or user data.

Today, pieces exist (e.g., Langfuse spans in the RAG hardening plan), but there is no single **end-to-end** provenance/tracing contract.

## Target Architecture

### A. Trace context contract

- Every inbound request gets a stable `trace_id`
- Each graph node execution gets a `span_id` (nested under `trace_id`)
- Each tool/connector/provider call is a child span
- Provenance always includes:
  - `source`: connector/provider identity
  - `envelope`: `BisquitEnvelope` metadata (who/when/what), and `envelope.add_trace("<stage>")` stages
  - `retrieval`: query, filters, top-k, rerank info (redacted + bounded)

### B. Redaction-first structured logs

- JSON logs only (no free-form multi-line prompt dumps)
- Safe previews (length-bounded) for user query / retrieved snippets
- Explicit denial of logging:
  - raw secrets
  - full system prompts
  - full retrieved context payloads (store only hashes/ids + bounded excerpts)

### C. Export targets

- **Primary**: Langfuse (agent spans + retrieval spans)
- **Secondary (Enterprise)**: OpenTelemetry exporter (trace pipeline to existing platform)
- **Audit sink**: append-only, queryable store for governance (metadata-only + redacted)

## Implementation Steps

### Phase 1 — Define trace primitives (contract)

- Define common fields:
  - `trace_id`, `parent_span_id`, `span_id`
  - `tenant_id`, `user_id` (where available)
  - `environment`, `release`
  - `security_decision`, `security_flags_count` (bounded)
- Specify what is forbidden to log.

### Phase 2 — Propagate trace context through the brain

- Ensure `BisquitEnvelope` (and/or state) carries trace context.
- Add `envelope.add_trace(...)` at every transformation boundary:
  - ingest → normalize → persist
  - retrieve → rerank → format → generate

### Phase 3 — Span coverage

- Node spans: start/end timestamps, node name, inputs/outputs metadata (redacted)
- Tool spans: tool name, args metadata (redacted), outcome, retries
- Retrieval spans: provider query metadata, corpus ids, timing
- LLM spans: model name, token counts, safety mode (no prompt body)

### Phase 4 — Regression detection hooks

- Record “decision facts” per request (bounded):
  - chosen intent/route
  - top sources used (ids/types)
  - refusal vs answer (and why)
- Add a minimal eval harness that compares decision facts across releases.

## Security Considerations

- Logs/traces are considered sensitive; enforce:
  - per-tenant access control
  - retention limits
  - encryption at rest
- Avoid high-cardinality tags (do not tag with raw user query, URLs, or arbitrary strings).

## Testing Strategy

- Unit tests:
  - trace context propagates through a small graph
  - redaction: forbidden fields never appear in emitted events
- Integration tests:
  - spans emitted for node/retrieval/tool in a representative run

## Success Criteria

- 100% of requests have `trace_id`
- 100% of node executions emit a span
- Retrieval/tool/LLM spans present for relevant runs
- No sensitive data leaks to logs/traces (validated by tests)

## Related Plans

- `/home/oleksii/Projects/contextrouter-plan/security/high-rag-chatbot-security-hardening.md`
- `/home/oleksii/Projects/contextrouter-plan/security/high-contextrouter-rag-security.md`
- `/home/oleksii/Projects/contextrouter-plan/security/high-enterprise-security-controls.md`

