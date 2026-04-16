# RAG Agnostic Upload & Ingestion Pipeline
**Initiative**: `extensions/rag`
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
- **What are we building or modifying?**: An agnostic file upload pipeline. End-users upload context (books, videos, documents) via the `extensions/rag` API, which gets parsed by `ContextRouter` and persisted to `ContextBrain`.
- **Rationale & Impact (MANDATORY)**: `ContextBrain` is pure storage. Ingestion (chunking, format detection, LLM extraction) is an orchestration task that natively belongs in `ContextRouter` as a set of platform tools (universal parser). Because `ContextUnity RAG Extension` serves strictly as the HTTP gateway, it should not be burdened with document splitting or semantic operations. This keeps boundaries clean and highly scalable.

## 2. Boundaries & Invariants
- **Agnostic RAG Gateway**: `ContextUnity RAG Extension` MUST NOT import anything from `contextunity.brain.ingestion.*`. It has zero responsibility for splitting a PDF into semantic chunks.
- **Workflow Delegate**: `ContextUnity RAG Extension` relies on `ContextWorker` (Temporal) or `ContextRouter` to asynchronously process uploaded files. It must not block the main FastAPI HTTP thread.
- **Shared Network Storage**: Uploaded files will be temporarily written to the `APP_DATA/assets/ingestion/source/<type>/` directory to match `ContextBrain`'s expected ingress layout.

## 3. Execution Steps (Embedded ToDo)
- [ ] **Phase 1: RAG Upload API** Implement `POST /api/v1/context/upload` in `contextunity.rag/api/routers/context.py`. Validate file types and schemas (e.g. enforcing that `type="video"` requires `video_id` metadata), and securely drop files into the shared asset volume.
- [ ] **Phase 2: RAG API ↔ Orchestration Integration** Use `WorkerClient` to dispatch an asynchronously executing ingestion job whenever a new batch of files is uploaded. Alternatively, trigger a `ContextRouter` graph that wraps the task.
- [ ] **Phase 3: Universal Parser in Router** Repackage the legacy `ContextBrain` ingestion plugins (splitting text, extracting taxonomies) into `contextunity.router` as `platform_tools` (universal parsers). The new pipeline is: UI uploads file > triggers Router graph > Router runs platform parsers + LLM tasks > Router executes `BrainClient.upsert()`.
- [ ] **Phase 4: Manifest Integrations** Add `worker: { enabled: true }` back to `contextunity.project.yaml` in any project utilizing the RAG Extension for file uploads, configuring the corresponding Temporal workflow bindings.

## 4. User Review Required
> [!IMPORTANT]
> This represents a final architectural shift: **Ingestion is an orchestration problem**. The parsing, semantic chunking, and LLM summary routines will be refactored out of `ContextBrain` and implemented as universal parsing `platform_tools` in `ContextRouter`. `ContextUnity RAG Extension` will solely handle the raw file upload and immediately delegate execution.
