# Voice-AI: LiveKit Telephony & Session Envelope

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: HIGH
> **Scope**: ContextSpatial (new voice subsystem), Router (gRPC bridge), Shield (session auth), Brain (memory flush)
> **Blast Radius**: Low (new adapter — does NOT modify existing Router/Brain/Shield code)
> **Depends on**: `token-enforcement-plan.md`, `router/cli_backends_integration.md`
> **Supersedes**: `spatial/high_google_voice_personal_assistant.md` (old Google STT/TTS approach)

---

## 0. Executive Summary

Add **real-time voice I/O** to ContextUnity using **LiveKit** (the industry standard
WebRTC infrastructure and official OpenAI Realtime API partner). The key insight:

> You do NOT rewrite ContextRouter. You add a **thin LiveKit Agent adapter** that
> sits outside the mesh, catches voice events, and bridges them into your existing
> gRPC infrastructure via ContextUnit.

**Result**: A working voice assistant demo **in one evening**, with full ecosystem
integration (RAG, memory, PII masking, audit trail).

---

## 1. Architecture: Where Voice Lives in the Mesh

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        ContextUnity Service Mesh                         │
│                                                                          │
│   Browser / Phone                                                        │
│        │  WebRTC (audio)                                                 │
│        ▼                                                                 │
│   ┌─────────────────────────────────────────────┐                       │
│   │            LiveKit Cloud                      │  ← Free tier         │
│   │            (WebRTC infrastructure)            │     LiveKit Cloud     │
│   │            - STUN/TURN                        │     No self-hosting   │
│   │            - SFU (audio routing)              │     No NAT fighting   │
│   │            - Room management                  │                       │
│   └──────────────────┬──────────────────────────┘                       │
│                      │ LiveKit Agent SDK                                  │
│                      ▼                                                   │
│   ┌───────────────────────────────────────────────────────────────┐     │
│   │              LiveKit Agent (Python microservice)               │     │
│   │              ~ 200 lines of code                               │     │
│   │                                                                │     │
│   │  1. Joins audio room ──────────────────────────────────┐      │     │
│   │  2. Routes audio ──► OpenAI Realtime API (or Gemini)   │      │     │
│   │  3. Receives LLM voice response ◄─────────────────────│      │     │
│   │  4. On Function Call from LLM:                         │      │     │
│   │     ├─ Forms ContextUnit + ContextToken                │      │     │
│   │     ├─ Calls contextrouter.net via gRPC ───────────────┤      │     │
│   │     ├─ Gets result from Router (RAG/Brain/etc.)        │      │     │
│   │     └─ Feeds result back to LLM voice session          │      │     │
│   │  5. LLM speaks answer via TTS ──► user's speakers      │      │     │
│   │                                                        │      │     │
│   │  On session close:                                     │      │     │
│   │     ├─ Pack transcript into ContextUnit                │      │     │
│   │     ├─ Flush to Brain (memory)                         │      │     │
│   │     └─ Flush to Shield (audit)                         │      │     │
│   └──────────────────┬─────────────────────────────────────┘     │
│                      │ gRPC (ContextUnit)                          │
│          ┌───────────┼────────────┐                                │
│          ▼           ▼            ▼                                │
│    ┌──────────┐ ┌──────────┐ ┌──────────┐                        │
│    │  Router  │ │  Brain   │ │  Shield  │                        │
│    │  (Mind)  │ │ (Memory) │ │ (Auth)   │                        │
│    │  RAG,    │ │ Store    │ │ Token    │                        │
│    │  Tools   │ │ Facts    │ │ Verify   │                        │
│    └──────────┘ └──────────┘ └──────────┘                        │
└─────────────────────────────────────────────────────────────────────────┘
```

**Key architectural decision**: The LiveKit Agent is a **thin adapter**, NOT a new
service in the mesh. It's comparable to the Telegram bot or a webhook handler — it
translates one I/O modality (voice) into ContextUnits that flow through the existing
infrastructure.

---

## 2. Why LiveKit (Not Raw WebRTC / WebSocket)

| Aspect | Raw WebSocket | LiveKit | Google ADK Bidi-streaming |
|--------|--------------|---------|---------------------------|
| **NAT/Firewall** | Must self-host TURN | LiveKit Cloud | Google Cloud |
| **Codecs** | Manual opus/pcm | Auto negotiation | Auto (Gemini Live API) |
| **LLM Integration** | Custom bridge | OpenAI Realtime (native) | **Gemini Live API (native)** |
| **Phone calls** | SIP gateway needed | Built-in SIP trunk | Browser/app only |
| **Latency** | ~200ms | sub-100ms SFU | sub-100ms (Gemini direct) |
| **Multimodal** | Audio only | Audio + video | **Audio + video + image** |
| **Tool calling** | Custom | LLM function tools | **Native ADK tools** |
| **Time to demo** | ~2 weeks | **~1 evening** | **~1 evening** |
| **Vendor lock** | None | LiveKit + OpenAI | Google Gemini |

### 2b. Google ADK Bidi-streaming — альтернативний бекенд

[Google ADK Bidi-streaming](https://google.github.io/adk-docs/streaming/) —
real-time voice/video через **Gemini Live API**. Без посередників — аудіо напряму
в Gemini, нативний tool calling, мультимодальність (audio + video + image).

```
Browser (WebSocket, audio/video)
    │
    ▼
