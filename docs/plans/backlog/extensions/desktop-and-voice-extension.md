---
id: BKL-EXT-003
title: "Desktop & Voice Extension (Wayland Shell, Tray Agents, Voice/LiveKit Telephony)"
doc_type: backlog
status: planned
services:
  - router
  - cli
  - core
kind: idea
priority: low
problem: "Desktop shell/Wayland integration, tray agents, voice dialog, and LiveKit telephony are valuable end-user surfaces but must stay decoupled from core platform release gates."
trigger: "Post-1.0 when building desktop or voice-first consumer interfaces on top of AG-UI (P-204) and ChannelTransport (R-202)."
depends_on:
  - P-204
  - R-202
---

# Desktop & Voice Extension (Wayland Shell, Tray Agents, Voice/LiveKit Telephony)

## Idea Summary

Product extension covering Wayland/desktop shell integration, tray agents, voice input/dialog, and LiveKit telephony built as consumers of core CLI, AG-UI/A2UI (`P-204`), `ChannelTransport` (`R-202`), and PassByRef media refs (companion to `Ghost` adaptive interface).
