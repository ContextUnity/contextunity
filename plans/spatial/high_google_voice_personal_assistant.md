# Google Voice Engine + Personal RAG Assistant (Postgres KG)

## Overview

Add **voice I/O** support (Google Speech-to-Text + Text-to-Speech) and a **personal assistant** mode built on:
- RAG retrieval
- knowledge graph facts
- Postgres-backed storage (docs + KG)

This plan is **ContextRouter core**: it defines **interfaces and orchestration**. Transport concerns (HTTP/WebSocket, microphone capture, UI) stay in host apps.

## Dependencies

- `../archive/high_postgres_pgvector_knowledge_store.md` (Postgres docs + KG as runtime source of truth)
- Optional (Pro): `./high_unified_memory_architecture.md` (if we want long-term personal memory)

## Goals

- **Voice input**: accept audio streams, transcribe to text (STT).
- **Voice output**: synthesize assistant replies to audio (TTS), with streaming chunks.
- **Personal assistant**:
  - consistent persona + preferences
  - per-user context isolation
  - KG-aware answers (facts retrieved from Postgres KG)
- **Platform agnostic**: the core brain consumes inputs and emits events; no direct HTTP/UI assumptions.

## Non‑Goals

- UI/microphone permissions and device handling (host responsibility).
- Storing raw audio long-term by default (unless explicitly enabled).
- Vendor lock-in: keep provider interface pluggable (Google is default provider).

## Security-by-Design Invariants (MANDATORY)

- **Per-user isolation**: transcripts, settings, and KG/memory access are always scoped by user/tenant context.
- **No raw secrets in config**: credentials are provided by the host via secure runtime configuration.
- **PII minimization**: avoid storing raw audio; store transcripts only if configured; redact where feasible.
- **Bounded resources**: cap audio duration, sample rate, chunk sizes, and STT/TTS concurrency.
- **No arbitrary code execution**: voice output is data-only (audio bytes), not executable payloads.

## Target Architecture

### High-level flow

1. **AudioInput** (stream) → STT → **TextMessage** (normalized)
2. **TextMessage** → RAG + KG retrieval (Postgres) → **AssistantText**
3. **AssistantText** → TTS (stream) → **AudioOutput** chunks

### Interfaces (core)

- `IVoiceSTT` — stream audio → stream transcript chunks
- `IVoiceTTS` — stream text → stream audio chunks
- `VoiceEnvelope` (Bisquit) — provenance + user context + constraints
- `VoiceModeOrchestrator` — handles STT/TTS and routes into the brain graph

### Providers

- Default provider: Google (STT + TTS)
- Pluggable providers via registry (future: Azure, ElevenLabs, local)

## Implementation Plan

### Phase 1 — Core Types + Contracts
- Add typed contracts in `contextrouter.core.types`:
  - `AudioFormat` (sample rate, encoding, channels)
  - `VoiceInputChunk`, `VoiceTranscriptChunk`, `VoiceAudioChunk`
  - `VoiceSettings` (language, voice, speakingRate, pitch, profanity filter, etc.)
- Add `IVoiceSTT` and `IVoiceTTS` interfaces in `contextrouter.core.interfaces`.

### Phase 2 — Google Voice Provider (Modules)
- Implement Google STT provider (streaming where supported).
- Implement Google TTS provider (streaming output where supported; otherwise chunked).
- Boundary normalization:
  - validate audio format
  - enforce duration/size caps
  - sanitize transcript output

### Phase 3 — Voice Orchestrator Integration
- Add a `VoiceModeOrchestrator` that:
  - accepts `VoiceEnvelope` + audio stream
  - emits transcript events
  - feeds text into the existing RAG graph runner
  - emits assistant text + audio events
- Ensure envelope tracing: `envelope.add_trace("voice_stt")`, `...("rag")`, `...("voice_tts")`

### Phase 4 — Personal Assistant Mode
- Add per-user **assistant profile** (persona + preferences + allowed capabilities).
- Integrate KG facts retrieval from Postgres KG tables (dependency on Postgres KG plan).
- Optional: integrate personal memory (if enabled via config).

### Phase 5 — Testing + Evals
- Unit tests:
  - audio format validation
  - chunking/limits
  - provider boundary normalization (mocked)
- Integration tests (host-level):
  - end-to-end voice → transcript → answer → audio
- Security tests:
  - oversized payload rejection
  - cross-user isolation checks

## Success Criteria

- Voice mode works end-to-end with streaming transcripts and streaming TTS output.
- Personal assistant answers are KG-aware and user-scoped.
- No cross-user data access; resource limits prevent abuse.
- Providers can be swapped via configuration/registry.