FastAPI server (ADK Runner)
    │  LiveRequestQueue → run_live()
    ▼
Gemini Live API (bidi-stream)
    │  Audio/text response + function calls
    ▼
ADK Agent (tool execution)
    │  gRPC → ContextUnity mesh
    ▼
Router / Brain / Shield
```

| Сценарій | LiveKit | ADK Bidi-streaming |
|----------|---------|-------------------|
| Телефонія (SIP) | ✅ | ❌ |
| OpenAI моделі | ✅ | ❌ |
| Gemini моделі | ⚠️ STT→LLM→TTS | ✅ Native |
| Video input | ⚠️ | ✅ Native |
| Multi-participant | ✅ | ❌ (1:1) |

**Стратегія**: LiveKit — основний (Phases 1-5). ADK — альтернативний бекенд (Phase 6).

### Phase 6: Google ADK Bidi-streaming Backend (2 days)

- [ ] 6.1 `voice/adk_agent.py` — ADK agent з function tools → gRPC mesh
- [ ] 6.2 FastAPI WebSocket endpoint + `LiveRequestQueue`
- [ ] 6.3 `run_live()` інтеграція з Gemini Live API
- [ ] 6.4 Config switch: `VOICE_BACKEND=livekit|adk`
- [ ] 6.5 Тест: browser → WebSocket → Gemini Live → tool call → gRPC
- Docs: https://google.github.io/adk-docs/streaming/
- Demo: https://github.com/google/adk-samples/tree/main/python/agents/bidi-demo

---

## 3. Three-Phase Session Protocol

The voice session follows the same **Session Envelope** pattern as any ContextUnity
interaction — authenticate once, stream freely, audit on close:

```
Phase 1: HANDSHAKE          Phase 2: FAST PATH           Phase 3: FLUSH
(Room join + auth)          (Real-time voice stream)     (Async audit)

User opens browser           User speaks                  User hangs up
     │                           │                            │
     ├─ Connect to LiveKit       ├─ Audio → LiveKit SFU       ├─ Agent collects:
     │  room via WebRTC          │  → Agent → OpenAI          │  - Duration
     │                           │  Realtime API              │  - Token count
     ├─ Agent verifies           │                            │  - Full transcript
     │  ContextToken             ├─ LLM speaks back           │  - Function calls
     │  (one-time check          │  → Agent → LiveKit         │
     │   via Shield gRPC)        │  → Browser speakers        │  Pack into ONE
     │                           │                            │  ContextUnit
     ├─ Generate trace_id        ├─ LLM calls function:       │
     │  + session_id             │  "search_brain" →           │  Send to Brain
     │                           │  Agent → gRPC Router        │  Send to Audit
     │  ✅ Session live           │  → result back to LLM      │
     │                           │  → LLM speaks result        │
     │                           │                            │
     Result: room_id             Result: ~0ms platform       Result: full trace
                                 overhead                    in Brain
```

---

## 4. LiveKit Agent Implementation

### 4.1 The Agent (~200 LOC)

```python
# services/contextspatial/src/contextspatial/voice/agent.py
"""LiveKit Voice Agent — thin adapter bridging voice to ContextUnity.

This is NOT a ContextUnity service. It's an adapter that translates
voice I/O into ContextUnit flow through the existing gRPC mesh.

Dependencies:
    pip install livekit-agents livekit-plugins-openai
"""

