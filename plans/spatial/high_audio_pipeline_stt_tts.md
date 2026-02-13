# Plan: Audio Engine Pipeline

## Overview
High-fidelity voice interface for agents.

## Stack
- **VAD**: Silero VAD (ONNX).
- **STT**: Whisper (Large-v3 via API or local v-lite).
- **TTS**: Google / ElevenLabs / Local Piper.

## Flow
1. User Audio Stream -> WebSocket.
2. VAD Detection -> Chunking.
3. Transcription (STT) -> Text.
4. Router Processing -> Response.
5. Synthesis (TTS) -> User.
