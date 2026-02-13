# ContextZero

**Privacy proxy and persona engine** for anonymizing user requests and providing synthetic identity layers in the ContextUnity ecosystem.

## Overview

ContextZero is a high-performance privacy proxy that ensures absolute anonymity by:
- **Anonymizing requests** before they reach external LLM providers
- **Restoring PII** in responses using ephemeral encryption keys
- **Injecting personas** to provide synthetic identity layers
- **Morphing voice** in real-time for audio interactions

## Key Features

### 🔒 Privacy & Anonymization

**PII Redaction & Hashing**
- Automatic detection and redaction of personally identifiable information
- Uses regex and WASM-based Presidio (or similar) for PII identification
- Secure hashing of sensitive data with ephemeral keys
- Zero persistence of sensitive raw data

**Anonymization Proxy**
- High-performance reverse proxy for anonymizing requests
- Strips PII and metadata from user inputs
- Restores original data in responses using encrypted mappings
- Works seamlessly with ContextRouter for external LLM calls

**Ephemeral Encryption**
- AES-256 encryption keys stored **only in RAM**
- Keys never persisted to disk or logs
- Automatic key rotation and expiration
- Integration with Google/AWS KMS for enterprise deployments

### 🎭 Persona Engine

**Persona Definition & Injection**
- Define synthetic identities with custom attributes
- Inject personas into user interactions
- Support for multiple persona templates
- Dynamic persona switching during conversations

**Persona Templates**
- Pre-built persona templates for common use cases
- Customizable persona attributes and behaviors
- Context-aware persona selection
- Integration with ContextRouter for persona orchestration

**System Prompt Injection**
- Secure injection of system prompts via personas
- Protection against prompt injection attacks
- Context-aware persona selection based on user intent

### 🎤 Voice Morphing

**Real-time DSP Processing**
- Digital Signal Processing (DSP) filters for voice transformation
- Real-time voice morphing with low latency (<50ms overhead)
- Support for multiple voice profiles
- Integration with STT/TTS pipelines

**Audio Pipeline Integration**
- ffmpeg/sox integration for audio processing
- WebSocket support for streaming voice data
- Real-time audio transformation pipelines
- Low-latency voice processing optimization

## Architecture

```
User Request → ContextZero (Go Proxy) → Anonymization → Persona Injection
                    ↓
            [PII Detection & Redaction]
            [Ephemeral Key Generation]
            [Persona Template Selection]
                    ↓
            [Anonymized Request]
                    ↓
        ContextRouter → External LLM
                    ↓
        [Response with Encrypted PII]
                    ↓
        ContextZero → Decryption → Restored Response
```

## Technical Details

### Stack
- **Core**: Go for high-performance concurrency and proxy logic
- **Alternative**: Python middleware for integration flexibility
- **Infrastructure**: Cloudflare Workers (Global Edge) for SaaS deployment
- **Crypto**: AES-256 with ephemeral key management
- **Audio**: ffmpeg/sox for voice processing

### Performance Targets
- **Proxy Latency**: <50ms overhead per request
- **Throughput**: High-performance concurrent request handling
- **Memory**: Ephemeral keys in RAM only, zero disk persistence
- **Voice Processing**: Real-time transformation with minimal latency

### Security Model
- **Zero Persistence**: Never save keys or PII to disk
- **Ephemeral Keys**: Keys exist only in RAM during request processing
- **Encryption**: AES-256 for all sensitive data
- **KMS Integration**: Google/AWS KMS for enterprise key management

## Integration with ContextUnity

### ContextRouter
- **Mandatory Privacy Layer**: All external LLM calls go through ContextZero
- **Persona Orchestration**: ContextRouter coordinates persona selection
- **Request Filtering**: Automatic anonymization of all outbound requests
- **Response Restoration**: Secure restoration of PII in responses

### ContextShield
- **PII Redaction**: Works together with ContextShield for comprehensive PII protection
- **Persona Protection**: Protects persona/system prompts from injection attacks
- **Security Events**: Shares security event data for audit trails

### ContextCommerce
- **E-commerce Personas**: Specialized personas for e-commerce scenarios
- **Customer Privacy**: Enhanced privacy for customer interactions
- **Payment Data Protection**: Additional protection for payment information

