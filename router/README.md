# ContextRouter Plans

This directory contains all plans related to ContextRouter component.

## Directory Structure

### core/ - Core Functionality Plans
Core ContextRouter features and infrastructure:

- **high-postgres-pgvector-knowledge-store.md** - Migration from Vertex AI to Postgres+pgvector for all source types
- **high-postgres-cognee-transition.md** - Cognee KG extraction integration
- **high-google-voice-personal-assistant.md** - Voice I/O with STT/TTS for personal RAG assistant
- **low-gcs-fuse-assets.md** - GCS FUSE for taxonomy/ontology/KG storage
- **mid-vertex-rag-deployment.md** - Vertex AI RAG deployment
- **high-postgres-rerank-analysis.md** - Reranking strategies and analysis

**Done:**
- **done/mid-multi-provider-models-fallback.md** - Multi-provider LLM layer ✅ COMPLETED

### pro/ - Enterprise/Pro Features
Advanced features for enterprise deployments:

- **high-unified-memory-architecture.md** - 5-layer memory system (Semantic, Episodic, Entity, Procedural, Working)
- **high-memory-cache-transition.md** - Redis semantic cache
- **high-pro-postgres-memory-suite.md** - Advanced memory analytics
- **high-plugin-architecture.md** - Plugin system for graphs, agents, tools
- **high-integration-boundaries-extensibility.md** - Clean separation between brain and transport
- **high-enterprise-first-architecture.md** - Enterprise-ready architecture
- **high-observability-provenance-tracing.md** - End-to-end observability
- **high-federated-edge-deployment.md** - Edge deployment strategies
- **high-enterprise-analytics-platform.md** - Analytics for operations
- **high-websocket-architecture.md** - WebSocket architecture for real-time
- **mid-multi-instance-safe-state.md** - Multi-instance state management
- **mid-multi-instance-scaling.md** - Scaling strategies

**Done:**
- **done/cicd-service-account-separation.md** - CI/CD account separation ✅

### security/ - Security Hardening
Security-focused plans:

- **high-enterprise-security-controls.md** - KMS/HSM signing, Secret Manager, network perimeters
- **high-enterprise-compliance-suite.md** - Compliance requirements
- **high-rag-security-hardening.md** - RAG security (prompt injection, context isolation)
- **high-rag-chatbot-security-hardening.md** - Chatbot-specific security
- **high-contextrouter-rag-security.md** - ContextRouter RAG security
- **high-secrets-encryption-posture.md** - Secret lifecycle management
- **high-kms-hsm-signing-rotation.md** - Signing key rotation

**Done:**
- **done/low-security-fixes.md** - Security fixes ✅

## Related Documentation

See `/home/oleksii/Projects/contextrouter-plan/CONTEXT.md` for:
- Safety rules (MANDATORY)
- Plan creation guidelines
- Plan quality standards
- File operation protocols
- Emergency recovery procedures

See `/home/oleksii/Projects/contextrouter-plan/ROADMAP.md` for:
- Executive summary
- Implementation roadmap (Phases 1-5)
- Cross-cutting concerns
- Dependencies and prerequisites