import logging
from datetime import datetime

from livekit import agents, rtc
from livekit.agents import AgentSession, Agent, RoomInputOptions
from livekit.agents.llm import function_tool
from livekit.plugins import openai

from contextcore import ContextUnit, ContextToken
from contextcore.sdk import BrainClient, RouterClient, ShieldClient

logger = logging.getLogger(__name__)


class ContextUnityVoiceAgent(Agent):
    """Voice agent that bridges LiveKit audio to ContextUnity services.

    On voice input:
    1. Audio streams directly to OpenAI Realtime API (via LiveKit plugin)
    2. LLM generates voice responses (TTS built-in)
    3. When LLM needs data → function calls → gRPC to Router/Brain

    On session end:
    - Full transcript + metadata → ContextUnit → Brain
    """

    def __init__(self) -> None:
        super().__init__(
            instructions="""
            Ви — голосовий асистент ContextUnity. Відповідайте українською.
            Якщо потрібно знайти інформацію — використовуйте search_knowledge.
            Якщо потрібно запам'ятати факт — використовуйте remember_fact.
            Будьте лаконічними — це голосовий режим, не есе.
            """,
        )
        self._router = RouterClient()
        self._brain = BrainClient()
        self._shield = ShieldClient()
        self._session_start = datetime.utcnow()
        self._transcript: list[dict] = []

    @function_tool()
    async def search_knowledge(self, query: str) -> str:
        """Search the knowledge base via ContextBrain RAG.

        Use this when the user asks a question that requires looking up
        information from the knowledge base, documents, or previous conversations.
        """
        unit = ContextUnit(
            source="voice_agent",
            data_type="rag_query",
            payload={"query": query},
        )
        result = await self._brain.search(unit)
        return result.payload.get("answer", "Не знайдено відповідної інформації.")

    @function_tool()
    async def remember_fact(self, fact: str, category: str = "general") -> str:
        """Remember a fact for the user.

        Use this when the user explicitly asks to remember something,
        or when important information is shared during the conversation.
        """
        unit = ContextUnit(
            source="voice_agent",
            data_type="memory_fact",
            payload={"fact": fact, "category": category},
        )
        await self._brain.remember(unit)
        return f"Запам'ятовано: {fact}"

    @function_tool()
    async def dispatch_task(self, task_description: str) -> str:
        """Dispatch a complex task to ContextRouter for multi-step execution.

        Use this for tasks that require multiple tools, web search,
        or interaction with external systems.
        """
        unit = ContextUnit(
            source="voice_agent",
            data_type="dispatch_request",
            payload={"prompt": task_description},
        )
        result = await self._router.dispatch(unit)
        return result.payload.get("response", "Задача виконана.")


async def entrypoint(ctx: agents.JobContext):
    """LiveKit agent entrypoint — called when a user joins a room."""

    # Authenticate via ContextToken (passed as room metadata)
    token_str = ctx.room.metadata  # Token injected when creating room
    if token_str:
        shield = ShieldClient()
        is_valid = await shield.verify_token(token_str)
        if not is_valid:
            logger.error("Invalid ContextToken, refusing session")
            return

    # Connect to the room
    await ctx.connect()

    # Create agent session with OpenAI Realtime model
    session = AgentSession(
        llm=openai.realtime.RealtimeModel(
            voice="alloy",
            temperature=0.7,
            modalities=["audio", "text"],
        ),
    )

    # Start the agent
    await session.start(
        room=ctx.room,
        agent=ContextUnityVoiceAgent(),
        room_input_options=RoomInputOptions(),
    )

    # Greet the user
    await session.say("Привіт! Чим можу допомогти?")


# LiveKit agent worker
if __name__ == "__main__":
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
        ),
    )
```

### 4.2 Session Flush (On Disconnect)

```python
# services/contextspatial/src/contextspatial/voice/flush.py
"""Session flush — pack transcript into ContextUnit on session end."""

from contextcore import ContextUnit
from datetime import datetime

