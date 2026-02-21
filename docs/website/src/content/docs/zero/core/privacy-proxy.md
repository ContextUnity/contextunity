---
title: "Privacy Proxy & Persona Engine"
description: "How ContextZero intercepts, sanitizes, and manipulates outgoing LLM queries via deterministic PII masking and proxy layers."
---

**ContextZero** operates as the strict privacy boundary positioned immediately before external LLM inference execution. It guarantees that sensitive Personally Identifiable Information (PII) is deterministically obfuscated and prevents raw sensitive fields from leaking outside the organization's network.

All outgoing LLM traffic from `ContextRouter` passes through ContextZero when `CONTEXTZERO_ENABLED=true`.

## 1. PII Masking Pipeline

Instead of relying on third-party APIs to remove sensitive data, ContextZero utilizes a local, RegEx and heuristic-based pipeline called the `PIIMasker`.

The transformation process executes as an 8-node LangGraph pipeline:
`request -> anonymize -> check -> forward -> llm -> deanonymize -> output`

### How It Works

1. **Detection & Tokenization**: A user query containing PII (e.g., "Send invoice to john.doe@example.com") is evaluated against configurable entity rules.
2. **Reversible Masking**: The email is replaced with a deterministic token: `[EMAIL_1]`.
3. **RAM-Bound Temporary Storage**: The mapping (`[EMAIL_1]` -> `john.doe@example.com`) is stored securely in an ephemeral `MappingStore` (using AES-256 encryption in RAM) bound to the `trace_id`.
4. **LLM Inference**: The LLM receives "Send invoice to `[EMAIL_1]`" and processes the request without ever seeing the real email address.
5. **Post-LLM Unmasking**: The `PIIUnmasker` hook intercepts the final LLM string and reverses the tokens before transmitting the `ContextUnit` back to the Dispatcher.

This fulfills the core enterprise requirement: *No raw sensitive fields are emitted to external model providers.*

## 2. Persona Engine

Alongside privacy masking, ContextZero hosts the **Persona Engine**, an abstraction layer that injects tailored characteristics into agent interactions dynamically, bound by the session context.

If a `ContextUnit` defines a Persona (e.g., an empathetic Support Agent), ContextZero intercepts the system instructions to merge these behavioral constraints safely into the system prompt prior to LLM forwarding. The Persona configuration resides entirely on the internal servers, masking the true operational directives from adversarial external prompt injection attacks.

## 3. Strict Permission Scopes

ContextZero enforces granular permission checks for each node of the privacy pipeline. To execute these transformations or access the audit trails, the passing `ContextToken` must possess the exact capability:

- `zero:anonymize` (Required to run the PIIMasker or initialize a Persona)
- `zero:deanonymize` (Required to unmask a response string)
- `zero:check_pii` (Required to scan for PII without manipulating the string)
- `zero:audit` (Required to extract anonymization session logs)

If any of these scopes are missing within an enforced environment, `ZeroServicer` RPC calls will throw a `PERMISSION_DENIED` exception.

## 4. Trace Metadata & Auditing
Every operation enacted by the `PrivacyMiddleware` yields audit provenance data attached to the `ContextUnit`.

When tracing to the Brain databases (`agent_traces` table), ContextZero safely logs diagnostics (e.g., `pii_entities_found: 3`, `pii_entities_masked: 3`, `persona_applied: 'support_agent'`) without ever writing the raw values of the PII explicitly into the audit metadata.
