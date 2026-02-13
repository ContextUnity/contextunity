# WebSocket Architecture

## Overview
Unified, extensible bidirectional communication architecture connecting frontend, API transport layer, and ContextRouter brain via WebSocket. Enables real-time agent interactions, background processing, and dynamic widget generation.

## Core Components

### A. WebSocket Connection Manager
**Location**: `apps/api/src/core/websocket_manager.py`

**Purpose**: Core WebSocket infrastructure for managing bidirectional connections between frontend and API layer. Handles connection lifecycle, session tracking, and message routing.

**Security Features**:
- Connection limits (per user, per session)
- Origin validation
- Heartbeat monitoring
- Connection timeouts
- Automatic cleanup

**Implementation Status**: ❌ Not implemented
**Priority**: High (foundation for real-time features)

### B. EventBus Orchestration Layer  
**Location**: `apps/api/src/core/event_bus.py`

**Purpose**: Event routing and orchestration system for handling agent events between WebSocket connections and ContextRouter. Provides plugin-agnostic event processing and error handling.

**Key Features**:
- Event type registry
- Handler registration system
- Error propagation to frontend
- Event sequencing guarantees
- Circuit breaker pattern

**Implementation Status**: ❌ Not implemented  
**Priority**: High (core communication layer)

### C. Background Jobs & Cron System
**Location**: `apps/api/src/services/cron_scheduler.py`

**Purpose**: Scheduled job execution system for running agents and tasks in the background. Enables cron-like functionality for periodic tasks, scheduled workflows, and automated processes.

**Features**:
- Cron expression scheduling
- Job persistence in database
- User-specific job isolation
- Execution monitoring and logging
- Job cancellation and modification

**Implementation Status**: ❌ Not implemented
**Priority**: Medium (nice-to-have for automation)

## Security Concerns Addressed

### Connection Management Issues
- **Connection lifecycle**: Proper timeout, cleanup, and monitoring
- **Resource limits**: Per-user and per-session connection limits
- **Origin validation**: CORS-like protection for WebSocket connections
- **Heartbeat mechanism**: Detect and handle broken connections

### EventBus Security
- **Error handling**: Prevent error leakage, structured error responses
- **Rate limiting**: Prevent event spam and DoS attacks
- **Input validation**: Validate all event payloads
- **Audit logging**: Track all events and handlers

### Authentication & Authorization
- **User context**: Pass authenticated user context through events
- **Session binding**: Tie WebSocket connections to authenticated sessions
- **Permission checks**: Validate user permissions for event types
- **Token management**: Handle Biscuit token lifecycle

### Security-by-Design Invariants (MANDATORY)
- **No code execution from server**: the frontend must never execute arbitrary JS “widget code” delivered over the socket. Use **declarative UI events** + allowlisted component schemas only.
- **Schema-validated messages**: every inbound/outbound message must validate against a versioned schema (reject unknown fields).
- **Origin + CSRF for WS**: require an explicit origin allowlist **and** a CSRF-style token for establishing the WS session (do not rely on cookies alone).
- **Backpressure + quotas**: enforce per-connection and per-user rate limits, message size limits, and queue depth limits.
- **No sensitive error leakage**: errors sent to clients are sanitized; trace IDs are used for correlation.
- **Idempotency & replay protection**: message IDs + dedupe window to avoid duplicates on reconnect.

## Architecture Flow

```
Frontend (WebSocket) ↔ API (WebSocket Manager + EventBus) ↔ ContextRouter (Graph + Agents + Tools)
                              ↓
                    Background Jobs (Cron Scheduler)
                              ↓
                    Extensible Libraries (Events, Plugins)
```

## Implementation Phases

### Phase 1: Core Infrastructure (Week 1-2)
- [ ] WebSocket server setup with basic connection handling
- [ ] EventBus foundation with handler registration
- [ ] Basic security measures (limits, timeouts)
- [ ] Frontend WebSocket client integration

### Phase 2: Advanced Features (Week 3-4)  
- [ ] Cron scheduler with database persistence
- [ ] Event sequencing and ordering guarantees
- [ ] Circuit breaker and retry logic
- [ ] Comprehensive error handling

### Phase 3: Production Readiness (Week 5-6)
- [ ] Load testing and performance optimization
- [ ] Monitoring and alerting setup
- [ ] Documentation and testing
- [ ] Security audit and hardening

## Dependencies

### Required Before Implementation
- ✅ HTTP authentication system (cookies/JWT)
- ✅ Database layer (Postgres migration)
- ✅ ContextRouter integration points
- ❌ Real-time features requirement (do we need this?)

### Optional Enhancements
- Plugin system integration (for dynamic event handlers)
- Advanced monitoring (metrics, tracing)
- Horizontal scaling support
- Mobile app support

## Risk Assessment

### Technical Risks
- **Complexity**: WebSocket state management is complex
- **Scalability**: Connection handling at scale
- **Browser compatibility**: WebSocket support varies
- **Network issues**: Handling unreliable connections

### Business Risks  
- **Over-engineering**: May be unnecessary for current use case
- **Maintenance burden**: Additional infrastructure to maintain
- **Testing complexity**: Harder to test real-time features

## Success Criteria

- [ ] Reliable WebSocket connections with proper error handling
- [ ] Event-based architecture for extensibility
- [ ] Background job scheduling when needed
- [ ] Security measures prevent abuse
- [ ] Performance handles expected load
- [ ] Clean integration with existing codebase

## Decision Point

**Should we implement WebSocket architecture?**

Given the current stateless HTTP + SSE architecture works well, WebSocket adds significant complexity. Consider implementing only if:

1. **Real-time collaboration** features are planned
2. **Complex background workflows** are needed  
3. **Mobile app** requires persistent connections
4. **Performance requirements** demand it

**Recommendation**: Defer until specific real-time features are confirmed. Focus on solidifying HTTP/SSE foundation first.