### ContextSpatial
- **Voice Integration**: Real-time voice morphing for audio interactions
- **STT/TTS Pipelines**: Integration with speech-to-text and text-to-speech
- **WebSocket Streaming**: Support for real-time voice streaming

## Development Plans

### Privacy & Anonymization
- ✅ **high-anonymization-proxy.md** - Core proxy architecture
- ✅ **mid-ephemeral-keys.md** - RAM-based encryption key management
- ✅ **high-pii-redaction.md** - Automatic PII detection and redaction

### Persona Injection
- ✅ **high-persona-engine.md** - Persona definition and injection system
- ✅ **mid-persona-templates.md** - Pre-built persona templates
- ✅ **high-persona-switching.md** - Dynamic persona changes

### Voice Morphing
- ✅ **high-dsp-filters.md** - Real-time DSP implementation
- ✅ **mid-ffmpeg-pipelines.md** - ffmpeg/sox integration
- ✅ **high-voice-latency-optimization.md** - Low-latency voice processing

### Integration Points
- ✅ **high-contextrouter-persona.md** - Integration with ContextRouter
- ✅ **mid-contextcommerce-personas.md** - E-commerce persona use cases
- ✅ **high-websocket-voice.md** - WebSocket voice streaming

## Usage

### Basic Proxy Usage

```go
package main

import (
    "contextzero/proxy"
    "contextzero/anonymization"
)

// Create proxy instance
proxy := proxy.NewProxy(
    anonymization.NewPresidioDetector(),
    anonymization.NewEphemeralKeyManager(),
)

// Handle request
anonymized, err := proxy.AnonymizeRequest(userRequest)
if err != nil {
    // Handle error
}

// Forward to ContextRouter
response := router.Process(anonymized)

// Restore PII in response
restored := proxy.RestoreResponse(response)
```

### Persona Injection

```go
import "contextzero/persona"

// Load persona template
persona := persona.LoadTemplate("professional_assistant")

// Inject persona into request
requestWithPersona := persona.Inject(userRequest, persona)

// Process with persona context
response := processWithPersona(requestWithPersona)
```

### Voice Morphing

```go
import "contextzero/voice"

// Create voice morphing pipeline
morpher := voice.NewMorpher("voice_profile_1")

// Transform audio stream
transformedAudio := morpher.Morph(audioStream)

// Stream to TTS service
ttsService.Speak(transformedAudio)
```

## Security-by-Design

### Invariants
- **Zero Persistence**: Keys and PII never saved to disk
- **Ephemeral Keys**: Keys exist only in RAM during processing
- **Fail Secure**: System fails closed on errors
- **Audit Everything**: All anonymization events logged (without PII)

### Best Practices
- Never log raw PII or encryption keys
- Use secure key derivation for each request
- Implement automatic key rotation and expiration
- Validate all persona templates before injection
- Monitor for anomalous anonymization patterns

## Compliance

ContextZero provides support for:
- **GDPR**: PII redaction and data minimization
- **HIPAA**: Healthcare data protection and anonymization
- **PCI DSS**: Payment data protection via encryption
- **SOC 2**: Audit trails for anonymization operations

## MCP Servers

ContextZero provides MCP (Model Context Protocol) servers for integration:
- **privacy-mcp**: Anonymization logic and PII detection
- **persona-mcp**: Identity management and persona templates
- **voice-mcp**: Audio transformations and voice morphing
- **crypto-mcp**: KMS integration and key management

## Documentation

Detailed development plans are located in `/plans/zero/`:
- [README.md](../../plans/zero/README.md) - Plans overview
- Development plans for each feature area

## Dependencies

- **ContextRouter**: For persona orchestration and request routing
- **Go**: For high-performance proxy implementation
- **ffmpeg/sox**: For voice processing and audio transformations
- **Presidio/WASM**: For PII detection
- **Google/AWS KMS**: For enterprise key management (optional)

## Constraints

- **Zero Persistence**: Never save keys or PII to disk (RAM only)
- **Latency**: <50ms proxy overhead per request
- **Compliance**: GDPR and HIPAA strictly followed
- **Memory**: Ephemeral keys must be cleared after request processing

---

*ContextZero provides enterprise-grade privacy and persona management for the ContextUnity ecosystem with zero persistence of sensitive data.*
