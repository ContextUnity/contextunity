# ContextView Plans

This directory contains plans for ContextView component - Frontend Interface SDK.

## ContextView Overview

**URL:** contextview.dev
**Role:** Фронтенд-конструктор

**Technical Details:**
- Stack: Nuxt 3 (Vue.js), Pinia (State), TailwindCSS
- Spatial: TresJS (Three.js для Vue) для 3D-сцен у браузері/WebXR
- Audio: VAD (Voice Activity Detection) onnxruntime-web (Silero VAD)
- Protocols: AG-UI (WebSocket events for graph updates)

## Plans to Create

### Core Navigation
- **high-spatial-visualization.md** - 3D graph visualization with TresJS
- **mid-vad-integration.md** - Voice Activity Detection for voice input
- **high-voice-recording.md** - Audio recording pipeline

### UI Components
- **high-component-library.md** - Reusable UI components
- **mid-theming-system.md** - TailwindCSS theming architecture
- **high-responsive-design.md** - Mobile-first responsive layout

### Real-time Features
- **high-websocket-ag-ui.md** - AG-UI event streaming
- **mid-realtime-updates.md** - Live graph updates
- **high-latency-optimization.md** - Real-time performance tuning

### Integration Points
- **high-contextrouter-communication.md** - ContextRouter integration
- **mid-contextstudio-editor.md** - Visual editor integration
- **high-contextcommerce-ui.md** - E-commerce specific UI components

## Status

Currently requires detailed planning after ContextRouter SSE/WebSocket architecture is defined.

## Dependencies

- Nuxt 3 + Pinia for frontend framework
- TresJS for 3D rendering
- Silero VAD for voice detection
- ContextRouter AG-UI protocol