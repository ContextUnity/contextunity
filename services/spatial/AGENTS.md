# ContextSpatial — Agent Instructions

Outer-world interaction layer: voice/telephony, geospatial intelligence, vision recognition, and AR/VR capabilities. All features are **planned**.

**Status**: Scaffold — package structure created, implementation planned.

## Entry & Execution
- **Workspace**: `services/spatial/`
- **Tests**: `uv run --package contextunity-spatial pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/spatial/
└── __init__.py              # Package scaffold only
```

## Planned Features
- **Voice & Telephony** — LiveKit SFU, native voice LLMs (OpenAI Realtime, Gemini Live), semantic interrupts
- **Geospatial** — PostGIS queries, proximity search, geocoding, GeoJSON ContextUnit extension
- **Vision & Recognition** — Image-based search, OCR, document understanding
- **AR/VR** — Spatial computing with ContextBrain knowledge overlays

## Strict Boundaries
- **ContextUnit Protocol**: All gRPC communication uses `ContextUnit` envelope.
- **Config-First**: Use `SpatialConfig`. No direct `os.environ`.
- **Infrastructure ONLY**: No business logic in this service.

## Further Reading
- [Astro Docs: Spatial Roadmap](../../docs/website/src/content/docs/roadmap/spatial.md)
- [Spatial Operations Skill](../../.agents/skills/contextunity-spatial-internals/SKILL.md)
