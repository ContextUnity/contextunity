---
name: contextunity-spatial-internals
description: "[ROADMAP] Architectural rules and constraints for ContextSpatial (Audio, VR, AR, and Vision Recognition engines). Not yet implemented."
---

# ContextSpatial Rules

## Role
ContextSpatial is the engine for immersive and natural interfaces, including Audio, VR, AR, and Vision Recognition.

## Core Responsibilities
1. **Audio Engine**: High-fidelity Speech-to-Text (STT) and Text-to-Speech (TTS).
2. **Spatial Anchors**: Handling 3D environment mapping and spatial coordinates (x, y, z).
3. **Vision Recognition**: Object recognition and environmental awareness for mixed reality.
4. **Immersion API**: Rendering 3D assets and spatialized audio (360 sound).

## Technical Standards
- **Low Latency**: Audio processing pipeline must remain under 500ms for natural conversation.
- **Modality-First**: All spatial/audio data must be wrapped in `ContextUnit` with the appropriate `modality` (`audio` or `spatial`).
- **Standardization**: Use **Silero VAD** for voice detection and **TresJS/Three.js** compatible data structures for spatial mapping.

## Integration Path
- **ContextRouter**: Receives audio streams and routes them to STT, then sends text to LLMs.
- **ContextBrain**: Provides spatial coordinates (Force-Directed Graph) for knowledge visualization.
- **ContextView**: Consumes spatial updates via WebSockets for AG-UI rendering.

## Constraints
- **Privacy**: No persistent storage of raw audio/video streams unless explicitly requested. Ephemeral processing only.
- **Performance**: High CPU/GPU intensive tasks (like Recognition) should be delegated to specialized workers if possible.