async def flush_voice_session(
    session_id: str,
    transcript: list[dict],
    started_at: datetime,
    tenant_id: str,
    tokens_used: int,
    brain_client,
    audit_client,
) -> dict:
    """Flush voice session to Brain (memory) and Shield (audit).

    Called automatically when the user disconnects from the LiveKit room.
    """
    duration = (datetime.utcnow() - started_at).total_seconds()

    # Pack everything into one ContextUnit
    unit = ContextUnit(
        source="voice_session",
        data_type="voice_session_summary",
        tenant_id=tenant_id,
        payload={
            "session_id": session_id,
            "duration_seconds": duration,
            "tokens_used": tokens_used,
            "transcript": transcript,
            "turn_count": len([t for t in transcript if t["role"] == "user"]),
        },
    )

    # Async writes — don't block disconnect
    import asyncio
    await asyncio.gather(
        brain_client.upsert(unit),   # Store in long-term memory
        audit_client.log(unit),       # Audit trail
    )

    return {
        "session_id": session_id,
        "duration_seconds": duration,
        "tokens_used": tokens_used,
    }
```

---

## 5. Infrastructure Setup

### 5.1 LiveKit Cloud (Free Tier)

```bash
# 1. Create project at https://cloud.livekit.io
#    Get: LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET

# 2. Install LiveKit agents SDK
pip install \
    livekit-agents \
    livekit-plugins-openai

# 3. Set environment variables
export LIVEKIT_URL=wss://your-project.livekit.cloud
export LIVEKIT_API_KEY=APIsomething
export LIVEKIT_API_SECRET=your-secret
export OPENAI_API_KEY=sk-...

# 4. Run the agent (connects to LiveKit Cloud, waits for room joins)
python -m contextspatial.voice.agent start
```

### 5.2 Browser Client (Minimal)

```html
<!-- Minimal voice client — can be served from ContextView or standalone -->
<script src="https://cdn.jsdelivr.net/npm/livekit-client/dist/livekit-client.umd.js"></script>
<script>
async function startVoiceSession() {
    // Get token from your backend (which calls LiveKit API)
    const resp = await fetch('/api/v1/voice/token', {
        headers: { 'X-API-Key': apiKey }
    });
    const { token, url } = await resp.json();

    // Connect to LiveKit room
    const room = new LivekitClient.Room();
    await room.connect(url, token);

    // Enable microphone — that's it!
    await room.localParticipant.setMicrophoneEnabled(true);

    console.log('Voice session active — speak!');
}
</script>
```

### 5.3 Token Endpoint (Router REST API)

```python
# contextrouter/api/v1/voice.py
"""Voice session token endpoint."""

from livekit.api import LiveKitAPI, AccessToken, VideoGrants

@router.post("/api/v1/voice/token")
async def create_voice_token(
    api_key: str = Header(alias="X-API-Key"),
) -> dict:
    """Create a LiveKit room token for a voice session.

    1. Verify API key via Shield
    2. Create LiveKit room
    3. Generate participant token
    4. Inject ContextToken as room metadata
    """
    # Verify caller
    ctx_token = await shield.verify_api_key(api_key)

    # Create LiveKit room with ContextToken as metadata
    room_name = f"voice-{uuid.uuid4().hex[:8]}"

    token = (
        AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
        .with_identity(ctx_token.agent_id)
        .with_grants(VideoGrants(room_join=True, room=room_name))
        .with_metadata(ctx_token.to_string())  # ContextToken for agent auth
        .to_jwt()
    )

    return {
        "token": token,
        "url": LIVEKIT_URL,
        "room": room_name,
    }
```

---

## 6. Phone Support (SIP Trunk)

LiveKit has built-in SIP trunk support, enabling phone calls without any code changes:

```
Phone Call (PSTN)
     │
     ▼
Twilio / Telnyx SIP Trunk
     │
     ▼
LiveKit SIP Bridge (built-in)
     │
     ▼
LiveKit Room (same as browser)
     │
     ▼
Your LiveKit Agent (unchanged!)
     │
     ▼
ContextUnity mesh (unchanged!)
```

Configuration only — no code changes:
```yaml
# livekit-sip.yaml
sip:
  trunk:
    provider: twilio
    phone_number: "+380XXXXXXXXX"
    inbound_rules:
      - match: "*"
        room_prefix: "phone-"
        agent: true  # auto-dispatch agent to room
