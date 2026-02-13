# Security Hardening for RAG (Enterprise)

## Summary

This plan is the **enterprise baseline** for:
- prompt injection defenses,
- context isolation,
- safe logging + monitoring hooks.

## Source-of-truth (existing detailed plans)

Use these as the detailed implementation references:
- `/home/oleksii/Projects/contextrouter-plan/security/high-rag-chatbot-security-hardening.md`
- `/home/oleksii/Projects/contextrouter-plan/security/high-contextrouter-rag-security.md`

## Enterprise requirements (checklist)

- **Guardrails**:
  - pre-LLM guard node (deterministic first)
  - optional post-generation output guard
- **Context isolation**:
  - retrieved context treated as **untrusted data**
  - passed separately from system policy (no “context inside system prompt”)
- **Safe logging**:
  - never log full prompts or full retrieved context
  - emit bounded, redacted previews only
- **Monitoring hooks**:
  - structured security flags (`security_decision`, `security_flags_count`)
  - trace tags (bounded cardinality)

## Success Criteria

- Known injection attempts are blocked or safely handled
- No system prompt/policy leaks in outputs (regression tests)
- Security signals are searchable in observability tooling

