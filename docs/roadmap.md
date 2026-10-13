---
title: "ContextUnity Platform Roadmap"
doc_type: guide
---

# ContextUnity Platform Roadmap

ContextUnity provides the unified Agentic Swarm Ecosystem runtime: service mesh,
hybrid gRPC memory (Brain), declarative graph execution and vendor-neutral classification
(Router), effect authorization and auditing (Shield), and typed SDK bootstrap (Core).

The platform release prioritizes delivering the runtime foundations required by consuming
extensions (Commerce) and hosts (Traverse):

## Milestone execution sequence

1. **`R-001` (Router manifest domains and toolkit identity)**
   - Parse typed Router domains from `contextunity.project.yaml` (`router.graph`).
   - Project toolkit tools as `ToolkitName.tool_name` through bundle generation.
   - Status: Admitted (`contextunity/R-001:router-domains`, `contextunity/R-001:toolkit-identity`).

2. **`R-101` (Router classification contract)**
   - Shared neutral schemas: `ClassificationRequest` and `ClassificationResult`.
   - Activate `ModelType.CLASSIFIER` and `BaseClassifier(BaseModel)` for System 1 decision models (TypeSafe Jev, OpenAI Decisions API) with System 2 Structured Outputs fallback.
   - Register the Cortex `platform:classify` platform tool with capability-matched dispatch.
   - Depends on: `R-001`.
   - Status: Admitted (`contextunity/R-101:classification-contract`, `contextunity/R-101:base-classifier-runtime`, `contextunity/R-101:classify-tool`).

3. **`P-201` (SDK bootstrap and Django client)**
   - Expose `contextunity_client` and Django settings resolver in Core SDK bootstrap.
   - Implement single-worker OS-lock election in .contextunity/runtime so only one worker registers the manifest and runs BiDi executor stream, while non-owners operate client-only.
   - Status: Admitted (`contextunity/P-201:django-client-bootstrap`, `contextunity/P-201:in-process-runtime`, `contextunity/P-201:executor-election`).

## Downstream consumer enablement

- Platform `R-101` and `P-201` unblock Commerce `EC-201` (autonomous 4-stage matcher).
- Platform `P-201` unblocks Traverse `TR-001` (Django ASGI host and Horoshop connector).
- Future platform bands (`B-10x` Brain ingestion, `S-10x` Shield authorization) will follow once the Commerce/Traverse production slice is proven.
