# ContextShield

**AI Firewall and traffic analyzer** for protecting the ContextUnity ecosystem from prompt injection, PII leakage, and other security threats.

## Overview

ContextShield is a high-performance firewall for AI systems that provides:
- **Fast filtering** (<1ms latency) thanks to Rust implementation via PyO3
- **Multi-layered protection** against prompt injection, jailbreak attacks, and PII leakage
- **Long-term audit trail** with storage in ClickHouse and S3/R2
- **Telemetry integration** via OpenTelemetry for full observability

## Key Features

### 🛡️ Multi-Layered Protection

**Prompt Injection Defense (ML-based)**
- ML models for detecting prompt injection attacks
- Deterministic checks for fast blocking of known patterns
- Optional LLM-as-judge for complex cases

**PII Detection (Microsoft Presidio)**
- Automatic detection of personally identifiable information
- Support for various PII types (email, phone, credit cards, etc.)
- Integration with ContextZero for anonymization

**Jailbreak Prevention (Heuristic)**
- Heuristic algorithms for detecting security bypass attempts
- Detection of patterns like "ignore previous instructions"
- Blocking attempts to obtain system prompts or secrets

### ⚡ High Performance

- **Stack**: Rust (via PyO3) for maximum speed
- **Latency**: <1ms for request filtering
- **Throughput**: Support for high load thanks to Rust implementation

### 📊 Audit Trail & Observability

**Long-term Storage**
- **ClickHouse**: Analytical queries and aggregations
- **S3/R2**: Archival for compliance and long-term storage

**OpenTelemetry Integration**
- Export traces via OTEL protocol
- Integration with existing observability infrastructure
- Structured security events for monitoring

### 🔒 Enterprise Security Controls

**KMS/HSM-backed Signing**
- Support for KMS/HSM for token signing without storing keys in runtime
- Key rotation via `kid` (key id) mechanism
- Break-glass procedures for emergency situations

**Secret Management**
- Integration with Secret Manager for production secrets
- Audit of secret access
- Least-privilege access

**Network Perimeters**
- Support for VPC Service Controls and other network perimeters
- Egress traffic control
- Reduced blast radius in case of compromise

## Architecture

```
User Request → ContextShield (Rust/PyO3) → Validators → Decision
                    ↓
            [Prompt Injection ML]
            [PII Detection (Presidio)]
            [Jailbreak Heuristics]
                    ↓
            [Allow/Block/De-escalate]
                    ↓
        [Audit Trail: ClickHouse + S3]
        [Telemetry: OpenTelemetry]
```

## Integration with ContextUnity

### ContextRouter
- **Orchestration**: Integration with ContextRouter flows for automatic protection
- **Request Filtering**: Middleware for filtering requests to agents
- **Context Isolation**: Ensuring context isolation in RAG systems

### ContextZero
- **PII Redaction**: Working together with ContextZero for data anonymization
- **Persona Protection**: Protecting persona/system prompts from injection

### ContextCommerce
- **E-commerce Security**: Specialized security rules for e-commerce scenarios
- **Payment Data Protection**: Additional protection for payment data

## Development Plans

### Security Validation
- ✅ **high-prompt-injection-defense.md** - ML-based prompt injection detection
- ✅ **mid-pii-detection-presidio.md** - Microsoft Presidio integration
- ✅ **high-jailbreak-prevention.md** - Heuristic jailbreak detection

### Performance
- ✅ **high-rust-python-interop.md** - PyO3 integration patterns
- ✅ **high-performance-regex.md** - Regex engine optimization
- ✅ **mid-memory-safety.md** - Rust integration best practices

### Telemetry & Observability
- ✅ **high-opentelemetry-integration.md** - OTEL trace export
- ✅ **mid-security-event-logging.md** - Structured security event logging
- ✅ **high-alerting-system.md** - Real-time alerting for threats

### Enterprise Features
- ✅ **high-enterprise-security-controls.md** - KMS/Secret Manager/Perimeter controls
- ✅ **high-kms-hsm-signing-rotation.md** - Advanced key management
- ✅ **high-secrets-encryption-posture.md** - Secrets & encryption posture
- ✅ **high-enterprise-compliance-suite.md** - SOC 2, GDPR, HIPAA compliance

### Integration Points
- ✅ **high-contextrouter-orchestration.md** - Integration with ContextRouter flows
- ✅ **mid-request-filtering.md** - Request/response filtering middleware
- ✅ **high-contextcommerce-security.md** - E-commerce specific security rules
- ✅ **high-rag-security-hardening.md** - RAG security hardening
- ✅ **high-contextrouter-rag-security.md** - ContextRouter RAG authorization

## Technical Details

### Stack
- **Core**: Rust for high performance
- **Python Bindings**: PyO3 for integration with Python ecosystem
- **Validators**: 
  - ML models for prompt injection
  - Microsoft Presidio for PII detection
  - Heuristic algorithms for jailbreak detection

### Performance Targets
- **Filtering Latency**: <1ms per request
- **Throughput**: 10,000+ requests/second
- **Memory Footprint**: Minimal thanks to Rust

### Storage
- **ClickHouse**: Real-time analytics and aggregations
- **S3/R2**: Long-term archival for compliance
- **Retention**: Configurable retention policies

## Usage

### Basic Usage

```python
from contextshield import Shield

shield = Shield()

# Filter request
result = shield.filter(
    user_input="Your user query here",
    context="Retrieved context",
)

if result.allowed:
    # Continue processing
    pass
else:
    # Block or de-escalate
    handle_blocked(result.reason, result.flags)
```

### Integration with ContextRouter

```python
from contextrouter import ContextRouter
from contextshield import ShieldMiddleware

router = ContextRouter()
shield = ShieldMiddleware()

# Add middleware
router.add_middleware(shield)
```

### Configuration

```python
shield = Shield(
    prompt_injection_model="path/to/model",
    pii_detector="presidio",
    jailbreak_enabled=True,
    audit_backend="clickhouse",
    telemetry_exporter="otlp"
)
```

## Security-by-Design

### Invariants
- **Zero-trust**: All requests are validated regardless of source
- **Defense in depth**: Multi-layered protection at different levels
- **Audit everything**: All security events are logged and stored
- **Fail secure**: System blocks by default on errors

### Best Practices
- Never log full prompts or secrets
- Use safe previews for debugging
- Always validate context as untrusted data
- Ensure context isolation in RAG systems

## Compliance

ContextShield provides support for:
- **SOC 2**: Comprehensive audit trails and access controls
- **GDPR**: PII detection and data minimization
- **HIPAA**: Healthcare data protection and audit requirements
- **PCI DSS**: Payment data protection (via ContextCommerce integration)

## Documentation

Detailed development plans are located in `/plans/shield/`:
- [README.md](../../plans/shield/README.md) - Plans overview
- [high-enterprise-security-controls.md](../../plans/shield/high-enterprise-security-controls.md) - Enterprise security
- [high-rag-security-hardening.md](../../plans/shield/high-rag-security-hardening.md) - RAG security
- [high-enterprise-compliance-suite.md](../../plans/shield/high-enterprise-compliance-suite.md) - Compliance features

## Dependencies

- **ContextRouter**: For orchestration and agent flows
- **Microsoft Presidio**: For PII detection
- **OpenTelemetry SDK**: For tracing
- **ClickHouse**: For audit storage
- **Rust/PyO3**: For high performance

---

*ContextShield provides enterprise-grade security for the ContextUnity ecosystem with minimal performance impact.*