```

---

## 7. Directory Structure

```
services/contextspatial/
├── src/contextspatial/
│   ├── __init__.py
│   ├── voice/                    # ← NEW: Voice adapter
│   │   ├── __init__.py
│   │   ├── agent.py             # LiveKit agent (main entry point)
│   │   ├── flush.py             # Session flush to Brain/Audit
│   │   ├── tools.py             # Function tools bridging to gRPC
│   │   └── config.py            # LiveKit/voice configuration
│   │
│   ├── geo/                      # (from concept_geospatial_intelligence.md)
│   │   └── ...
│   │
│   └── spatial/                  # (from mid_spatial_indexing.md)
│       └── ...
│
├── tests/
│   ├── test_voice_agent.py
│   └── test_session_flush.py
│
└── pyproject.toml
```

---

## 8. Bimodal Service Strategy

Voice demonstrates the **three-tier commercial model** perfectly:

| Tier | Voice Implementation | Price |
|------|---------------------|-------|
| **Лопата** | Simple Twilio → GPT script, no ContextUnity | $500-2K fixed |
| **Оренда** | Client gets API key → creates LiveKit rooms on YOUR cluster | $X/min of voice |
| **Завод** | Client deploys own LiveKit Agent + ContextUnity cluster (licensed) | $10K-100K/year |

---

## 9. Implementation Roadmap

### Phase 1: LiveKit Agent MVP (1 evening 🚀)

- [ ] 1.1 Create LiveKit Cloud project (free tier)
- [ ] 1.2 `pip install livekit-agents livekit-plugins-openai`
- [ ] 1.3 Write `agent.py` (~200 LOC) with OpenAI Realtime
- [ ] 1.4 Add `search_knowledge` function tool → gRPC to Brain
- [ ] 1.5 Test: speak → get voice answer with RAG
- Files: `voice/agent.py`
- Risk: **Low** — LiveKit SDK handles all complexity

### Phase 2: ContextUnity Integration (1 day)

- [ ] 2.1 Add ContextToken verification on room join
- [ ] 2.2 Add session flush to Brain on disconnect
- [ ] 2.3 Add audit trail logging via Shield
- [ ] 2.4 Add `dispatch_task` tool → gRPC to Router
- [ ] 2.5 Add `remember_fact` tool → gRPC to Brain
- Files: `voice/flush.py`, `voice/tools.py`
- Depends on: Phase 1

### Phase 3: Token Endpoint + Browser Client (1 day)

- [ ] 3.1 Add `POST /api/v1/voice/token` to Router REST API
- [ ] 3.2 Create minimal browser client (HTML + LiveKit JS SDK)
- [ ] 3.3 Add voice session link to ContextView dashboard
- [ ] 3.4 Test: browser → LiveKit → voice agent → RAG → voice response
- Files: `contextrouter/api/v1/voice.py`, `static/voice.html`
- Depends on: Phase 2

### Phase 4: Phone Support (1 day)

- [ ] 4.1 Register Twilio/Telnyx SIP trunk
- [ ] 4.2 Configure LiveKit SIP bridge
- [ ] 4.3 Test: phone call → voice agent → ContextUnity
- [ ] 4.4 Add call metadata to session flush (caller ID, duration)
- Config only: `livekit-sip.yaml`
- Depends on: Phase 3

### Phase 5: Production Hardening (2 days)

- [ ] 5.1 ContextZero PII masking for voice transcripts before Brain storage
- [ ] 5.2 Rate limiting per tenant (voice minutes)
- [ ] 5.3 Concurrent session limits
- [ ] 5.4 Graceful degradation (LiveKit down → text-only fallback)
- [ ] 5.5 Voice session analytics in ContextView
- Depends on: Phase 4

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| OpenAI Realtime API latency spikes | Medium | High | Fallback to STT → LLM → TTS pipeline |
| LiveKit Cloud free tier limits | Low | Low | Upgrade to paid ($50/mo) when needed |
| Audio quality issues (codecs/NAT) | Low | Medium | LiveKit handles all codec + NAT |
| gRPC bridge adds latency to function calls | Medium | Medium | Keep gRPC calls async, LLM continues talking |
| Transcript PII leaks to Brain | Medium | High | Route through Zero before Brain flush |

## Success Criteria

- [ ] Voice session from browser → RAG answer → voice response in < 3 seconds
- [ ] Function call (search_knowledge) returns results while LLM still speaking
- [ ] Session flush creates valid ContextUnit in Brain with full transcript
- [ ] ContextToken verification blocks unauthorized room joins
- [ ] Phone call works end-to-end via SIP trunk (no code changes)
- [ ] Voice sessions visible in ContextView agent traces
