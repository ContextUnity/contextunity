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
