# ContextBrain

Generated from Python AST and docstrings with Griffe.

Component: `services-brain`
Package: `contextunity.brain`
Code path: `services/brain`
Role: Memory service: knowledge, graph, episodic/user facts, Blackboard, traces, storage backends.

Modules: `308`
Public classes/functions/methods: `875`

## `contextunity.brain`

Path: `services/brain/src/contextunity/brain/__init__.py`

Module providing Module docstring is missing capabilities.

## `contextunity.brain.__main__`

Path: `services/brain/src/contextunity/brain/__main__.py`

Module providing Module docstring is missing capabilities.

### Function `main`

```python
main()
```

CLI entry point.

## `contextunity.brain.cell_confidence`

Path: `services/brain/src/contextunity/brain/cell_confidence.py`

Source-type confidence caps for canonical BrainCells (Phase 3 M01).

### Function `cap_confidence`

```python
cap_confidence(source_type: str, confidence: float) -> float
```

Clamp confidence to the cap for ``source_type`` (anti-theater rule).

## `contextunity.brain.cli`

Path: `services/brain/src/contextunity/brain/cli.py`

contextunity.brain CLI entry point.

### Function `main`

```python
main(ctx)
```

CLI entry point. Backwards-compatible argument routing.

### Function `serve`

```python
serve()
```

Start the gRPC service.

## `contextunity.brain.core`

Path: `services/brain/src/contextunity/brain/core/__init__.py`

Core framework primitives for contextunity.brain.

## `contextunity.brain.core.config`

Path: `services/brain/src/contextunity/brain/core/config/__init__.py`

Modular configuration system for contextunity.brain.

## `contextunity.brain.core.config.ingestion`

Path: `services/brain/src/contextunity/brain/core/config/ingestion.py`

Ingestion pipeline configuration.

### Class `RAGConfig`

```python
class RAGConfig
```

Retrieval-Augmented Generation configuration.

## `contextunity.brain.core.config.main`

Path: `services/brain/src/contextunity/brain/core/config/main.py`

Main configuration class that combines all config modules.

### Class `BrainConfig`

```python
class BrainConfig
```

Main configuration class for contextunity.brain.

### Class `BrainReadBulkheadConfig`

```python
class BrainReadBulkheadConfig
```

Independent service-side bounds for canonical memory retrieval RPCs.

### Class `EmbeddingEnrichmentConfig`

```python
class EmbeddingEnrichmentConfig
```

Bounded, operator-controlled asynchronous embedding settings.

### Class `SearchCellsConfig`

```python
class SearchCellsConfig
```

Brain-owned gate and descendant-depth cap for canonical SearchCells.

### Class `SynapsesConfig`

```python
class SynapsesConfig
```

BrainSynapse rollout flags.

### Class `UdbConfig`

```python
class UdbConfig
```

Operator-owned UniversalDebugBus rollout and bounded query settings.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> BrainConfig
```

Load brain config through the unified config loader.

### Function `reset_core_config`

```python
reset_core_config() -> None
```

### Function `set_core_config`

```python
set_core_config(config: BrainConfig) -> None
```

## `contextunity.brain.core.config.main.BrainConfig`

Path: `services/brain/src/contextunity/brain/core/config/main.py`

### Function `validate_embedding_dimension`

```python
validate_embedding_dimension() -> BrainConfig
```

Keep the configured provider vector space compatible with storage.

## `contextunity.brain.core.config.models`

Path: `services/brain/src/contextunity/brain/core/config/models.py`

Model and LLM configuration.

### Class `IngestionModelsConfig`

```python
class IngestionModelsConfig
```

Per-ingestion-stage model configuration (canonical).

### Class `ModelSelector`

```python
class ModelSelector
```

Model selection + fallback for a single component.

### Class `ModelsConfig`

```python
class ModelsConfig
```

Configuration settings for ModelsConfig.

## `contextunity.brain.core.config.providers`

Path: `services/brain/src/contextunity/brain/core/config/providers.py`

Strict provider configurations used by Brain-owned embedding generation.

### Class `EmbeddingProviderConfig`

```python
class EmbeddingProviderConfig
```

Operator-owned embedding provider profile.

### Class `PostgresConfig`

```python
class PostgresConfig
```

Configuration settings for PostgresConfig.

## `contextunity.brain.core.config.providers.EmbeddingProviderConfig`

Path: `services/brain/src/contextunity/brain/core/config/providers.py`

### Function `validate_provider_settings`

```python
validate_provider_settings() -> EmbeddingProviderConfig
```

Reject ambiguous or unreachable provider profiles at config load.

## `contextunity.brain.core.config.security`

Path: `services/brain/src/contextunity/brain/core/config/security.py`

Security configuration for contextunity.brain.

### Class `SecurityConfig`

```python
class SecurityConfig
```

Security settings for contextunity.brain.

### Class `SecurityPoliciesConfig`

```python
class SecurityPoliciesConfig
```

Security policies for data access control.

## `contextunity.brain.core.exceptions`

Path: `services/brain/src/contextunity/brain/core/exceptions.py`

Exception hierarchy for contextunity.brain.

### Class `BrainCellDataContractError`

```python
class BrainCellDataContractError
```

Persisted BrainCell data violates its canonical public contract.

### Class `BrainCellNotFoundError`

```python
class BrainCellNotFoundError
```

Requested BrainCell id does not exist for the resolved tenant scope.

### Class `BrainGraphError`

```python
class BrainGraphError
```

Knowledge graph operation failed.

### Class `BrainIngestionError`

```python
class BrainIngestionError
```

Document ingestion failed.

### Class `BrainPluginError`

```python
class BrainPluginError
```

Ingestion plugin failed.

### Class `BrainRegistryError`

```python
class BrainRegistryError
```

Registry lookup or registration failed.

### Class `BrainStorageError`

```python
class BrainStorageError
```

Brain storage is unavailable.

### Class `BrainValidationError`

```python
class BrainValidationError
```

Input or data validation failed.

### Class `ContextbrainError`

```python
class ContextbrainError
```

Base exception for contextunity.brain.

### Class `EmbeddingError`

```python
class EmbeddingError
```

Failed to generate embeddings.

### Class `SynapseDecayDisabledError`

```python
class SynapseDecayDisabledError
```

``decay_synapses`` was called while ``brain.yml: synapses.decay_enabled`` is off.

### Class `SynapseFeatureDisabledError`

```python
class SynapseFeatureDisabledError
```

BrainSynapse RPCs were called while ``brain.yml: synapses.enabled`` is off.

### Class `SynapseTenantMismatchError`

```python
class SynapseTenantMismatchError
```

A Synapse payload's ``tenant_id`` contradicts the caller's token scope.

### Class `UdbFeatureDisabledError`

```python
class UdbFeatureDisabledError
```

UDB application calls are disabled by the Brain C0 rollout gate.

## `contextunity.brain.core.interfaces`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

Core interfaces (ABCs + Protocols).

### Class `BaseAgent`

```python
class BaseAgent
```

Base class for LangGraph nodes (strict: nodes are classes).

### Class `BaseProvider`

```python
class BaseProvider
```

Sinks: accept ContextUnit envelope and persist/return it somewhere.

### Class `IRead`

```python
class IRead
```

Read interface (optionally secured; enforced when security enabled).

### Class `IWrite`

```python
class IWrite
```

Write interface (optionally secured; enforced when security enabled).

## `contextunity.brain.core.interfaces.BaseAgent`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `process`

```python
process(state: GraphState) -> dict[str, object]
```

Execute agent logic on the current graph state.

## `contextunity.brain.core.interfaces.BaseProvider`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `sink`

```python
sink(envelope: ContextUnit, *, token: ContextToken) -> object
```

Persist a ContextUnit to the target storage.

## `contextunity.brain.core.interfaces.IRead`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `read`

```python
read(query: str, *, limit: int = 5, filters: JsonDict | None = None, token: ContextToken) -> list[ContextUnit]
```

Retrieve ContextUnits matching a query.

## `contextunity.brain.core.interfaces.IWrite`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `write`

```python
write(data: ContextUnit, *, token: ContextToken) -> None
```

Persist a ContextUnit to the underlying store.

## `contextunity.brain.core.models`

Path: `services/brain/src/contextunity/brain/core/models.py`

Core data models for contextunity.brain.

### Class `Citation`

```python
class Citation
```

A citation reference for retrieved content.

### Class `RetrievedDoc`

```python
class RetrievedDoc
```

A retrieved document with metadata and content.

## `contextunity.brain.core.registry`

Path: `services/brain/src/contextunity/brain/core/registry.py`

Simplified registry system with factory pattern.

### Class `ComponentConstructor`

```python
class ComponentConstructor
```

Runtime class constructor wrapper with an explicit object return type.

### Class `ComponentFactory`

```python
class ComponentFactory
```

Factory for creating core components.

### Class `GraphBuilder`

```python
class GraphBuilder
```

Factory object that builds and returns a graph instance.

### Class `Registry`

```python
class Registry
```

Minimal registry for dynamic component registration.

### Function `register_agent`

```python
register_agent(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_agent', 'name': 'C'}]}, C]
```

Register an agent class.

### Function `register_connector`

```python
register_connector(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_connector', 'name': 'C'}]}, C]
```

Register a connector class for dynamic selection.

### Function `register_graph`

```python
register_graph(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_graph', 'name': 'GraphBuilder'}]}, GraphBuilder]
```

Decorator to register a graph builder.

### Function `register_provider`

```python
register_provider(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_provider', 'name': 'C'}]}, C]
```

Register a provider class for dynamic selection.

### Function `register_transformer`

```python
register_transformer(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_transformer', 'name': 'C'}]}, C]
```

Register a transformer class for dynamic selection.

### Function `scan`

```python
scan(plugin_dir: Path) -> None
```

Scan a directory for Python plugins and import them.

### Function `select_connector`

```python
select_connector(name: str, kwargs: object = {}) -> object
```

Dynamically select a connector from registry.

### Function `select_provider`

```python
select_provider(name: str, kwargs: object = {}) -> object
```

Dynamically select a provider from registry.

### Function `select_transformer`

```python
select_transformer(name: str, kwargs: object = {}) -> object
```

Dynamically select a transformer from registry.

## `contextunity.brain.core.registry.ComponentFactory`

Path: `services/brain/src/contextunity/brain/core/registry.py`

### Function `create_connector`

```python
create_connector(name: str, kwargs: object = {}) -> object
```

Create a data connector instance.

### Function `create_provider`

```python
create_provider(name: str, kwargs: object = {}) -> object
```

Create a storage provider instance.

### Function `create_transformer`

```python
create_transformer(name: str, kwargs: object = {}) -> object
```

Create a transformer instance.

### Function `register_connector_factory`

```python
register_connector_factory(cls, name: str, factory: ComponentConstructor) -> None
```

### Function `register_provider_factory`

```python
register_provider_factory(cls, name: str, factory: ComponentConstructor) -> None
```

### Function `register_transformer_factory`

```python
register_transformer_factory(cls, name: str, factory: ComponentConstructor) -> None
```

## `contextunity.brain.core.registry.Registry`

Path: `services/brain/src/contextunity/brain/core/registry.py`

### Function `get`

```python
get(key: str) -> object
```

Retrieve the requested operation.

### Function `has`

```python
has(key: str) -> bool
```

Check if a key exists in the registry.

### Function `list_keys`

```python
list_keys() -> list[str]
```

List all available keys in the registry.

### Function `register`

```python
register(key: str, value: object, *, overwrite: bool = False) -> None
```

Register the specified operation.

## `contextunity.brain.core.state`

Path: `services/brain/src/contextunity/brain/core/state.py`

Core (vendor-agnostic) agent state models.

### Function `get_last_user_query`

```python
get_last_user_query(messages: Sequence[BaseMessage]) -> str
```

Extract the text of the last HumanMessage from a list of messages.

## `contextunity.brain.core.types`

Path: `services/brain/src/contextunity/brain/core/types.py`

Core type definitions and utilities for contextunity.brain.

## `contextunity.brain.docs_ingest`

Path: `services/brain/src/contextunity/brain/docs_ingest.py`

Brain-owned persistence adapter for documentation BrainCells.

### Function `ingest_documentation_cell`

```python
ingest_documentation_cell(storage: BrainStorageProtocol, *, content: str, source_path: str, doc_type: str, phase: int, symbol: str | None = None, visibility: CellVisibility = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, documentation_visibility: DocumentationVisibility = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_DOCUMENTATION_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}, metadata: JsonDict | None = None) -> str
```

Upsert one documentation BrainCell under ``_doc``.

### Function `ingest_documentation_sources`

```python
ingest_documentation_sources(storage: BrainStorageProtocol, sources: Sequence[DocumentationCellSource]) -> list[str]
```

Write validated documentation source records as BrainCells.

## `contextunity.brain.embedding_space`

Path: `services/brain/src/contextunity/brain/embedding_space.py`

Deployment-wide embedding-space defaults shared by config and storage.

## `contextunity.brain.evaluators`

Path: `services/brain/src/contextunity/brain/evaluators.py`

Module providing Module docstring is missing capabilities.

### Class `GroundTruthCase`

```python
class GroundTruthCase
```

### Class `MatchAgent`

```python
class MatchAgent
```

### Class `MatchEvaluator`

```python
class MatchEvaluator
```

Framework for evaluating Matcher Agent accuracy against a Golden Set.

### Class `MatchResult`

```python
class MatchResult
```

Result of a single match evaluation case.

## `contextunity.brain.evaluators.MatchEvaluator`

Path: `services/brain/src/contextunity/brain/evaluators.py`

### Function `evaluate`

```python
evaluate(agent_func: MatchAgent) -> dict[str, float]
```

Run evaluation against the provided agent function.

## `contextunity.brain.ingest`

Path: `services/brain/src/contextunity/brain/ingest.py`

Module providing Module docstring is missing capabilities.

### Class `IngestionService`

```python
class IngestionService
```

Handles the ETL pipeline for ingesting knowledge into contextunity.brain.

### Class `TextEmbedder`

```python
class TextEmbedder
```

## `contextunity.brain.ingest.IngestionService`

Path: `services/brain/src/contextunity/brain/ingest.py`

### Function `ingest_document`

```python
ingest_document(content: str | bytes, metadata: JsonDict, *, tenant_id: str, modality: str = 'text', embedder: TextEmbedder | None = None, user_id: str | None = None, source_type: str = 'document') -> str
```

Process and store content based on its modality.

## `contextunity.brain.ingest.TextEmbedder`

Path: `services/brain/src/contextunity/brain/ingest.py`

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

## `contextunity.brain.ingestion`

Path: `services/brain/src/contextunity/brain/ingestion/__init__.py`

Ingestion modules for various data processing pipelines.

## `contextunity.brain.ingestion.datasets`

Path: `services/brain/src/contextunity/brain/ingestion/datasets/__init__.py`

Dataset Generation Ingestion Module (Stub).

## `contextunity.brain.ingestion.etl`

Path: `services/brain/src/contextunity/brain/ingestion/etl/__init__.py`

ETL Ingestion Module (Stub).

## `contextunity.brain.ingestion.indexing`

Path: `services/brain/src/contextunity/brain/ingestion/indexing/__init__.py`

Search Index Ingestion Module (Stub).

## `contextunity.brain.ingestion.observability`

Path: `services/brain/src/contextunity/brain/ingestion/observability/__init__.py`

Observability Ingestion Module (Stub).

## `contextunity.brain.ingestion.rag`

Path: `services/brain/src/contextunity/brain/ingestion/rag/__init__.py`

RAG ingestion module (staged pipeline + helpers).

## `contextunity.brain.ingestion.rag.config`

Path: `services/brain/src/contextunity/brain/ingestion/rag/config.py`

Configuration and path constants for the ingestion pipeline.

### Class `IngestionPluginWithSourceDir`

```python
class IngestionPluginWithSourceDir
```

Plugin exposing a default assets subdirectory name.

### Function `ensure_directories_exist`

```python
ensure_directories_exist(paths: dict[str, Path] | None = None) -> None
```

Ensure all required asset directories exist.

### Function `get_assets_paths`

```python
get_assets_paths(config: RagIngestionConfig | None = None) -> dict[str, Path]
```

Get standardized asset paths from configuration.

### Function `get_plugin_source_dir`

```python
get_plugin_source_dir(plugin_type: str, config: RagIngestionConfig | None = None, plugin_instance: IngestionPluginWithSourceDir | None = None) -> Path
```

Get source directory for a specific plugin type.

### Function `load_config`

```python
load_config(config_path: Path | None = None, *, force: bool = False) -> RagIngestionConfig
```

Load configuration from TOML file (cached).

## `contextunity.brain.ingestion.rag.core`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/__init__.py`

Core ingestion pipeline components.

## `contextunity.brain.ingestion.rag.core.batch`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/batch.py`

Unified batch processing utilities for LLM operations.

### Class `BatchResult`

```python
class BatchResult
```

Result of batch processing with success/failure tracking.

### Function `batch_transform`

```python
batch_transform(items: Sequence[T], *, core_cfg: BrainConfig, prompt_builder: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'list'}, 'slice': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'tuple'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'batch_transform', 'name': 'int'}, {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'T'}], 'implicit': True}}}]}, str], result_parser: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'batch_transform', 'name': 'str'}, {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'int'}]}, R | None], batch_size: int = 50, model: str | None = None, label: str = 'items') -> dict[int, R]
```

Batch transform items, returning dict of index -> result.

### Function `batch_validate`

```python
batch_validate(items: Sequence[T], *, core_cfg: BrainConfig, prompt_builder: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_validate', 'name': 'list'}, 'slice': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_validate', 'name': 'tuple'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'batch_validate', 'name': 'int'}, {'cls': 'ExprName', 'member': 'batch_validate', 'name': 'T'}], 'implicit': True}}}]}, str], batch_size: int = 50, model: str | None = None, parse_decision: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'batch_validate', 'name': 'str'}]}, bool] = {'body': {'cls': 'ExprCompare', 'comparators': [{'arguments': [], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 's'}, {'cls': 'ExprName', 'member': None, 'name': 'upper'}]}}], 'left': "'VALUABLE'", 'operators': ['in']}, 'cls': 'ExprLambda', 'parameters': [{'annotation': None, 'cls': 'ExprParameter', 'default': None, 'kind': 'positional or keyword', 'name': 's'}]}, on_error: str = 'keep', label: str = 'items') -> set[int]
```

Batch validate items, returning indices of valid items.

### Function `chunked`

```python
chunked(iterable: Iterable[T], size: int) -> Iterable[list[T]]
```

Yield successive chunks of given size from iterable.

### Function `filter_by_indices`

```python
filter_by_indices(items: Sequence[T], valid_indices: set[int]) -> list[T]
```

Filter sequence keeping only items at valid indices.

## `contextunity.brain.ingestion.rag.core.batch.BatchResult`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/batch.py`

### Function `get`

```python
get(idx: int, default: T | None = None) -> T | None
```

Get result by original index.

## `contextunity.brain.ingestion.rag.core.constants`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/constants.py`

Named constants for ingestion pipeline.

## `contextunity.brain.ingestion.rag.core.loaders`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/loaders.py`

Common file loading utilities and mixins for ingestion plugins.

### Class `FileLoaderMixin`

```python
class FileLoaderMixin
```

Mixin providing common file loading utilities for plugins.

### Class `LoadedFile`

```python
class LoadedFile
```

Result of loading a single file.

### Function `find_alternative_dir`

```python
find_alternative_dir(base_path: Path, alternatives: tuple[str, ...]) -> Path | None
```

Find first existing alternative directory.

### Function `iter_files`

```python
iter_files(directory: Path, *, extensions: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': ["'.txt'", "'.md'"], 'implicit': False}, recursive: bool = False, skip_hidden: bool = True) -> Iterator[Path]
```

Iterate over files matching extensions in directory.

### Function `load_text_files`

```python
load_text_files(directory: Path, *, extensions: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': ["'.txt'", "'.md'"], 'implicit': False}, transform: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'load_text_files', 'name': 'LoadedFile'}]}, LoadedFile | None] | None = None) -> list[LoadedFile]
```

Load all text files from directory.

### Function `read_text_file`

```python
read_text_file(path: Path, *, encodings: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': ["'utf-8'", "'cp1252'", "'latin-1'"], 'implicit': False}, errors: str = 'ignore') -> LoadedFile | None
```

Read text file with encoding fallback.

## `contextunity.brain.ingestion.rag.core.plugins`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/plugins.py`

Base class for ingestion plugins.

### Class `IngestionPlugin`

```python
class IngestionPlugin
```

Abstract base class for ingestion plugins.

## `contextunity.brain.ingestion.rag.core.plugins.IngestionPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/plugins.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Scans the assets directory and loads raw content.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], *, taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None) -> list[ShadowRecord]
```

Chunks the raw data and transforms it into ShadowRecords.

## `contextunity.brain.ingestion.rag.core.prompts`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/prompts.py`

Centralized prompt templates for ingestion-time LLM calls.

### Function `book_batch_analysis_prompt`

```python
book_batch_analysis_prompt(*, items_text: str, taxonomy_categories: list[str] | None = None) -> str
```

Prompt for batch LLM analysis of book chunks.

### Function `qa_batch_analysis_prompt`

```python
qa_batch_analysis_prompt(*, items_text: str, taxonomy_categories: list[str] | None = None) -> str
```

Qa batch analysis prompt.

### Function `qa_rephrase_question_prompt`

```python
qa_rephrase_question_prompt(*, question: str, answer: str) -> str
```

Prompt to rephrase unclear questions using answer context.

### Function `qa_speaker_detection_prompt`

```python
qa_speaker_detection_prompt(*, transcript: str) -> str
```

Qa speaker detection prompt.

### Function `qa_validate_answer_prompt`

```python
qa_validate_answer_prompt(*, answer_text: str, topic: str) -> str
```

Prompt to validate if QA answer content is worth indexing.

### Function `qa_validate_question_prompt`

```python
qa_validate_question_prompt(*, raw_text: str, answer_context: str) -> str
```

Prompt to validate and extract meaningful questions from conversation text.

### Function `video_validate_segment_prompt`

```python
video_validate_segment_prompt(*, segment_text: str, video_title: str) -> str
```

Prompt to validate if a video segment is worth indexing.

### Function `web_summary_prompt`

```python
web_summary_prompt(*, content: str, categories: list[str] | None = None) -> str
```

Web summary prompt.

## `contextunity.brain.ingestion.rag.core.registry`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/registry.py`

Plugin registry for ingestion plugins.

### Function `get_all_plugins`

```python
get_all_plugins() -> list[type[IngestionPlugin]]
```

Get all registered plugins.

### Function `get_plugin_class`

```python
get_plugin_class(source_type: str) -> type[IngestionPlugin]
```

Retrieve a plugin class by source type.

### Function `register_plugin`

```python
register_plugin(source_type: str)
```

Decorator to register a plugin class.

## `contextunity.brain.ingestion.rag.core.types`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/types.py`

Core data types for the ingestion pipeline.

### Class `BaseStructData`

```python
class BaseStructData
```

Represent and manage Base Struct Data logic within the system.

### Class `BookStructData`

```python
class BookStructData
```

Represent and manage Book Struct Data logic within the system.

### Class `GraphEnrichmentResult`

```python
class GraphEnrichmentResult
```

Result of a graph enrichment call used during ingestion.

### Class `IngestionMetadata`

```python
class IngestionMetadata
```

Flexible metadata container for ingestion data.

### Class `KnowledgeStructData`

```python
class KnowledgeStructData
```

Represent and manage Knowledge Struct Data logic within the system.

### Class `QAStructData`

```python
class QAStructData
```

Represent and manage Q A Struct Data logic within the system.

### Class `RawData`

```python
class RawData
```

Intermediate object returned by loaders.

### Class `ShadowRecord`

```python
class ShadowRecord
```

Final output object that maps to Vertex AI schema.

### Class `VideoStructData`

```python
class VideoStructData
```

Represent and manage Video Struct Data logic within the system.

### Class `WebStructData`

```python
class WebStructData
```

Represent and manage Web Struct Data logic within the system.

## `contextunity.brain.ingestion.rag.core.utils`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/utils.py`

Shared ingestion helpers.

### Function `build_enriched_input_text`

```python
build_enriched_input_text(*, content: str, keywords: list[str] | None = None, summary: str | None = None, parent_categories: list[str] | None = None) -> str
```

Build ShadowRecord.input_text (search payload) with natural-language enrichment.

### Function `clean_markdown_headers`

```python
clean_markdown_headers(text: str) -> str
```

Clean markdown headers: strip extra spaces and normalize formatting.

### Function `clean_str_list`

```python
clean_str_list(items: Sequence[object] | None, *, limit: int, dedupe_case_insensitive: bool = True) -> list[str]
```

Normalize a list of mixed items into a list of strings (optionally de-duped).

### Function `filter_testimonial_signatures`

```python
filter_testimonial_signatures(content: str) -> str
```

Filter out testimonial signature lines that shouldn't be treated as chapters.

### Function `get_graph_enrichment`

```python
get_graph_enrichment(*, text: str, enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'get_graph_enrichment', 'name': 'str'}]}, GraphEnrichmentResult]) -> tuple[list[str], str, list[str]]
```

Normalize GraphEnricher output to (keywords, summary, parent_categories).

### Function `is_str_dict`

```python
is_str_dict(obj: object) -> TypeGuard[dict[str, object]]
```

Narrow *obj* to ``dict[str, object]``.

### Function `llm_generate_tsv`

```python
llm_generate_tsv(*, core_cfg: BrainConfig, prompt: str, model: str, max_tokens: int = 2048, temperature: float = 0.1, retries: int = 3) -> str
```

LLM call with retry, returns raw text (for TSV parsing).

### Function `load_taxonomy_safe`

```python
load_taxonomy_safe(taxonomy_path: Path | None = None) -> StructData | None
```

Load taxonomy JSON from disk with graceful degradation.

### Function `normalize_ambiguous_unicode`

```python
normalize_ambiguous_unicode(text: str) -> str
```

Normalize ambiguous unicode characters to ASCII equivalents.

### Function `normalize_clean_text`

```python
normalize_clean_text(text: str) -> str
```

Normalize UI text fields (quote/answer) to a clean, human-readable string.

### Function `parallel_map`

```python
parallel_map(items: Iterable[T], fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'parallel_map', 'name': 'T'}]}, R], *, workers: int, ordered: bool = False, swallow_exceptions: bool = True) -> list[R | None]
```

Run fn(item) across items with bounded parallelism.

### Function `parse_tsv_line`

```python
parse_tsv_line(line: str) -> list[str]
```

Split TSV line, handling both real tabs and literal '<TAB>'.

### Function `resolve_workers`

```python
resolve_workers(*, config: RagIngestionConfig, workers: int | None) -> int
```

Resolve requested worker count.

### Function `strip_markdown_from_text`

```python
strip_markdown_from_text(text: str) -> str
```

Strip markdown formatting from text (headers, bold, italic, etc.).

## `contextunity.brain.ingestion.rag.graph`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/__init__.py`

Knowledge graph package.

## `contextunity.brain.ingestion.rag.graph.builder`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/builder.py`

Knowledge graph builder from raw data.

### Class `GraphBuilder`

```python
class GraphBuilder
```

Builds a knowledge graph from raw ingestion data.

## `contextunity.brain.ingestion.rag.graph.builder.GraphBuilder`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/builder.py`

### Function `build`

```python
build(raw_data_list: list[RawData], output_path: Path, *, incremental: bool = False) -> None
```

Build graph from raw data and save to disk.

## `contextunity.brain.ingestion.rag.graph.lookup`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/lookup.py`

Knowledge graph enricher for text chunks.

### Class `GraphEnricher`

```python
class GraphEnricher
```

Enriches text chunks with knowledge graph context.

## `contextunity.brain.ingestion.rag.graph.lookup.GraphEnricher`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/lookup.py`

### Function `get_context`

```python
get_context(text_chunk: str) -> GraphEnrichmentResult
```

Get graph context for a text chunk.

## `contextunity.brain.ingestion.rag.graph.prompts`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/prompts.py`

Prompts for knowledge graph extraction.

### Function `build_taxonomy_context`

```python
build_taxonomy_context(taxonomy: JsonDict | None) -> str
```

Build taxonomy context string for the extraction prompt.

### Function `format_extraction_prompt`

```python
format_extraction_prompt(text: str, taxonomy: JsonDict | None = None) -> str
```

Format the extraction prompt with text and taxonomy context.

## `contextunity.brain.ingestion.rag.graph.serialization`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/serialization.py`

Secure graph serialization utilities.

### Function `load_graph_secure`

```python
load_graph_secure(file_path: Path, hash_file_path: Path | None = None) -> [str]
```

Load a graph securely with integrity verification.

### Function `save_graph_secure`

```python
save_graph_secure(graph: [str], file_path: Path, hash_file_path: Path | None = None) -> None
```

Save a graph securely with integrity verification.

## `contextunity.brain.ingestion.rag.graph.utils`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/utils.py`

Graph building utilities.

### Function `clean_entity`

```python
clean_entity(entity: str) -> str | None
```

Clean entity name, removing OCR artifacts, whitespace, and special chars.

### Function `clean_label`

```python
clean_label(label: str, allowed_labels: set[str]) -> str | None
```

Clean and validate relation label. Returns None if invalid.

### Function `extract_name_key`

```python
extract_name_key(name: str) -> str | None
```

Extract name key for grouping (first name + initial or first name).

### Function `find_best_canonical`

```python
find_best_canonical(entity: str, candidates: list[tuple[int, str]], max_diff: int = 10) -> str | None
```

Find best canonical form from candidates (prefer longest, within max_diff).

### Function `is_name_like`

```python
is_name_like(text: str) -> bool
```

Check if text looks like a name (multi-word).

### Function `normalize_article`

```python
normalize_article(text: str) -> str
```

Remove leading articles from text.

## `contextunity.brain.ingestion.rag.plugins`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/__init__.py`

Ingestion plugins for various content types.

## `contextunity.brain.ingestion.rag.plugins.book`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/__init__.py`

Book plugin components.

## `contextunity.brain.ingestion.rag.plugins.book.analyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/analyzer.py`

Book analysis component for Book plugin.

### Class `BookAnalyzer`

```python
class BookAnalyzer
```

Handles batch analysis and chunking of book content.

## `contextunity.brain.ingestion.rag.plugins.book.analyzer.BookAnalyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/analyzer.py`

### Function `analyze_batch`

```python
analyze_batch(chunks: list[str]) -> list[JsonDict]
```

Analyze book chunks in batch for themes and topics.

### Function `chunk_by_chapters`

```python
chunk_by_chapters(content: str, chapters: list[JsonDict]) -> list[JsonDict]
```

Split content by chapter boundaries.

### Function `estimate_reading_time`

```python
estimate_reading_time(text: str) -> int
```

Estimate reading time in minutes.

## `contextunity.brain.ingestion.rag.plugins.book.extractor`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/extractor.py`

PDF extraction component for Book plugin.

### Class `PDFExtractor`

```python
class PDFExtractor
```

Handles PDF parsing and table of contents extraction.

## `contextunity.brain.ingestion.rag.plugins.book.extractor.PDFExtractor`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/extractor.py`

### Function `extract_text_with_pymupdf4llm`

```python
extract_text_with_pymupdf4llm(pdf_path: Path) -> str
```

Extract text using pymupdf4llm for better formatting.

### Function `extract_toc`

```python
extract_toc(pdf_path: Path) -> list[JsonDict]
```

Extract table of contents from PDF.

### Function `get_page_count`

```python
get_page_count(pdf_path: Path) -> int
```

Get total page count of PDF.

## `contextunity.brain.ingestion.rag.plugins.book.normalizer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/normalizer.py`

Content normalization component for Book plugin.

### Class `ContentNormalizer`

```python
class ContentNormalizer
```

Handles text cleaning and normalization for book content.

## `contextunity.brain.ingestion.rag.plugins.book.normalizer.ContentNormalizer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/normalizer.py`

### Function `clean_text`

```python
clean_text(text: str) -> str
```

Clean and normalize extracted text.

### Function `normalize_unicode`

```python
normalize_unicode(text: str) -> str
```

Normalize problematic Unicode characters.

### Function `split_into_chunks`

```python
split_into_chunks(text: str, max_chunk_size: int = 2000) -> list[str]
```

Split text into manageable chunks.

## `contextunity.brain.ingestion.rag.plugins.book.plugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/plugin.py`

Book ingestion plugin using PyMuPDF TOC extraction for accurate chapter detection.

### Class `BookPlugin`

```python
class BookPlugin
```

Plugin for processing PDF books using PyMuPDF TOC extraction for accurate chapter detection.

### Function `clean_book_content`

```python
clean_book_content(text: str, *, keep_page_markers: bool = False) -> str
```

Remove PDF artifacts and formatting noise from book content.

## `contextunity.brain.ingestion.rag.plugins.book.plugin.BookPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/plugin.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load PDF files using PyMuPDF TOC for chapter extraction and pymupdf4llm for content.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform book data by chunking within chapters (by paragraphs, avoid mid-sentence breaks).

## `contextunity.brain.ingestion.rag.plugins.book.transformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/transformer.py`

Main Book transformer that orchestrates all book processing components.

### Class `BookTransformer`

```python
class BookTransformer
```

Main book transformer that orchestrates all book processing.

## `contextunity.brain.ingestion.rag.plugins.book.transformer.BookTransformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/transformer.py`

### Function `create_structured_records`

```python
create_structured_records(transformation_result: JsonDict, taxonomy: StructData | None = None) -> list[JsonDict]
```

Create structured records from transformation result.

### Function `transform_multiple_pdfs`

```python
transform_multiple_pdfs(pdf_paths: list[Path]) -> list[JsonDict]
```

Transform multiple PDFs.

### Function `transform_pdf`

```python
transform_pdf(pdf_path: Path) -> JsonDict
```

Transform a single PDF into processed content.

## `contextunity.brain.ingestion.rag.plugins.qa`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/__init__.py`

QA plugin components.

## `contextunity.brain.ingestion.rag.plugins.qa.analyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/analyzer.py`

Question analysis component for QA plugin.

### Class `QuestionAnalyzer`

```python
class QuestionAnalyzer
```

Handles question extraction, validation, and analysis.

## `contextunity.brain.ingestion.rag.plugins.qa.analyzer.QuestionAnalyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/analyzer.py`

### Function `analyze_segments_batch`

```python
analyze_segments_batch(chunks: list[JsonDict]) -> dict[int, dict[str, str]]
```

Analyze conversation segments in batch using LLM.

## `contextunity.brain.ingestion.rag.plugins.qa.plugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/plugin.py`

Q&A ingestion plugin for conversational transcripts.

### Class `QAPlugin`

```python
class QAPlugin
```

Plugin for processing conversational Q&A transcripts with speaker identification.

## `contextunity.brain.ingestion.rag.plugins.qa.plugin.QAPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/plugin.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load Q&A transcripts from text files.

### Function `merge_interruptions`

```python
merge_interruptions(interactions: list[dict[str, str]]) -> list[dict[str, str]]
```

Merge short speaker interruptions with previous segment.

### Function `set_core_cfg`

```python
set_core_cfg(core_cfg: BrainConfig) -> None
```

Configure the core cfg settings.

### Function `split_by_speakers_llm`

```python
split_by_speakers_llm(content: str) -> list[dict[str, str]]
```

Split content by speaker changes using LLM.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform conversational transcripts into Q&A chunks.

## `contextunity.brain.ingestion.rag.plugins.qa.speaker`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/speaker.py`

Speaker processing component for QA plugin.

### Class `SpeakerProcessor`

```python
class SpeakerProcessor
```

Handles speaker detection and conversation segmentation.

## `contextunity.brain.ingestion.rag.plugins.qa.speaker.SpeakerProcessor`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/speaker.py`

### Function `merge_interruptions`

```python
merge_interruptions(interactions: list[dict[str, str]]) -> list[dict[str, str]]
```

Merge short interruptions with previous speaker turns.

### Function `split_by_speakers_llm`

```python
split_by_speakers_llm(content: str) -> list[dict[str, str]]
```

Use LLM to split conversation by speakers.

## `contextunity.brain.ingestion.rag.plugins.qa.taxonomy_mapper`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/taxonomy_mapper.py`

Taxonomy mapping component for QA plugin.

### Class `TaxonomyMapper`

```python
class TaxonomyMapper
```

Handles mapping of content to taxonomy categories.

## `contextunity.brain.ingestion.rag.plugins.qa.taxonomy_mapper.TaxonomyMapper`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/taxonomy_mapper.py`

### Function `map_to_taxonomy`

```python
map_to_taxonomy(content: str, taxonomy: StructData | None = None) -> list[str]
```

Map content to relevant taxonomy categories.

### Function `update_taxonomy`

```python
update_taxonomy(new_taxonomy: StructData) -> None
```

Update the taxonomy data.

## `contextunity.brain.ingestion.rag.plugins.qa.transformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/transformer.py`

Main QA transformer that orchestrates all QA processing components.

### Class `QATransformer`

```python
class QATransformer
```

Main QA transformer that orchestrates all QA processing.

## `contextunity.brain.ingestion.rag.plugins.qa.transformer.QATransformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/transformer.py`

### Function `transform_content`

```python
transform_content(content: str, taxonomy: StructData | None = None, *, session_title: str = '') -> list[JsonDict]
```

Transform raw QA content into structured Q&A pairs.

## `contextunity.brain.ingestion.rag.plugins.text`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/text.py`

Generic text/knowledge ingestion plugin.

### Class `TextPlugin`

```python
class TextPlugin
```

Plugin for processing generic text/knowledge files.

## `contextunity.brain.ingestion.rag.plugins.text.TextPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/text.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load .txt or .md files as-is.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform text data with taxonomy term matching for enhanced retrieval.

## `contextunity.brain.ingestion.rag.plugins.video`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/video.py`

Video ingestion plugin.

### Class `VideoPlugin`

```python
class VideoPlugin
```

Plugin for processing video transcripts.

### Function `extract_youtube_id_from_filename`

```python
extract_youtube_id_from_filename(filename: str) -> tuple[str | None, str]
```

Extract YouTube ID from filename and return clean title.

### Function `smart_glue_words`

```python
smart_glue_words(words: list[JsonDict]) -> list[JsonDict]
```

Combine words into sentences using smart gluing logic.

## `contextunity.brain.ingestion.rag.plugins.video.VideoPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/video.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load video transcripts from JSON files or youtube_transcript_api format.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform video data using sliding window chunking.

## `contextunity.brain.ingestion.rag.plugins.web`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/web.py`

Web content ingestion plugin.

### Class `WebPlugin`

```python
class WebPlugin
```

Plugin for processing web content.

## `contextunity.brain.ingestion.rag.plugins.web.WebPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/web.py`

### Function `load`

```python
load(assets_path: str, config: RagIngestionConfig | None = None) -> list[RawData]
```

Load web content from multiple supported formats.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform web data using standard text splitting with taxonomy keywords.

## `contextunity.brain.ingestion.rag.processors`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/__init__.py`

Processors for ingestion pipeline.

### Function `generate_persona_profile`

```python
generate_persona_profile(all_data: list[RawData], output_path: Path, *, core_cfg: BrainConfig, persona_name: str = 'Speaker Name', bio_text: str | None = None, sample_count: int = 50, max_chars_per_sample: int = 500, max_output_tokens: int = 8192) -> None
```

Lazy import wrapper to avoid circular imports at module import time.

## `contextunity.brain.ingestion.rag.processors.style`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/style.py`

Style processor for persona profile generation.

### Function `generate_persona_profile`

```python
generate_persona_profile(all_data: list[RawData], output_path: Path, *, core_cfg: BrainConfig, persona_name: str = 'Speaker Name', bio_text: str | None = None, sample_count: int = 50, max_chars_per_sample: int = 500, max_output_tokens: int = 8192) -> None
```

Generate a persona system instruction from content samples.

## `contextunity.brain.ingestion.rag.processors.taxonomy`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy/__init__.py`

Taxonomy ingestion helpers (sampling, triage, guided extraction).

## `contextunity.brain.ingestion.rag.processors.taxonomy.common`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy/common.py`

Module providing Module docstring is missing capabilities.

### Class `TaxonomySample`

```python
class TaxonomySample
```

Represent and manage Taxonomy Sample logic within the system.

### Function `clean_for_taxonomy_sample`

```python
clean_for_taxonomy_sample(text: str) -> str
```

Deterministic cleaning for taxonomy extraction.

### Function `stable_hash_u64`

```python
stable_hash_u64(s: str) -> int
```

Deterministic hash used for sampling (order-independent).

### Function `windowed_snippets`

```python
windowed_snippets(text: str, *, window_chars: int, max_windows: int) -> list[str]
```

Deterministically sample multiple windows from long content.

## `contextunity.brain.ingestion.rag.processors.taxonomy.sampling`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy/sampling.py`

Module providing Module docstring is missing capabilities.

### Function `collect_clean_text_samples_from_dir`

```python
collect_clean_text_samples_from_dir(*, clean_text_dir: Path, config: RagIngestionConfig, max_samples: int) -> list[TaxonomySample]
```

Pass A: deterministic, doc-aware sampling from CleanText JSONL files.

## `contextunity.brain.ingestion.rag.processors.taxonomy_builder`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy_builder.py`

Taxonomy builder (CleanText -> taxonomy.json).

### Function `build_taxonomy`

```python
build_taxonomy(source_root: Path, output_path: Path, config: RagIngestionConfig, core_cfg: BrainConfig, *, force_rebuild: bool = False, workers: int = 4) -> JsonDict
```

Build taxonomy from CleanText samples.

## `contextunity.brain.ingestion.rag.protocols`

Path: `services/brain/src/contextunity/brain/ingestion/rag/protocols.py`

Protocol surfaces for optional third-party ingestion dependencies.

### Class `DiscoveryEngineV1Bindings`

```python
class DiscoveryEngineV1Bindings
```

Typed accessors for ``google.cloud.discoveryengine_v1``.

### Function `bs4_parse`

```python
bs4_parse(html: str) -> _HtmlSoup
```

Parse HTML with BeautifulSoup when ``bs4`` is installed.

### Function `discovery_engine_v1_bindings`

```python
discovery_engine_v1_bindings() -> DiscoveryEngineV1Bindings
```

Load Discovery Engine v1 symbols without propagating library ``Any``.

### Function `fitz_get_toc`

```python
fitz_get_toc(path: str | Path) -> list[tuple[int, str, int]]
```

Read PDF table of contents as (level, title, page) tuples.

### Function `fitz_is_available`

```python
fitz_is_available() -> bool
```

Return whether PyMuPDF can be loaded.

### Function `fitz_open`

```python
fitz_open(path: str | Path) -> _PdfDocument
```

Open a PDF via PyMuPDF without propagating ``Any`` from dynamic imports.

### Function `fitz_page_count`

```python
fitz_page_count(path: str | Path) -> int
```

Return total page count for a PDF.

### Function `fitz_page_text`

```python
fitz_page_text(doc: _PdfDocument, page_index: int) -> str
```

Extract plain text from a single PDF page.

### Function `gcs_storage_client`

```python
gcs_storage_client() -> _GcsClient
```

Construct a GCS client without propagating library ``Any``.

### Function `import_module_object`

```python
import_module_object(name: str) -> object
```

Load a module without propagating ``importlib``'s ``Any``.

### Function `pymupdf4llm_to_markdown`

```python
pymupdf4llm_to_markdown(path: str | Path, kwargs: object = {}) -> str
```

Convert PDF to markdown via pymupdf4llm when installed.

### Function `soup_anchor_hrefs`

```python
soup_anchor_hrefs(soup: _HtmlSoup) -> list[str]
```

Extract absolute-ready href strings from anchor tags.

### Function `soup_decompose_tags`

```python
soup_decompose_tags(soup: _HtmlSoup, names: list[str]) -> None
```

Remove script/style/noscript tags from a parsed document.

### Function `soup_meta_content`

```python
soup_meta_content(soup: _HtmlSoup, *, name: str | None = None, prop: str | None = None) -> str
```

### Function `soup_plain_text`

```python
soup_plain_text(soup: _HtmlSoup) -> str
```

### Function `soup_title_text`

```python
soup_title_text(soup: _HtmlSoup) -> str
```

### Function `toc_entry_to_json`

```python
toc_entry_to_json(level: int, title: str, page: int) -> JsonDict
```

Normalize a TOC tuple into ingestion JSON.

### Function `trafilatura_extract`

```python
trafilatura_extract(html: str) -> str
```

Extract main text with trafilatura when installed.

### Function `try_activate_pymupdf_layout`

```python
try_activate_pymupdf_layout() -> None
```

Activate pymupdf.layout when present (optional quality improvement).

### Function `urlopen_response`

```python
urlopen_response(req: object, *, timeout: float) -> _HttpResponse
```

``urllib.request.urlopen`` with a typed response surface.

## `contextunity.brain.ingestion.rag.settings`

Path: `services/brain/src/contextunity/brain/ingestion/rag/settings.py`

Typed ingestion configuration (Pydantic).

### Class `BookSection`

```python
class BookSection
```

Represent and manage Book Section logic within the system.

### Class `EnrichmentSection`

```python
class EnrichmentSection
```

Represent and manage Enrichment Section logic within the system.

### Class `GraphSection`

```python
class GraphSection
```

Represent and manage Graph Section logic within the system.

### Class `IngestionSection`

```python
class IngestionSection
```

Represent and manage Ingestion Section logic within the system.

### Class `KeyphrasesSection`

```python
class KeyphrasesSection
```

Represent and manage Keyphrases Section logic within the system.

### Class `LocalSection`

```python
class LocalSection
```

Represent and manage Local Section logic within the system.

### Class `ModelsSection`

```python
class ModelsSection
```

Represent and manage Models Section logic within the system.

### Class `NerSection`

```python
class NerSection
```

Represent and manage Ner Section logic within the system.

### Class `PathsSection`

```python
class PathsSection
```

Represent and manage Paths Section logic within the system.

### Class `PersonaSection`

```python
class PersonaSection
```

Represent and manage Persona Section logic within the system.

### Class `PluginDir`

```python
class PluginDir
```

Represent and manage Plugin Dir logic within the system.

### Class `PluginsSection`

```python
class PluginsSection
```

Represent and manage Plugins Section logic within the system.

### Class `QASection`

```python
class QASection
```

Represent and manage Q A Section logic within the system.

### Class `RagIngestionConfig`

```python
class RagIngestionConfig
```

Configuration settings for RagIngestionConfig.

### Class `TaxonomySection`

```python
class TaxonomySection
```

Represent and manage Taxonomy Section logic within the system.

### Class `UploadGCloudSection`

```python
class UploadGCloudSection
```

Represent and manage Upload G Cloud Section logic within the system.

### Class `UploadPostgresSection`

```python
class UploadPostgresSection
```

Represent and manage Upload Postgres Section logic within the system.

### Class `UploadSection`

```python
class UploadSection
```

Represent and manage Upload Section logic within the system.

### Class `ValidationSection`

```python
class ValidationSection
```

Represent and manage Validation Section logic within the system.

### Class `VideoSection`

```python
class VideoSection
```

Represent and manage Video Section logic within the system.

### Class `WebSection`

```python
class WebSection
```

Represent and manage Web Section logic within the system.

## `contextunity.brain.ingestion.rag.settings.RagIngestionConfig`

Path: `services/brain/src/contextunity/brain/ingestion/rag/settings.py`

### Function `assets_paths`

```python
assets_paths() -> dict[str, Path]
```

Assets paths.

## `contextunity.brain.ingestion.rag.stages`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/__init__.py`

Ingestion staged pipeline.

## `contextunity.brain.ingestion.rag.stages.cognee_kg`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/cognee_kg.py`

Stage: Cognee KG extraction (nodes + edges JSONL).

### Function `extract_cognee_kg`

```python
extract_cognee_kg(*, config: RagIngestionConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Extract cognee kg.

## `contextunity.brain.ingestion.rag.stages.deploy`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/deploy.py`

Stage 6: JSONL -> Cloud -> Search Index.

### Function `deploy_jsonl_files`

```python
deploy_jsonl_files(*, jsonl_paths_by_type: dict[str, str], config: RagIngestionConfig, wait: bool) -> dict[str, UploadResult]
```

Deploy JSONL files using configured upload provider.

## `contextunity.brain.ingestion.rag.stages.enrich`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/enrich.py`

Enrichment stage: add NER + keyphrases metadata to CleanText.

### Function `enrich_clean_text`

```python
enrich_clean_text(*, config: RagIngestionConfig, core_cfg: BrainConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Enrich clean text.

## `contextunity.brain.ingestion.rag.stages.export`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/export.py`

Stage 5: ShadowRecords -> per-type Vertex import JSONL.

### Function `export_jsonl_per_type`

```python
export_jsonl_per_type(*, config: RagIngestionConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Export jsonl per type.

## `contextunity.brain.ingestion.rag.stages.load_postgres_kg`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/load_postgres_kg.py`

Stage: Load cells/cell_edges/cell_aliases into Postgres.

### Function `load_postgres_kg`

```python
load_postgres_kg(*, config: RagIngestionConfig) -> dict[str, str]
```

Load postgres kg.

## `contextunity.brain.ingestion.rag.stages.persona`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/persona.py`

Stage 1b: CleanText -> persona.txt (optional).

### Function `build_persona`

```python
build_persona(*, config: RagIngestionConfig, core_cfg: BrainConfig) -> Path | None
```

Build persona.

## `contextunity.brain.ingestion.rag.stages.preprocess`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/preprocess.py`

Stage 1: Raw -> CleanText (persisted per source type).

### Function `preprocess_to_clean_text`

```python
preprocess_to_clean_text(*, core_cfg: BrainConfig, config: RagIngestionConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, Path]
```

Preprocess raw sources into clean_text JSONL per type.

## `contextunity.brain.ingestion.rag.stages.report`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/report.py`

Stage: Build ingestion report (taxonomy/graph/shadow/export stats).

### Function `build_ingestion_report`

```python
build_ingestion_report(*, config: RagIngestionConfig, types: list[str] | None = None) -> Path
```

Build a single JSON report summarizing ingestion artifacts.

## `contextunity.brain.ingestion.rag.stages.store`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/store.py`

Persistence helpers for staged ingestion artifacts (JSONL).

### Function `read_raw_data_jsonl`

```python
read_raw_data_jsonl(path: Path) -> list[RawData]
```

Read raw data jsonl.

### Function `read_shadow_records_jsonl`

```python
read_shadow_records_jsonl(path: Path) -> list[ShadowRecord]
```

Read shadow records jsonl.

### Function `write_raw_data_jsonl`

```python
write_raw_data_jsonl(items: list[RawData], path: Path, *, overwrite: bool = True) -> int
```

Write raw data jsonl.

### Function `write_shadow_records_jsonl`

```python
write_shadow_records_jsonl(records: list[ShadowRecord], path: Path, *, overwrite: bool = True) -> int
```

Write shadow records jsonl.

## `contextunity.brain.ingestion.rag.upload_providers`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/__init__.py`

Upload providers for ingestion pipeline.

### Function `get_provider`

```python
get_provider(config: RagIngestionConfig) -> UploadProvider
```

Get upload provider instance based on config.

## `contextunity.brain.ingestion.rag.upload_providers.base`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/base.py`

Abstract base class for upload providers.

### Class `UploadProvider`

```python
class UploadProvider
```

Abstract base class for upload providers.

### Class `UploadResult`

```python
class UploadResult
```

Result of an upload operation.

## `contextunity.brain.ingestion.rag.upload_providers.base.UploadProvider`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/base.py`

### Function `get_config_summary`

```python
get_config_summary() -> dict[str, str]
```

Get summary of current configuration for logging.

### Function `upload_and_index`

```python
upload_and_index(local_path: Path, *, wait: bool = False) -> UploadResult
```

Upload file and trigger indexing.

## `contextunity.brain.ingestion.rag.upload_providers.gcloud`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/gcloud.py`

Google Cloud upload provider: GCS + Vertex AI Search.

### Class `GCloudUploadProvider`

```python
class GCloudUploadProvider
```

Upload provider for Google Cloud (GCS + Vertex AI Search).

## `contextunity.brain.ingestion.rag.upload_providers.gcloud.GCloudUploadProvider`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/gcloud.py`

### Function `get_config_summary`

```python
get_config_summary() -> dict[str, str]
```

Get summary of current configuration for logging.

### Function `upload_and_index`

```python
upload_and_index(local_path: Path, *, wait: bool = False) -> UploadResult
```

Upload JSONL to GCS and trigger Vertex AI Search import.

## `contextunity.brain.ingestion.rag.upload_providers.postgres`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/postgres.py`

Postgres upload provider: load JSONL into pgvector store.

### Class `PostgresUploadProvider`

```python
class PostgresUploadProvider
```

Represent and manage Postgres Upload Provider logic within the system.

## `contextunity.brain.ingestion.rag.upload_providers.postgres.PostgresUploadProvider`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/postgres.py`

### Function `get_config_summary`

```python
get_config_summary() -> dict[str, str]
```

Retrieve the config summary information.

### Function `upload_and_index`

```python
upload_and_index(local_path: Path, *, wait: bool = False) -> UploadResult
```

Upload and index.

## `contextunity.brain.ingestion.rag.utils`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/__init__.py`

Ingestion utility modules.

## `contextunity.brain.ingestion.rag.utils.keywords`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/keywords.py`

Keyword taxonomy utilities.

### Function `get_taxonomy_keywords`

```python
get_taxonomy_keywords(taxonomy: JsonDict | None) -> list[str]
```

Retrieve the taxonomy keywords information.

### Function `load_keyword_taxonomy`

```python
load_keyword_taxonomy(path: Path | None = None) -> JsonDict | None
```

Load keyword taxonomy.

## `contextunity.brain.ingestion.rag.utils.llm`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/llm.py`

LLM utilities for ingestion (no env access, no side effects).

### Function `llm_generate`

```python
llm_generate(*, core_cfg: BrainConfig, prompt: str, model: str, max_tokens: int = 16384, temperature: float = 0.1, max_retries: int = 5, parse_json: bool = True) -> dict[str, object] | list[object] | str
```

Generate using a chat model (synchronous wrapper).

### Function `llm_generate_async`

```python
llm_generate_async(*, core_cfg: BrainConfig, prompt: str, model: str, max_tokens: int = 16384, temperature: float = 0.1, max_retries: int = 5, parse_json: bool = True) -> dict[str, object] | list[object] | str
```

Async version of llm_generate(). Safe to call from within an event loop.

## `contextunity.brain.ingestion.rag.utils.records`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/records.py`

Record creation and JSONL utilities.

### Class `VertexImportContent`

```python
class VertexImportContent
```

Represent and manage Vertex Import Content logic within the system.

### Class `VertexImportRecord`

```python
class VertexImportRecord
```

Represent and manage Vertex Import Record logic within the system.

### Function `create_record`

```python
create_record(record_id: str, content: str, source_type: str, title: str, metadata: JsonValue = {}) -> VertexImportRecord
```

Create a JSONL record for Vertex AI Search.

### Function `format_timestamp`

```python
format_timestamp(seconds: float) -> str
```

Format timestamp.

### Function `generate_id`

```python
generate_id(parts: str = ()) -> str
```

Generate a stable MD5 hash ID from string parts.

### Function `slugify`

```python
slugify(value: str, max_length: int = 50) -> str
```

Convert string to URL-safe slug.

### Function `write_jsonl`

```python
write_jsonl(records: Iterable[VertexImportRecord], destination: Path) -> int
```

Write jsonl.

## `contextunity.brain.payloads`

Path: `services/brain/src/contextunity/brain/payloads/__init__.py`

Brain-owned strict payload models outside Core-owned RPC contracts.

## `contextunity.brain.payloads.admin`

Path: `services/brain/src/contextunity/brain/payloads/admin.py`

Payloads for Brain administrative RPCs.

### Class `AdminGetAnalyticsSummaryPayload`

```python
class AdminGetAnalyticsSummaryPayload
```

Payload for AdminGetAnalyticsSummary admin RPC.

### Class `AdminGetCellsPayload`

```python
class AdminGetCellsPayload
```

Payload for AdminGetCells admin RPC.

### Class `AdminGetFilterOptionsPayload`

```python
class AdminGetFilterOptionsPayload
```

Payload for AdminGetFilterOptions admin RPC.

### Class `AdminGetMemoryLayerStatsPayload`

```python
class AdminGetMemoryLayerStatsPayload
```

Payload for AdminGetMemoryLayerStats admin RPC.

### Class `AdminGetSessionTracesPayload`

```python
class AdminGetSessionTracesPayload
```

Payload for AdminGetSessionTraces admin RPC.

### Class `AdminGetSystemAnalyticsPayload`

```python
class AdminGetSystemAnalyticsPayload
```

Payload for AdminGetSystemAnalytics admin RPC.

### Class `AdminGetTraceDetailsPayload`

```python
class AdminGetTraceDetailsPayload
```

Payload for AdminGetTraceDetails admin RPC.

### Class `AdminSearchTracesPayload`

```python
class AdminSearchTracesPayload
```

Payload for AdminSearchTraces admin RPC.

### Class `ListTenantsPayload`

```python
class ListTenantsPayload
```

Payload for ListTenants admin RPC.

## `contextunity.brain.payloads.embedding`

Path: `services/brain/src/contextunity/brain/payloads/embedding.py`

Payloads for Brain cell embedding operations.

### Class `ClaimCellEmbeddingJobsPayload`

```python
class ClaimCellEmbeddingJobsPayload
```

Request for a bounded tenant-scoped embedding lease batch.

### Class `EmbedClaimedCellPayload`

```python
class EmbedClaimedCellPayload
```

Request to process one leased embedding job inside Brain.

### Class `EnqueueCellEmbeddingPayload`

```python
class EnqueueCellEmbeddingPayload
```

Request to durably enqueue one stored cell for embedding.

### Class `FailCellEmbeddingJobPayload`

```python
class FailCellEmbeddingJobPayload
```

Request to mark one leased job as terminally failed.

### Class `GetCellEmbeddingStatusPayload`

```python
class GetCellEmbeddingStatusPayload
```

Request for status of one cell/profile idempotency key.

### Class `GetEmbeddingCapabilityPayload`

```python
class GetEmbeddingCapabilityPayload
```

Tenant-scoped request for embedding runtime readiness.

## `contextunity.brain.payloads.knowledge`

Path: `services/brain/src/contextunity/brain/payloads/knowledge.py`

Payloads for Brain knowledge and canonical cell operations.

### Class `CreateKGRelationPayload`

```python
class CreateKGRelationPayload
```

Payload for CreateKGRelation RPC.

### Class `DeleteDocumentationCellsPayload`

```python
class DeleteDocumentationCellsPayload
```

Payload for atomic, exact documentation-cell deletion.

### Class `DocumentationDeleteTarget`

```python
class DocumentationDeleteTarget
```

One exact documentation cell/version target for atomic deletion.

### Class `GetCellPayload`

```python
class GetCellPayload
```

Payload for GetCell RPC.

### Class `GraphSearchPayload`

```python
class GraphSearchPayload
```

Payload for GraphSearch RPC.

### Class `IngestDocumentPayload`

```python
class IngestDocumentPayload
```

Closed document-ingestion request preserving enrichment semantics.

### Class `QueryCellsPayload`

```python
class QueryCellsPayload
```

Payload for QueryCells RPC.

### Class `UpsertCellPayload`

```python
class UpsertCellPayload
```

Payload for UpsertCell RPC (canonical over cells table).

## `contextunity.brain.payloads.memory`

Path: `services/brain/src/contextunity/brain/payloads/memory.py`

Payloads for Brain memory, execution traces, and blackboard operations.

### Class `AppendConversationRecordPayload`

```python
class AppendConversationRecordPayload
```

Closed canonical record accepted by ``AppendConversationRecord``.

### Class `ApplyConversationRetentionPayload`

```python
class ApplyConversationRetentionPayload
```

Fail-closed owner retention request with explicit policy evidence.

### Class `ApplyExecutionTraceRetentionPayload`

```python
class ApplyExecutionTraceRetentionPayload
```

Tenant-scoped age policy for terminal Execution Trace retention.

### Class `ArchiveExecutionTraceArtifactPayload`

```python
class ArchiveExecutionTraceArtifactPayload
```

Move one finalized hot artifact to its C0-selected cold profile by CAS.

### Class `BrainReadEvidencePayload`

```python
class BrainReadEvidencePayload
```

Closed raw-content-free Brain-read control outcome.

### Class `ChronosDecisionPayload`

```python
class ChronosDecisionPayload
```

Closed in-GraphRun RouterChronos decision.

### Class `FinalVerdictPayload`

```python
class FinalVerdictPayload
```

Brain-validated terminal decision; contains no Q mutation instruction.

### Class `FinalizeExecutionTraceArtifactPayload`

```python
class FinalizeExecutionTraceArtifactPayload
```

Terminal visible response used to finalize one reservation by CAS.

### Class `GetConversationHistoryStatsPayload`

```python
class GetConversationHistoryStatsPayload
```

Tenant-scoped bounded Conversation History statistics request.

### Class `GetExecutionTraceArtifactPayload`

```python
class GetExecutionTraceArtifactPayload
```

Exact tenant/project-scoped protected artifact read.

### Class `GetTracesPayload`

```python
class GetTracesPayload
```

Payload for GetTraces RPC.

### Class `GraphCycleEvidencePayload`

```python
class GraphCycleEvidencePayload
```

One graph-cycle identity, distinct from node-attempt evidence.

### Class `LogTracePayload`

```python
class LogTracePayload
```

Payload for LogTrace RPC.

### Class `MatchDuckDBPayload`

```python
class MatchDuckDBPayload
```

Payload for MatchDuckDB RPC (HTTPS, SigV4-presigned object URLs only).

### Class `PromptEvidencePayload`

```python
class PromptEvidencePayload
```

Bounded preview or exact registered-prompt reference.

### Class `PruneExpiredBlackboardPayload`

```python
class PruneExpiredBlackboardPayload
```

Payload for PruneExpiredBlackboard RPC.

### Class `PurgeExecutionTraceArtifactPayload`

```python
class PurgeExecutionTraceArtifactPayload
```

CAS purge request; lifecycle legal hold remains C0-owned.

### Class `QueryConversationHistoryPayload`

```python
class QueryConversationHistoryPayload
```

One bounded query contract with a closed projection selector.

### Class `ReadBlackboardPayload`

```python
class ReadBlackboardPayload
```

Payload for ReadBlackboard RPC.

### Class `ReserveExecutionTraceArtifactPayload`

```python
class ReserveExecutionTraceArtifactPayload
```

Request reservation protected before provider egress.

### Class `RestoreExecutionTraceArtifactPayload`

```python
class RestoreExecutionTraceArtifactPayload
```

Restore one archived artifact to hot ciphertext storage by CAS.

### Class `TerminalExecutionTracePayload`

```python
class TerminalExecutionTracePayload
```

Closed terminal snapshot accepted by Brain durable finalization.

### Class `ToolEffectReceiptPayload`

```python
class ToolEffectReceiptPayload
```

Closed terminal projection of one Router-owned tool effect receipt.

### Class `TraceControlEvidencePayload`

```python
class TraceControlEvidencePayload
```

Bounded raw-content-free control evidence persisted with one Trace.

### Class `TraceReplanRequestPayload`

```python
class TraceReplanRequestPayload
```

Terminal bounded Phase-4 evidence for a future replanning authority.

### Class `TraceStepPayload`

```python
class TraceStepPayload
```

Closed ordered execution step without request/result content.

### Class `TraceUsagePayload`

```python
class TraceUsagePayload
```

Router-normalized token and cost accounting.

### Class `WriteBlackboardPayload`

```python
class WriteBlackboardPayload
```

Payload for WriteBlackboard RPC.

### Function `validate_guidance_step_placement`

```python
validate_guidance_step_placement(steps: Sequence[TraceStepPayload]) -> None
```

Reject guidance outside logical model attempts in a v3 Trace.

## `contextunity.brain.payloads.memory.FinalizeExecutionTraceArtifactPayload`

Path: `services/brain/src/contextunity/brain/payloads/memory.py`

### Function `validate_response`

```python
validate_response() -> FinalizeExecutionTraceArtifactPayload
```

## `contextunity.brain.payloads.memory.ReserveExecutionTraceArtifactPayload`

Path: `services/brain/src/contextunity/brain/payloads/memory.py`

### Function `validate_request_order`

```python
validate_request_order() -> ReserveExecutionTraceArtifactPayload
```

## `contextunity.brain.payloads.memory.TraceReplanRequestPayload`

Path: `services/brain/src/contextunity/brain/payloads/memory.py`

### Function `validate_replan_shape`

```python
validate_replan_shape() -> TraceReplanRequestPayload
```

## `contextunity.brain.payloads.memory.TraceStepPayload`

Path: `services/brain/src/contextunity/brain/payloads/memory.py`

### Function `validate_evidence_ref_kinds`

```python
validate_evidence_ref_kinds(cls, refs: list[CanonicalEvidenceRef]) -> list[CanonicalEvidenceRef]
```

### Function `validate_guidance_kind`

```python
validate_guidance_kind() -> TraceStepPayload
```

Reject model-policy evidence on node or tool attempts.

## `contextunity.brain.payloads.memory.TraceUsagePayload`

Path: `services/brain/src/contextunity/brain/payloads/memory.py`

### Function `normalize_provider_detail_wire`

```python
normalize_provider_detail_wire(cls, value: object) -> object
```

Narrow canonical decimal uint64 strings after ContextUnit transport.

### Function `validate_provider_details`

```python
validate_provider_details() -> TraceUsagePayload
```

## `contextunity.brain.payloads.outcomes`

Path: `services/brain/src/contextunity/brain/payloads/outcomes.py`

Closed delayed-outcome contracts owned by ContextBrain.

### Class `OutcomeObservationPayload`

```python
class OutcomeObservationPayload
```

Immutable fact submitted by an independently authorized reviewer.

### Class `ReportOutcomeObservationPayload`

```python
class ReportOutcomeObservationPayload
```

## `contextunity.brain.payloads.synapses`

Path: `services/brain/src/contextunity/brain/payloads/synapses.py`

Payloads for canonical BrainSynapse operations.

### Class `QuerySynapsesPayload`

```python
class QuerySynapsesPayload
```

Payload for QuerySynapses RPC — canonical BrainSynapse query contract.

### Class `RecordSynapsePayload`

```python
class RecordSynapsePayload
```

Payload for RecordSynapse RPC — canonical BrainSynapse write contract.

### Class `UpdateSynapseQPayload`

```python
class UpdateSynapseQPayload
```

Payload for UpdateSynapseQ RPC — canonical BrainSynapse Q-update contract.

## `contextunity.brain.payloads.udb`

Path: `services/brain/src/contextunity/brain/payloads/udb.py`

Closed ContextUnit payloads for UniversalDebugBus RPCs.

### Class `GetDebugCasePayload`

```python
class GetDebugCasePayload
```

A tenant request is validated against the verified caller token.

### Class `QueryDebugCasesPayload`

```python
class QueryDebugCasesPayload
```

### Class `ReopenDebugCasePayload`

```python
class ReopenDebugCasePayload
```

### Class `ReportFaultOccurrencePayload`

```python
class ReportFaultOccurrencePayload
```

### Class `ReportMitigationAttemptPayload`

```python
class ReportMitigationAttemptPayload
```

### Class `ReportRecoveryEvidencePayload`

```python
class ReportRecoveryEvidencePayload
```

### Class `ResolveDebugCasePayload`

```python
class ResolveDebugCasePayload
```

## `contextunity.brain.reward_constants`

Path: `services/brain/src/contextunity/brain/reward_constants.py`

Reward constants for Experience Memory Q-value updates.

### Function `apply_delta`

```python
apply_delta(q_old: float, delta: float) -> float
```

Apply a reward/penalty delta with learning rate, clamped to [0, 1].

### Function `clamp_q`

```python
clamp_q(value: float) -> float
```

Clamp Q-value to valid [0.0, 1.0] range.

### Function `q_composite`

```python
q_composite(q_action: float, q_hypothesis: float, q_relevance: float) -> float
```

Canonical BrainSynapse composite-Q formula.

## `contextunity.brain.reward_policy`

Path: `services/brain/src/contextunity/brain/reward_policy.py`

Reward-signal application policy for BrainSynapse Q-values.

### Function `apply_node_execution_reward`

```python
apply_node_execution_reward(*, node_role: str, current_q: dict[str, float], success: bool, include_terminal_relevance: bool = False) -> dict[str, float]
```

Compute the new absolute Q-value(s) for a ``node_execution`` reward.

### Function `apply_pipeline_outcome_reward`

```python
apply_pipeline_outcome_reward(*, current_q: dict[str, float], success: bool, include_relevance: bool = False) -> dict[str, float]
```

Compute the new absolute Q-value(s) for a ``pipeline_outcome`` reward.

### Function `apply_session_outcome_reward`

```python
apply_session_outcome_reward(*, node_role: str, current_q: dict[str, float], success: bool, distance_from_terminal: int = 0, include_terminal_relevance: bool = False) -> dict[str, float]
```

Compute the new absolute Q-value(s) for a ``session_outcome`` reward.

### Function `explicit_review_absolute_q`

```python
explicit_review_absolute_q(verdict: Literal['verified', 'rejected']) -> float
```

Reward source 3: explicit human/admin review.

### Function `is_already_processed`

```python
is_already_processed(metadata: JsonDict, idempotency_key: str | None) -> bool
```

Whether this review_id/event_id was already applied to this Synapse.

### Function `is_trainable_tenant`

```python
is_trainable_tenant(tenant_id: str) -> bool
```

Whether Synapses under this tenant may feed automatic reward updates.

### Function `mark_processed`

```python
mark_processed(metadata: JsonDict, idempotency_key: str | None) -> JsonDict
```

Return a copy of ``metadata`` with ``idempotency_key`` recorded as applied.

### Function `node_execution_delta`

```python
node_execution_delta(*, success: bool) -> float
```

Reward source 1: per-node execution outcome.

### Function `pipeline_outcome_delta`

```python
pipeline_outcome_delta(*, success: bool) -> float
```

Reward source 4: full-trajectory outcome (terminal node only).

### Function `q_targets_for_role`

```python
q_targets_for_role(node_role: str, *, include_terminal_relevance: bool = False) -> tuple[str, ...]
```

Which Q dimension(s) an automatic reward update may touch for this role.

### Function `session_outcome_delta`

```python
session_outcome_delta(*, node_role: str, success: bool, distance_from_terminal: int = 0) -> float
```

Reward source 2: session-level outcome, positionally discounted.

## `contextunity.brain.search_cells`

Path: `services/brain/src/contextunity/brain/search_cells.py`

Brain-private authority and use case for canonical SearchCells.

### Class `AuthorizedSearchScope`

```python
class AuthorizedSearchScope
```

Private storage capability produced only by the Brain authorizer.

### Class `BrainSearchCellsEmbedder`

```python
class BrainSearchCellsEmbedder
```

Adapt the configured embedder while preserving backend capability behavior.

### Class `BrainSearchCellsStore`

```python
class BrainSearchCellsStore
```

Adapt the existing backend implementations to the closed storage port.

### Class `InvalidSearchRequest`

```python
class InvalidSearchRequest
```

Raised when a valid public shape exceeds Brain policy bounds.

### Class `QueryEmbedder`

```python
class QueryEmbedder
```

Minimal configured embedder capability used by SearchCells.

### Class `SearchCellsAuthority`

```python
class SearchCellsAuthority
```

Verified identity and permissions bound to one selected tenant.

### Class `SearchCellsAuthorizer`

```python
class SearchCellsAuthorizer
```

Resolve public scope plus verified identity into one storage capability.

### Class `SearchCellsBulkhead`

```python
class SearchCellsBulkhead
```

Minimal tenant-scoped read bulkhead port.

### Class `SearchCellsEmbedder`

```python
class SearchCellsEmbedder
```

Minimal embedding port for canonical retrieval.

### Class `SearchCellsPolicySettings`

```python
class SearchCellsPolicySettings
```

Immutable resolved policy inputs for one use-case instance.

### Class `SearchCellsStorageQuery`

```python
class SearchCellsStorageQuery
```

Closed non-authority query values accepted by the storage port.

### Class `SearchCellsStore`

```python
class SearchCellsStore
```

Closed Brain storage port requiring an authorized scope capability.

### Class `SearchCellsUseCase`

```python
class SearchCellsUseCase
```

Single Brain-owned canonical SearchCells application use case.

### Class `SearchPermissionDenied`

```python
class SearchPermissionDenied
```

Raised when verified authority does not cover the selected search.

### Class `VectorBackendCapability`

```python
class VectorBackendCapability
```

Minimal storage capability needed by the embedding adapter.

### Function `build_search_cells_use_case`

```python
build_search_cells_use_case(*, storage: BrainStorageProtocol, embedder: Embedder, bulkhead: SearchCellsBulkhead, config: BrainConfig) -> 'SearchCellsUseCase'
```

Build the sole use case from resolved immutable service dependencies.

### Function `project_cell_kind`

```python
project_cell_kind(value: object) -> CellKind
```

Validate persisted kind at the shared Brain read-projection seam.

### Function `project_cell_source_type`

```python
project_cell_source_type(value: object) -> SourceType
```

Require a canonical persisted source type at the public boundary.

### Function `project_cell_visibility`

```python
project_cell_visibility(value: object) -> CellVisibility
```

Validate persisted visibility at the shared Brain read-projection seam.

## `contextunity.brain.search_cells.BrainSearchCellsEmbedder`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `embed`

```python
embed(query_text: str) -> tuple[float, ...]
```

## `contextunity.brain.search_cells.BrainSearchCellsStore`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `search_cells`

```python
search_cells(*, query: SearchCellsStorageQuery, authorized_scope: AuthorizedSearchScope) -> tuple[SearchCell, ...]
```

## `contextunity.brain.search_cells.QueryEmbedder`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `embed_query_async`

```python
embed_query_async(text: str) -> list[float]
```

## `contextunity.brain.search_cells.SearchCellsAuthorizer`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `authorize_request`

```python
authorize_request(*, authority: SearchCellsAuthority, request: SearchCellsRequest, settings: SearchCellsPolicySettings) -> AuthorizedSearchScope
```

Authorize tenant, docs/test policy, and descendant depth without clamping.

## `contextunity.brain.search_cells.SearchCellsBulkhead`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `acquire`

```python
acquire(tenant_id: str) -> AbstractAsyncContextManager[None]
```

## `contextunity.brain.search_cells.SearchCellsEmbedder`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `embed`

```python
embed(query_text: str) -> tuple[float, ...]
```

## `contextunity.brain.search_cells.SearchCellsStore`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `search_cells`

```python
search_cells(*, query: SearchCellsStorageQuery, authorized_scope: AuthorizedSearchScope) -> tuple[SearchCell, ...]
```

## `contextunity.brain.search_cells.SearchCellsUseCase`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `execute`

```python
execute(authority: SearchCellsAuthority, request: SearchCellsRequest) -> SearchCellsResult
```

Authorize before gate and I/O, then return one strict aggregate.

## `contextunity.brain.search_cells.VectorBackendCapability`

Path: `services/brain/src/contextunity/brain/search_cells.py`

### Function `vector_backend_available`

```python
vector_backend_available() -> bool
```

## `contextunity.brain.service`

Path: `services/brain/src/contextunity/brain/service/__init__.py`

contextunity.brain gRPC Service - ContextUnit Protocol.

## `contextunity.brain.service.brain_service`

Path: `services/brain/src/contextunity/brain/service/brain_service.py`

BrainService - unified gRPC service using ContextUnit protocol.

### Class `BrainService`

```python
class BrainService
```

Unified implementation of the Brain gRPC service using ContextUnit.

## `contextunity.brain.service.embeddings`

Path: `services/brain/src/contextunity/brain/service/embeddings/__init__.py`

Brain-owned embedding provider adapters and their strict factory.

## `contextunity.brain.service.embeddings.cache`

Path: `services/brain/src/contextunity/brain/service/embeddings/cache.py`

Two-tier cache for provider-generated embedding vectors.

### Class `EmbeddingCache`

```python
class EmbeddingCache
```

Redis cache with an in-process fallback for a single Brain instance.

### Function `get_embedding_cache`

```python
get_embedding_cache(redis_url: str | None = None) -> EmbeddingCache
```

Return the process-local cache initialized from Core Redis settings.

## `contextunity.brain.service.embeddings.cache.EmbeddingCache`

Path: `services/brain/src/contextunity/brain/service/embeddings/cache.py`

### Function `get`

```python
get(model_identity: str, text: str) -> list[float] | None
```

Read one cached vector, falling back to the local LRU-like map.

### Function `make_key`

```python
make_key(model_identity: str, text: str) -> str
```

Build a cache key that cannot mix different vector spaces.

### Function `put`

```python
put(model_identity: str, text: str, embedding: list[float]) -> None
```

Store one validated vector in both available cache tiers.

## `contextunity.brain.service.embeddings.contracts`

Path: `services/brain/src/contextunity/brain/service/embeddings/contracts.py`

Shared contracts and validation for Brain embedding providers.

### Class `Embedder`

```python
class Embedder
```

Generate vectors in one configured, deployment-wide vector space.

### Function `run_coroutine_sync`

```python
run_coroutine_sync(factory: Callable[{'cls': 'ExprList', 'elements': []}, Coroutine[object, object, _T]]) -> _T
```

Run an async provider call only outside an active event loop.

### Function `validate_embedding_vector`

```python
validate_embedding_vector(vector: list[float], *, config: EmbeddingProviderConfig) -> list[float]
```

Reject malformed vectors before they can reach vector storage.

## `contextunity.brain.service.embeddings.contracts.Embedder`

Path: `services/brain/src/contextunity/brain/service/embeddings/contracts.py`

### Function `embed`

```python
embed(text: str) -> list[float]
```

Synchronously return one validated vector for ``text``.

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

Return one validated document vector for ``text``.

### Function `embed_document_async`

```python
embed_document_async(text: str) -> list[float]
```

Return one validated retrieval-document vector for ``text``.

### Function `embed_query_async`

```python
embed_query_async(text: str) -> list[float]
```

Return one validated retrieval-query vector for ``text``.

## `contextunity.brain.service.embeddings.deterministic`

Path: `services/brain/src/contextunity/brain/service/embeddings/deterministic.py`

Test-only deterministic embedding provider.

### Class `DeterministicEmbedder`

```python
class DeterministicEmbedder
```

Generate stable non-semantic vectors for service-boundary tests only.

## `contextunity.brain.service.embeddings.deterministic.DeterministicEmbedder`

Path: `services/brain/src/contextunity/brain/service/embeddings/deterministic.py`

### Function `embed`

```python
embed(text: str) -> list[float]
```

Generate one stable vector without model or network dependencies.

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

Asynchronously expose the same deterministic provider contract.

### Function `embed_document_async`

```python
embed_document_async(text: str) -> list[float]
```

Expose the deterministic vector through the document role.

### Function `embed_query_async`

```python
embed_query_async(text: str) -> list[float]
```

Expose the deterministic vector through the query role.

## `contextunity.brain.service.embeddings.factory`

Path: `services/brain/src/contextunity/brain/service/embeddings/factory.py`

Provider selection for Brain-owned embedding generation.

### Function `get_embedder`

```python
get_embedder(config: BrainConfig | None = None) -> Embedder
```

Resolve exactly one explicitly configured embedding provider.

## `contextunity.brain.service.embeddings.http`

Path: `services/brain/src/contextunity/brain/service/embeddings/http.py`

Explicit HTTP embedding provider adapters.

### Class `HttpEmbedder`

```python
class HttpEmbedder
```

Provider adapter for explicitly configured OpenAI-compatible HTTP APIs.

## `contextunity.brain.service.embeddings.http.HttpEmbedder`

Path: `services/brain/src/contextunity/brain/service/embeddings/http.py`

### Function `embed`

```python
embed(text: str) -> list[float]
```

Synchronously generate one vector.

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

Generate and validate one vector through the configured endpoint.

### Function `embed_document_async`

```python
embed_document_async(text: str) -> list[float]
```

Delegate document roles to the explicitly configured remote model.

### Function `embed_query_async`

```python
embed_query_async(text: str) -> list[float]
```

Delegate query roles to the explicitly configured remote model.

## `contextunity.brain.service.embeddings.onnx`

Path: `services/brain/src/contextunity/brain/service/embeddings/onnx.py`

In-process ONNX Runtime adapter for the default local embedding profile.

### Class `OnnxEmbedder`

```python
class OnnxEmbedder
```

Lazy EmbeddingGemma ONNX provider with a fixed native 768-dimensional space.

### Function `prefetch_onnx_assets`

```python
prefetch_onnx_assets(config: EmbeddingProviderConfig) -> tuple[str, str]
```

Resolve the pinned graph, external weights, and tokenizer into one cache.

## `contextunity.brain.service.embeddings.onnx.OnnxEmbedder`

Path: `services/brain/src/contextunity/brain/service/embeddings/onnx.py`

### Function `embed`

```python
embed(text: str) -> list[float]
```

Synchronously generate one vector in the durable v1 space.

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

Generate one normalized embedding without changing the durable space.

### Function `embed_document_async`

```python
embed_document_async(text: str) -> list[float]
```

Keep document vectors compatible with existing durable v1 vectors.

### Function `embed_query_async`

```python
embed_query_async(text: str) -> list[float]
```

Keep query vectors compatible with existing durable v1 vectors.

## `contextunity.brain.service.embeddings.sentence_transformers`

Path: `services/brain/src/contextunity/brain/service/embeddings/sentence_transformers.py`

Optional SentenceTransformers embedding adapter.

### Class `SentenceTransformersEmbedder`

```python
class SentenceTransformersEmbedder
```

Optional local adapter that accepts only a native configured dimension.

## `contextunity.brain.service.embeddings.sentence_transformers.SentenceTransformersEmbedder`

Path: `services/brain/src/contextunity/brain/service/embeddings/sentence_transformers.py`

### Function `embed`

```python
embed(text: str) -> list[float]
```

Synchronously generate one vector.

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

Generate one vector and prove the selected model's native dimension.

### Function `embed_document_async`

```python
embed_document_async(text: str) -> list[float]
```

Delegate document roles to the selected SentenceTransformers model.

### Function `embed_query_async`

```python
embed_query_async(text: str) -> list[float]
```

Delegate query roles to the selected SentenceTransformers model.

## `contextunity.brain.service.handler_base`

Path: `services/brain/src/contextunity/brain/service/handler_base.py`

Typed attributes shared by Brain gRPC handler mixins.

### Class `BrainHandlerBase`

```python
class BrainHandlerBase
```

Initialized via ``super().__init__`` from ``BrainService`` (last mixin before servicer).

## `contextunity.brain.service.handlers`

Path: `services/brain/src/contextunity/brain/service/handlers/__init__.py`

Service handlers - modular mixins for gRPC methods.

## `contextunity.brain.service.handlers.admin`

Path: `services/brain/src/contextunity/brain/service/handlers/admin.py`

Admin handler mixin — cross-tenant observability RPCs (WS-8).

### Class `AdminHandlersMixin`

```python
class AdminHandlersMixin
```

Mixin for Brain Admin cross-tenant observability RPCs (WS-8).

## `contextunity.brain.service.handlers.admin.AdminHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/admin.py`

### Function `AdminGetAnalyticsSummary`

```python
AdminGetAnalyticsSummary(request, context)
```

Rich analytics summary with per-hour breakdown, token costs, tool usage.

### Function `AdminGetCells`

```python
AdminGetCells(request, context)
```

List cells with optional tenant/kind filter (cross-tenant).

### Function `AdminGetFilterOptions`

```python
AdminGetFilterOptions(request, context)
```

Distinct filter values from execution traces for admin UI dropdowns.

### Function `AdminGetMemoryLayerStats`

```python
AdminGetMemoryLayerStats(request, context)
```

Cross-tenant memory layer stats.

### Function `AdminGetSessionTraces`

```python
AdminGetSessionTraces(request, context)
```

Fetch all traces for a given session_id (cross-tenant, admin-only).

### Function `AdminGetSystemAnalytics`

```python
AdminGetSystemAnalytics(request, context)
```

Cross-tenant system analytics aggregates.

### Function `AdminGetTraceDetails`

```python
AdminGetTraceDetails(request, context)
```

Get full trace details by trace_id (cross-tenant, admin-only).

### Function `AdminSearchTraces`

```python
AdminSearchTraces(request, context)
```

Cross-tenant trace search using canonical storage-backed filters.

### Function `ListTenants`

```python
ListTenants(request, context)
```

List tenants the caller may administer.

## `contextunity.brain.service.handlers.blackboard`

Path: `services/brain/src/contextunity/brain/service/handlers/blackboard.py`

Blackboard handlers — Flat Memory Phase A.

### Class `BlackboardHandlersMixin`

```python
class BlackboardHandlersMixin
```

Mixin for blackboard read/write handlers.

## `contextunity.brain.service.handlers.blackboard.BlackboardHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/blackboard.py`

### Function `PruneExpiredBlackboard`

```python
PruneExpiredBlackboard(request, context)
```

Prune expired Blackboard records for one tenant.

### Function `ReadBlackboard`

```python
ReadBlackboard(request, context)
```

Read blackboard records by UUID(s) — strictly batched.

### Function `WriteBlackboard`

```python
WriteBlackboard(request, context)
```

Write data to the blackboard, return UUID reference.

## `contextunity.brain.service.handlers.cell_edges`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_edges.py`

Retained Phase 5 CellEdge traversal and relation handlers.

### Class `CellEdgeHandlersMixin`

```python
class CellEdgeHandlersMixin
```

Current graph surface retained until the Phase 5 CellEdge replacement.

## `contextunity.brain.service.handlers.cell_edges.CellEdgeHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_edges.py`

### Function `CreateKGRelation`

```python
CreateKGRelation(request, context)
```

Create one retained CellEdge relation under tenant authority.

### Function `GraphSearch`

```python
GraphSearch(request, context)
```

Traverse bounded current CellEdge rows from explicit entrypoints.

## `contextunity.brain.service.handlers.cell_search`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_search.py`

Canonical semantic and hybrid BrainCell search handler.

### Class `CellSearchHandlersMixin`

```python
class CellSearchHandlersMixin
```

Thin gRPC adapter for the single Brain-owned SearchCells use case.

## `contextunity.brain.service.handlers.cell_search.CellSearchHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_search.py`

### Function `SearchCells`

```python
SearchCells(request, context) -> AsyncIterator
```

Validate transport identity and encode one strict result stream.

## `contextunity.brain.service.handlers.cell_write`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_write.py`

Canonical BrainCell write, document-ingestion, and direct query handlers.

### Class `CellWriteHandlersMixin`

```python
class CellWriteHandlersMixin
```

Canonical BrainCell writes, document ingestion, and direct reads.

## `contextunity.brain.service.handlers.cell_write.CellWriteHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_write.py`

### Function `DeleteDocumentationCells`

```python
DeleteDocumentationCells(request, context)
```

Delete exact `_doc` cells only when every observed hash still matches.

### Function `GetCell`

```python
GetCell(request, context)
```

Get one canonical BrainCell by id.

### Function `IngestDocument`

```python
IngestDocument(request, context)
```

Run the explicit document enrichment and ingestion pipeline.

### Function `QueryCells`

```python
QueryCells(request, context) -> AsyncIterator
```

Query canonical BrainCells through bounded direct filters.

### Function `UpsertCell`

```python
UpsertCell(request, context)
```

Upsert one canonical BrainCell with content-hash idempotency.

## `contextunity.brain.service.handlers.commerce`

Path: `services/brain/src/contextunity/brain/service/handlers/commerce.py`

Commerce analytical matching handlers.

### Class `CommerceHandlersMixin`

```python
class CommerceHandlersMixin
```

Mixin for the legacy-independent DuckDB matching operation.

## `contextunity.brain.service.handlers.commerce.CommerceHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/commerce.py`

### Function `MatchDuckDB`

```python
MatchDuckDB(request, context)
```

Execute high-speed DuckDB string/fuzzy matching on Parquet files fetched from S3.

## `contextunity.brain.service.handlers.embedding`

Path: `services/brain/src/contextunity/brain/service/handlers/embedding.py`

Brain handlers for durable asynchronous cell embedding enrichment.

### Class `EmbeddingHandlersMixin`

```python
class EmbeddingHandlersMixin
```

gRPC handlers that keep provider calls and job state inside Brain.

## `contextunity.brain.service.handlers.embedding.EmbeddingHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/embedding.py`

### Function `ClaimCellEmbeddingJobs`

```python
ClaimCellEmbeddingJobs(request, context)
```

Lease reference-only jobs for a tenant-scoped Worker sweep.

### Function `EmbedClaimedCell`

```python
EmbedClaimedCell(request, context)
```

Generate and persist one vector for a valid lease.

### Function `EnqueueCellEmbedding`

```python
EnqueueCellEmbedding(request, context)
```

Durably enqueue a current cell hash without invoking a provider.

### Function `FailCellEmbeddingJob`

```python
FailCellEmbeddingJob(request, context)
```

Record one terminal failure after Worker retry exhaustion.

### Function `GetCellEmbeddingStatus`

```python
GetCellEmbeddingStatus(request, context)
```

Read truthful status and vector presence for one cell.

### Function `GetEmbeddingCapability`

```python
GetEmbeddingCapability(request, context)
```

Report gate and storage readiness without invoking the embedder.

## `contextunity.brain.service.handlers.memory`

Path: `services/brain/src/contextunity/brain/service/handlers/memory.py`

Brain-owned Conversation History and retention handlers.

### Class `MemoryHandlersMixin`

```python
class MemoryHandlersMixin
```

Canonical Conversation History handlers.

## `contextunity.brain.service.handlers.memory.MemoryHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/memory.py`

### Function `AppendConversationRecord`

```python
AppendConversationRecord(request, context)
```

Append one immutable tenant/user-scoped conversation record.

### Function `ApplyConversationRetention`

```python
ApplyConversationRetention(request, context)
```

Apply explicit owner retention with immutable evidence fields.

### Function `ApplyExecutionTraceRetention`

```python
ApplyExecutionTraceRetention(request, context)
```

Apply terminal Execution Trace retention without conversation selectors.

### Function `GetConversationHistoryStats`

```python
GetConversationHistoryStats(request, context)
```

Return content-free tenant statistics.

### Function `QueryConversationHistory`

```python
QueryConversationHistory(request, context) -> AsyncIterator
```

Return one bounded canonical history projection.

## `contextunity.brain.service.handlers.outcomes`

Path: `services/brain/src/contextunity/brain/service/handlers/outcomes.py`

Authenticated delayed OutcomeObservation ingestion and Brain-owned resolution.

### Class `OutcomeObservationHandlersMixin`

```python
class OutcomeObservationHandlersMixin
```

## `contextunity.brain.service.handlers.outcomes.OutcomeObservationHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/outcomes.py`

### Function `ReportOutcomeObservation`

```python
ReportOutcomeObservation(request, context)
```

## `contextunity.brain.service.handlers.synapses`

Path: `services/brain/src/contextunity/brain/service/handlers/synapses.py`

BrainSynapse handlers — Flat Memory Phase B.

### Class `SynapseHandlersMixin`

```python
class SynapseHandlersMixin
```

Mixin for BrainSynapse RPC handlers.

## `contextunity.brain.service.handlers.synapses.SynapseHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/synapses.py`

### Function `QuerySynapses`

```python
QuerySynapses(request, context) -> AsyncIterator
```

Query BrainSynapses, ranked by q_composite and bounded by limit.

### Function `RecordSynapse`

```python
RecordSynapse(request, context)
```

Record one BrainSynapse learning trace.

### Function `UpdateSynapseQ`

```python
UpdateSynapseQ(request, context)
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.brain.service.handlers.traces`

Path: `services/brain/src/contextunity/brain/service/handlers/traces.py`

Trace handlers - agent execution traces.

### Class `TraceHandlersMixin`

```python
class TraceHandlersMixin
```

Mixin for agent traces and their separately protected artifacts.

## `contextunity.brain.service.handlers.traces.TraceHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/traces.py`

### Function `ArchiveExecutionTraceArtifact`

```python
ArchiveExecutionTraceArtifact(request, context)
```

Offload one finalized artifact through Worker and commit cold state by CAS.

### Function `FinalizeExecutionTraceArtifact`

```python
FinalizeExecutionTraceArtifact(request, context)
```

Finalize one visible model response through protected CAS storage.

### Function `GetExecutionTraceArtifact`

```python
GetExecutionTraceArtifact(request, context)
```

Authorize, unprotect and return one bounded model-attempt detail.

### Function `GetTraces`

```python
GetTraces(request, context) -> AsyncIterator
```

Get agent traces with optional filters.

### Function `LogTrace`

```python
LogTrace(request, context)
```

Log an agent execution trace.

### Function `PurgeExecutionTraceArtifact`

```python
PurgeExecutionTraceArtifact(request, context)
```

Apply one C0 lifecycle-profile CAS purge and preserve a tombstone.

### Function `ReserveExecutionTraceArtifact`

```python
ReserveExecutionTraceArtifact(request, context)
```

Protect and reserve provider-bound request content before model egress.

### Function `RestoreExecutionTraceArtifact`

```python
RestoreExecutionTraceArtifact(request, context)
```

Restore one cold artifact through Worker with identity/digest CAS.

## `contextunity.brain.service.handlers.udb`

Path: `services/brain/src/contextunity/brain/service/handlers/udb.py`

UniversalDebugBus ContextUnit handlers over the Brain-local application port.

### Class `UdbHandlersMixin`

```python
class UdbHandlersMixin
```

Complete tenant-scoped UDB lifecycle and bounded query handlers.

## `contextunity.brain.service.handlers.udb.UdbHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/udb.py`

### Function `GetDebugCase`

```python
GetDebugCase(request, context)
```

### Function `QueryDebugCases`

```python
QueryDebugCases(request, context) -> AsyncIterator
```

### Function `QueryRecurringFaults`

```python
QueryRecurringFaults(request, context) -> AsyncIterator
```

### Function `ReopenDebugCase`

```python
ReopenDebugCase(request, context)
```

### Function `ReportFaultOccurrence`

```python
ReportFaultOccurrence(request, context)
```

### Function `ReportMitigationAttempt`

```python
ReportMitigationAttempt(request, context)
```

### Function `ReportRecoveryEvidence`

```python
ReportRecoveryEvidence(request, context)
```

### Function `ResolveDebugCase`

```python
ResolveDebugCase(request, context)
```

## `contextunity.brain.service.helpers`

Path: `services/brain/src/contextunity/brain/service/helpers.py`

Helper functions for gRPC service.

### Function `extract_token_from_context`

```python
extract_token_from_context(_context: object | None = None) -> ContextToken | None
```

Extract token from context.

### Function `resolve_tenant_id`

```python
resolve_tenant_id(token: ContextToken | None, payload_tenant_id: str | None = None) -> str
```

Derive the canonical tenant_id for this RPC.

### Function `validate_tenant_access`

```python
validate_tenant_access(token: ContextToken | None, tenant_id: str, _context, *, operation: Literal['read', 'write'] = 'read', record_kind: str | None = None) -> None
```

Validate the token grants access to the specified tenant.

### Function `validate_tenant_write_policy`

```python
validate_tenant_write_policy(token: ContextToken | None, tenant_id: str, _context, *, content: str | None = None, cell_kind: str | None = None, source_type: str | None = None, visibility: CellVisibility | str | None = None, record_kind: str = 'cell') -> None
```

Enforce reserved-tenant write rules after permission validation.

### Function `validate_token_for_read`

```python
validate_token_for_read(_unit: ContextUnit, token: ContextToken | None, _context, *, required_permission: str | None = None) -> None
```

Validate ContextToken for read operations.

### Function `validate_token_for_write`

```python
validate_token_for_write(_unit: ContextUnit, token: ContextToken | None, _context, *, required_permission: str | None = None) -> None
```

Validate ContextToken for write operations.

### Function `validate_user_access`

```python
validate_user_access(token: ContextToken | None, user_id: str | None, _context) -> None
```

Validate the token grants access to the specified user_id.

## `contextunity.brain.service.interceptors`

Path: `services/brain/src/contextunity/brain/service/interceptors.py`

gRPC interceptor for domain-specific permission enforcement.

### Class `BrainPermissionInterceptor`

```python
class BrainPermissionInterceptor
```

Brain-specific permission interceptor.

## `contextunity.brain.service.local`

Path: `services/brain/src/contextunity/brain/service/local.py`

Local factory for ContextBrain gracefully degraded execution.

### Class `LocalBrainServer`

```python
class LocalBrainServer
```

gRPC server wrapper with local Blackboard maintenance lifecycle.

### Function `create_local_brain`

```python
create_local_brain() -> LocalBrainServer
```

Create a gracefully degraded local Brain service.

### Function `validate_local_vector_support`

```python
validate_local_vector_support(*, enrichment_enabled: bool, provider: str, has_sqlite_vec: bool) -> None
```

Fail before local startup when enabled enrichment lacks its vector runtime.

## `contextunity.brain.service.local.LocalBrainServer`

Path: `services/brain/src/contextunity/brain/service/local.py`

### Function `start`

```python
start() -> None
```

### Function `stop`

```python
stop(grace: float | None = None) -> None
```

### Function `wait_for_termination`

```python
wait_for_termination(timeout: float | None = None) -> bool
```

## `contextunity.brain.service.nlp`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

NLP enrichment pipeline for document ingestion.

### Class `EnrichmentResult`

```python
class EnrichmentResult
```

Combined result of NLP enrichment.

### Class `Entity`

```python
class Entity
```

A named entity extracted from text.

### Class `EntityExtractor`

```python
class EntityExtractor
```

Named Entity Recognition using spaCy.

### Class `NLPEnricher`

```python
class NLPEnricher
```

Combined NLP enrichment: NER + topic extraction + zero-shot classification.

### Class `TopicExtractor`

```python
class TopicExtractor
```

Keyword/topic extraction using KeyBERT.

### Class `ZeroShotClassifier`

```python
class ZeroShotClassifier
```

Classify documents against predefined labels using embedding similarity.

## `contextunity.brain.service.nlp.EnrichmentResult`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `to_metadata`

```python
to_metadata() -> JsonDict
```

Convert to flat metadata dict for storage.

## `contextunity.brain.service.nlp.EntityExtractor`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `extract`

```python
extract(text: str, max_length: int = 100000) -> list[Entity]
```

Extract named entities from text.

## `contextunity.brain.service.nlp.NLPEnricher`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `enrich`

```python
enrich(text: str, top_n_topics: int = 5, classify: bool = True) -> EnrichmentResult
```

Run full NLP enrichment on text.

### Function `get_instance`

```python
get_instance(cls, language: str = 'en') -> NLPEnricher
```

Retrieve the instance information.

## `contextunity.brain.service.nlp.TopicExtractor`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `extract`

```python
extract(text: str, top_n: int = 5, ngram_range: tuple[int, int] = {'cls': 'ExprTuple', 'elements': ['1', '2'], 'implicit': False}, diversity: float = 0.5) -> list[str]
```

Extract topics/keywords from text.

## `contextunity.brain.service.nlp.ZeroShotClassifier`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `classify`

```python
classify(text: str, top_n: int = 3, threshold: float = 0.2) -> list[tuple[str, float]]
```

Classify text against predefined labels.

## `contextunity.brain.service.read_bulkhead`

Path: `services/brain/src/contextunity/brain/service/read_bulkhead.py`

Independent Brain-side bulkhead for canonical memory retrieval RPCs.

### Class `BrainReadBulkhead`

```python
class BrainReadBulkhead
```

### Function `get_brain_read_bulkhead`

```python
get_brain_read_bulkhead() -> BrainReadBulkhead
```

### Function `reset_brain_read_bulkhead`

```python
reset_brain_read_bulkhead() -> None
```

## `contextunity.brain.service.read_bulkhead.BrainReadBulkhead`

Path: `services/brain/src/contextunity/brain/service/read_bulkhead.py`

### Function `acquire`

```python
acquire(tenant_id: str) -> AsyncGenerator[None, None]
```

## `contextunity.brain.service.server`

Path: `services/brain/src/contextunity/brain/service/server.py`

Server entry point for gRPC service.

### Function `serve`

```python
serve()
```

Start the gRPC server.

## `contextunity.brain.service.trace_artifact_archive`

Path: `services/brain/src/contextunity/brain/service/trace_artifact_archive.py`

Brain-side app port for Worker-owned encrypted artifact cold offload.

### Class `TraceArtifactArchive`

```python
class TraceArtifactArchive
```

Cold-offload operations that never expose object locations to Brain callers.

### Class `WorkerTraceArtifactArchive`

```python
class WorkerTraceArtifactArchive
```

Production adapter over Worker encrypted-object lifecycle RPCs.

## `contextunity.brain.service.trace_artifact_archive.TraceArtifactArchive`

Path: `services/brain/src/contextunity/brain/service/trace_artifact_archive.py`

### Function `archive`

```python
archive(envelope: ProtectedExecutionTraceArtifactEnvelope, *, offload_profile_id: str, source_revision: int) -> ExecutionTraceArtifactArchiveReceipt
```

### Function `purge`

```python
purge(receipt: ExecutionTraceArtifactArchiveReceipt) -> None
```

### Function `restore`

```python
restore(receipt: ExecutionTraceArtifactArchiveReceipt) -> ProtectedExecutionTraceArtifactEnvelope
```

## `contextunity.brain.service.trace_artifact_archive.WorkerTraceArtifactArchive`

Path: `services/brain/src/contextunity/brain/service/trace_artifact_archive.py`

### Function `archive`

```python
archive(envelope: ProtectedExecutionTraceArtifactEnvelope, *, offload_profile_id: str, source_revision: int) -> ExecutionTraceArtifactArchiveReceipt
```

### Function `purge`

```python
purge(receipt: ExecutionTraceArtifactArchiveReceipt) -> None
```

### Function `restore`

```python
restore(receipt: ExecutionTraceArtifactArchiveReceipt) -> ProtectedExecutionTraceArtifactEnvelope
```

## `contextunity.brain.service.trace_artifact_protection`

Path: `services/brain/src/contextunity/brain/service/trace_artifact_protection.py`

Brain-side application port for Shield-owned Trace artifact protection.

### Class `SensitivePayloadProtector`

```python
class SensitivePayloadProtector
```

Protect/unprotect without exposing long-lived key material to Brain.

### Class `ShieldSensitivePayloadProtector`

```python
class ShieldSensitivePayloadProtector
```

Production adapter over Shield with a purpose-bound tenant token per call.

## `contextunity.brain.service.trace_artifact_protection.SensitivePayloadProtector`

Path: `services/brain/src/contextunity/brain/service/trace_artifact_protection.py`

### Function `protect`

```python
protect(request: ProtectExecutionTraceArtifactRequest) -> ProtectedExecutionTraceArtifactEnvelope
```

### Function `unprotect`

```python
unprotect(request: UnprotectExecutionTraceArtifactRequest) -> UnprotectedExecutionTraceArtifact
```

## `contextunity.brain.service.trace_artifact_protection.ShieldSensitivePayloadProtector`

Path: `services/brain/src/contextunity/brain/service/trace_artifact_protection.py`

### Function `protect`

```python
protect(request: ProtectExecutionTraceArtifactRequest) -> ProtectedExecutionTraceArtifactEnvelope
```

### Function `unprotect`

```python
unprotect(request: UnprotectExecutionTraceArtifactRequest) -> UnprotectedExecutionTraceArtifact
```

## `contextunity.brain.storage`

Path: `services/brain/src/contextunity/brain/storage/__init__.py`

Unified Storage Layer for contextunity.brain.

## `contextunity.brain.storage.admin_factory`

Path: `services/brain/src/contextunity/brain/storage/admin_factory.py`

Factory for backend-specific admin query implementations.

### Function `create_admin_ops`

```python
create_admin_ops(storage: object) -> AdminQueryProtocol
```

Return the admin query backend matching ``storage``.

## `contextunity.brain.storage.contracts`

Path: `services/brain/src/contextunity/brain/storage/contracts.py`

Canonical storage protocol for Brain backends.

### Class `BrainStorageProtocol`

```python
class BrainStorageProtocol
```

Minimum storage interface consumed by Brain gRPC handlers.

## `contextunity.brain.storage.duckdb_store`

Path: `services/brain/src/contextunity/brain/storage/duckdb_store.py`

Module providing Module docstring is missing capabilities.

### Class `DuckDBStore`

```python
class DuckDBStore
```

Analytical storage using DuckDB.

## `contextunity.brain.storage.duckdb_store.DuckDBStore`

Path: `services/brain/src/contextunity/brain/storage/duckdb_store.py`

### Function `close`

```python
close() -> None
```

Close.

### Function `import_parquet`

```python
import_parquet(table_name: str, file_path: str)
```

Import Parquet files for analysis.

### Function `query`

```python
query(sql: str) -> list[JsonDict]
```

Execute analytical query.

## `contextunity.brain.storage.embedding_jobs`

Path: `services/brain/src/contextunity/brain/storage/embedding_jobs.py`

Backend-neutral value objects for durable cell embedding work.

### Function `embedding_idempotency_key`

```python
embedding_idempotency_key(*, tenant_id: str, cell_id: str, content_hash: str, profile: str) -> str
```

Derive the server-owned idempotency boundary for one cell revision.

### Function `embedding_job_status_counts`

```python
embedding_job_status_counts(rows: Iterable[JsonDict]) -> JsonDict
```

Project backend aggregate rows onto the stable admin status shape.

### Function `embedding_metadata`

```python
embedding_metadata(*, profile: str, content_hash: str, attempt: int, status: EmbeddingJobStatus, error_code: str | None = None) -> JsonDict
```

Project content-free lifecycle state into the current BrainCell.

### Function `embedding_transition_result`

```python
embedding_transition_result(*, status: EmbeddingTransitionStatus, attempt: int, error_code: str, idempotent: bool = False) -> JsonDict
```

Return the backend-independent result for one leased-job transition.

### Function `first_row`

```python
first_row(rows: list[JsonDict]) -> JsonDict | None
```

Return the one expected row without leaking positional access to callers.

## `contextunity.brain.storage.gcs`

Path: `services/brain/src/contextunity/brain/storage/gcs.py`

GCS provider (storage sink) - placeholder.

### Class `GCSProvider`

```python
class GCSProvider
```

Represent and manage G C S Provider logic within the system.

## `contextunity.brain.storage.gcs.GCSProvider`

Path: `services/brain/src/contextunity/brain/storage/gcs.py`

### Function `sink`

```python
sink(envelope: ContextUnit, *, token: ContextToken) -> None
```

Sink.

### Function `write`

```python
write(data: ContextUnit, *, token: ContextToken) -> None
```

Write.

## `contextunity.brain.storage.portable`

Path: `services/brain/src/contextunity/brain/storage/portable/__init__.py`

Portable Archive public API.

## `contextunity.brain.storage.portable.importer`

Path: `services/brain/src/contextunity/brain/storage/portable/importer.py`

Portable Archive importer.

### Class `ImportReport`

```python
class ImportReport
```

### Class `ImportResult`

```python
class ImportResult
```

Accumulates import results and errors.

### Class `TraceImportStore`

```python
class TraceImportStore
```

Exact storage boundary needed by portable Trace import.

### Function `import_portable_archive`

```python
import_portable_archive(store: BrainStorageProtocol, archive_path: Path, *, tenant_map: dict[str, str] | None = None, dry_run: bool = True) -> ImportReport
```

Import a portable archive into a target store.

## `contextunity.brain.storage.portable.importer.ImportResult`

Path: `services/brain/src/contextunity/brain/storage/portable/importer.py`

### Function `fail`

```python
fail(rtype: str, rec_id: str, err: Exception) -> None
```

### Function `inc`

```python
inc(rtype: str) -> None
```

## `contextunity.brain.storage.portable.importer.TraceImportStore`

Path: `services/brain/src/contextunity/brain/storage/portable/importer.py`

### Function `finalize_execution_trace`

```python
finalize_execution_trace(*, terminal_trace: JsonDict) -> JsonDict
```

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[JsonDict] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

## `contextunity.brain.storage.portable.models`

Path: `services/brain/src/contextunity/brain/storage/portable/models.py`

Pydantic models for the current Portable Archive records.

### Class `BlackboardRecord`

```python
class BlackboardRecord
```

Represent and manage Blackboard Record logic within the system.

### Class `CellEdgeRecord`

```python
class CellEdgeRecord
```

Represent and manage CellEdge Record logic within the system.

### Class `CellRecord`

```python
class CellRecord
```

Canonical BrainCell archive record.

### Class `ConversationArchiveRecord`

```python
class ConversationArchiveRecord
```

Canonical Conversation History portable record.

### Class `EmbeddingRecord`

```python
class EmbeddingRecord
```

Represent and manage Embedding Record logic within the system.

### Class `OutcomeObservationArchiveRecord`

```python
class OutcomeObservationArchiveRecord
```

Immutable delayed outcome and its original Brain resolution receipt.

### Class `PortableManifest`

```python
class PortableManifest
```

Archive manifest — validated before any import.

### Class `SynapseRecord`

```python
class SynapseRecord
```

Represent and manage BrainSynapse archive records.

### Class `TraceRecord`

```python
class TraceRecord
```

Represent and manage Trace Record logic within the system.

### Function `parse_record`

```python
parse_record(line: str) -> BaseModel
```

Parse a JSONL line into the appropriate record model.

## `contextunity.brain.storage.portable.models.TraceRecord`

Path: `services/brain/src/contextunity/brain/storage/portable/models.py`

### Function `validate_closed_execution_trace_steps`

```python
validate_closed_execution_trace_steps() -> 'TraceRecord'
```

Canonicalize closed v3+ steps before a portable backend persists them.

## `contextunity.brain.storage.portable.reader`

Path: `services/brain/src/contextunity/brain/storage/portable/reader.py`

Portable Archive reader and validator.

### Class `BrainPortableArchiveReader`

```python
class BrainPortableArchiveReader
```

Reads and validates a portable archive.

## `contextunity.brain.storage.portable.reader.BrainPortableArchiveReader`

Path: `services/brain/src/contextunity/brain/storage/portable/reader.py`

### Function `iter_embeddings`

```python
iter_embeddings() -> dict[str, list[float]]
```

Load embeddings as ref → vector map.

### Function `iter_records`

```python
iter_records()
```

Yield parsed records from the archive.

### Function `validate`

```python
validate() -> list[str]
```

Dry-run validation. Returns list of errors (empty = valid).

## `contextunity.brain.storage.portable.sqlite_export`

Path: `services/brain/src/contextunity/brain/storage/portable/sqlite_export.py`

Shared SQLite portable export/import typing guards.

### Class `SqlitePortableExport`

```python
class SqlitePortableExport
```

SQLite store surface used for direct table export/import.

### Function `is_sqlite_export_store`

```python
is_sqlite_export_store(store: object) -> TypeGuard[SqlitePortableExport]
```

## `contextunity.brain.storage.portable.sqlite_export.SqlitePortableExport`

Path: `services/brain/src/contextunity/brain/storage/portable/sqlite_export.py`

### Function `get_sqlite_connection`

```python
get_sqlite_connection()
```

### Function `has_sqlite_vec`

```python
has_sqlite_vec() -> bool
```

## `contextunity.brain.storage.portable.writer`

Path: `services/brain/src/contextunity/brain/storage/portable/writer.py`

Portable Archive writer.

### Class `BrainPortableArchiveWriter`

```python
class BrainPortableArchiveWriter
```

Writes a portable archive from a storage backend.

## `contextunity.brain.storage.portable.writer.BrainPortableArchiveWriter`

Path: `services/brain/src/contextunity/brain/storage/portable/writer.py`

### Function `export`

```python
export(store: BrainStorageProtocol, tenant_ids: list[str]) -> PortableManifest
```

Export selected tenants from store to archive directory.

## `contextunity.brain.storage.postgres`

Path: `services/brain/src/contextunity/brain/storage/postgres/__init__.py`

PostgreSQL storage subpackage.

## `contextunity.brain.storage.postgres.kg_queries`

Path: `services/brain/src/contextunity/brain/storage/postgres/kg_queries.py`

Knowledge graph queries (Postgres).

### Function `fetch_kg_facts`

```python
fetch_kg_facts(*, conn: PgConnection, tenant_id: str, entrypoints: Iterable[str], allowed_relations: list[str] | None, max_depth: int, max_facts: int) -> list[tuple[str, str, str]]
```

Fetch kg facts.

### Function `graph_search`

```python
graph_search(*, conn: PgConnection, tenant_id: str, entrypoint_ids: list[str], allowed_relations: list[str] | None, max_hops: int, max_results: int = 200) -> GraphTraversalResult
```

Structural graph traversal returning nodes and edges.

## `contextunity.brain.storage.postgres.models`

Path: `services/brain/src/contextunity/brain/storage/postgres/models.py`

PostgreSQL storage models using Pydantic.

### Class `BrainStorageInterface`

```python
class BrainStorageInterface
```

Abstract interface for knowledge storage.

### Class `GraphEdge`

```python
class GraphEdge
```

An edge connecting nodes in the knowledge graph.

### Class `GraphNode`

```python
class GraphNode
```

A node in the knowledge graph.

### Class `GraphTraversalEdge`

```python
class GraphTraversalEdge
```

Edge projection returned by structural graph traversal.

### Class `GraphTraversalNode`

```python
class GraphTraversalNode
```

Node projection returned by structural graph traversal.

### Class `GraphTraversalResult`

```python
class GraphTraversalResult
```

Result of ``graph_search`` — nodes and traversed edges.

### Class `ScopePath`

```python
class ScopePath
```

Hierarchical memory scope using ltree-compatible path.

### Class `SearchResult`

```python
class SearchResult
```

Result from hybrid search.

## `contextunity.brain.storage.postgres.models.BrainStorageInterface`

Path: `services/brain/src/contextunity/brain/storage/postgres/models.py`

### Function `hybrid_search`

```python
hybrid_search(*, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Perform hybrid (semantic + keyword) search over the vector storage.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Insert or update LangGraph graph definitions.

## `contextunity.brain.storage.postgres.provider`

Path: `services/brain/src/contextunity/brain/storage/postgres/provider.py`

Postgres provider (storage + retrieval).

### Class `PostgresProvider`

```python
class PostgresProvider
```

Represent and manage Postgres Provider logic within the system.

## `contextunity.brain.storage.postgres.provider.PostgresProvider`

Path: `services/brain/src/contextunity/brain/storage/postgres/provider.py`

### Function `read`

```python
read(query: str, *, limit: int = 5, filters: JsonDict | None = None, token: ContextToken) -> list[ContextUnit]
```

Read/search from Postgres knowledge store.

### Function `sink`

```python
sink(envelope: ContextUnit, *, token: ContextToken) -> None
```

Sink.

### Function `write`

```python
write(data: ContextUnit, *, token: ContextToken) -> None
```

Write.

## `contextunity.brain.storage.postgres.schema`

Path: `services/brain/src/contextunity/brain/storage/postgres/schema.py`

Postgres schema DDL for knowledge store (pgvector + ltree).

### Function `build_column_backfill_sql`

```python
build_column_backfill_sql() -> Sequence[str]
```

Return ALTER TABLE statements that add columns missing from existing tables.

### Function `build_extension_sql`

```python
build_extension_sql() -> Sequence[str]
```

Return CREATE EXTENSION statements (require superuser).

### Function `build_preflight_rename_sql`

```python
build_preflight_rename_sql() -> Sequence[str]
```

Return the breaking preflight rename statements.

### Function `build_rls_sql`

```python
build_rls_sql() -> Sequence[str]
```

Return RLS policy statements for tenant isolation.

### Function `build_schema_sql`

```python
build_schema_sql(*, vector_dim: int) -> Sequence[str]
```

Build schema SQL statements.

## `contextunity.brain.storage.postgres.store`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/__init__.py`

PostgreSQL Knowledge Store module.

### Class `PostgresBrainStore`

```python
class PostgresBrainStore
```

PostgreSQL knowledge store with pgvector and ltree support.

## `contextunity.brain.storage.postgres.store.admin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/admin.py`

PostgreSQL admin observability queries for Brain Admin RPCs.

### Class `PostgresAdminOps`

```python
class PostgresAdminOps
```

Admin observability queries against the PostgreSQL Brain backend.

## `contextunity.brain.storage.postgres.store.admin.PostgresAdminOps`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/admin.py`

### Function `delete_documentation_cells`

```python
delete_documentation_cells(*, tenant_id: str, targets: Sequence[tuple[str, str]]) -> JsonDict
```

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None, kind: str | None, limit: int) -> list[JsonDict]
```

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None) -> JsonDict
```

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(*, tenant_id: str | None) -> JsonDict
```

### Function `get_session_traces`

```python
get_session_traces(*, session_id: str, tenant_id: str | None) -> list[JsonDict]
```

### Function `get_system_analytics`

```python
get_system_analytics(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

### Function `get_trace_tenant`

```python
get_trace_tenant(trace_id: str) -> str | None
```

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, offset: int = 0, user_id: str | None = None) -> list[JsonDict]
```

### Function `search_traces`

```python
search_traces(*, tenant_id: str | None, agent_id: str | None, status: str | None = None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

## `contextunity.brain.storage.postgres.store.base`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/base.py`

Base class with connection pool management and schema isolation.

### Class `PostgresStoreBase`

```python
class PostgresStoreBase
```

Base PostgreSQL store with connection pool and schema isolation.

## `contextunity.brain.storage.postgres.store.base.PostgresStoreBase`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/base.py`

### Function `close`

```python
close() -> None
```

Close the connection pool.

### Function `delete_documentation_cells`

```python
delete_documentation_cells(*, tenant_id: str, targets: Sequence[tuple[str, str]]) -> JsonDict
```

Atomically delete exact documentation chunks or preserve every chunk on conflict.

### Function `ensure_schema`

```python
ensure_schema(*, vector_dim: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_EMBEDDING_DIMENSION'}) -> None
```

Ensure database schema and tables exist.

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, offset: int = 0, user_id: str | None = None) -> list[JsonDict]
```

Query cells with filters (pg). Supports query_text via tsvector, metadata @> .

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AbstractAsyncContextManager[AsyncConnection[object]]
```

Async context manager: pool connection with RLS tenant context.

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

Upsert BrainCell with content_hash idempotency (pg).

### Function `vector_backend_available`

```python
vector_backend_available() -> bool
```

Postgres store startup provisions and requires the pgvector backend.

## `contextunity.brain.storage.postgres.store.blackboard`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/blackboard.py`

Blackboard storage operations — Flat Memory Phase A.

### Class `BlackboardStoreMixin`

```python
class BlackboardStoreMixin
```

Mixin that adds blackboard CRUD operations to the PostgresStore.

## `contextunity.brain.storage.postgres.store.blackboard.BlackboardStoreMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/blackboard.py`

### Function `prune_expired_blackboard`

```python
prune_expired_blackboard(*, tenant_id: str | None = None) -> int
```

Delete blackboard records whose TTL has expired.

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> list[JsonDict]
```

Read blackboard records by UUIDs — strictly batched.

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: JsonDict, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> JsonDict
```

Write a blackboard record, return its UUID.

## `contextunity.brain.storage.postgres.store.conversation_history`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/conversation_history.py`

Canonical Conversation History operations for PostgreSQL.

### Class `ConversationHistoryMixin`

```python
class ConversationHistoryMixin
```

PostgreSQL implementation of the Brain-owned history contract.

## `contextunity.brain.storage.postgres.store.conversation_history.ConversationHistoryMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/conversation_history.py`

### Function `append_conversation_record`

```python
append_conversation_record(*, record_id: UUID, tenant_id: str, user_id: str, session_id: str | None, role: ConversationRole, kind: ConversationKind, content: str, content_hash: str, source_hash: str, graph_run_id: UUID | None, metadata_version: int, idempotency_key: str, metadata: JsonDict, created_at: datetime | None = None) -> ConversationAppendReceipt
```

Append idempotently under the durable tenant/key constraint.

### Function `apply_conversation_retention`

```python
apply_conversation_retention(*, tenant_id: str, record_ids: list[UUID], cutoff: datetime, policy_version: Literal['contextunity.conversation-retention/v1'], hold_evidence_hash: str) -> ConversationRetentionReceipt
```

Delete explicit tenant records only when older than the cutoff.

### Function `get_conversation_history_stats`

```python
get_conversation_history_stats(*, tenant_id: str) -> ConversationHistoryStats
```

Return content-free tenant statistics.

### Function `query_conversation_history`

```python
query_conversation_history(*, tenant_id: str, projection: ConversationProjection, user_id: str | None, session_id: str | None, graph_run_id: UUID | None, older_than_days: int | None, limit: int, offset: int) -> list[ConversationRecord]
```

Return one bounded projection with SQLite-equivalent ordering.

## `contextunity.brain.storage.postgres.store.embedding_jobs`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py`

Durable PostgreSQL embedding job ledger and vector projection.

### Class `EmbeddingJobsMixin`

```python
class EmbeddingJobsMixin
```

PostgreSQL implementation of embedding job lifecycle operations.

## `contextunity.brain.storage.postgres.store.embedding_jobs.EmbeddingJobsMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py`

### Function `claim_embedding_jobs`

```python
claim_embedding_jobs(*, tenant_id: str, limit: int, lease_seconds: int) -> list[JsonDict]
```

Lease pending jobs and reclaim expired processing jobs.

### Function `complete_embedding_job`

```python
complete_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, vector: list[float]) -> JsonDict
```

Persist vector and status in one transaction for a valid lease.

### Function `enqueue_embedding_job`

```python
enqueue_embedding_job(*, tenant_id: str, cell_id: str, content_hash: str, profile: str, max_pending: int) -> JsonDict
```

Insert or return the idempotent job for a current cell hash.

### Function `fail_embedding_job`

```python
fail_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

Release a leased job for deterministic retry.

### Function `get_embedding_job`

```python
get_embedding_job(*, tenant_id: str, job_id: str, lease_id: str) -> JsonDict | None
```

Return reference metadata for one valid processing lease.

### Function `get_embedding_status`

```python
get_embedding_status(*, tenant_id: str, cell_id: str, content_hash: str | None, profile: str) -> JsonDict
```

Read job status and whether the vector column is populated.

### Function `mark_embedding_skipped`

```python
mark_embedding_skipped(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

Mark a deterministic no-work status without writing a vector.

### Function `restore_cell_embedding`

```python
restore_cell_embedding(*, tenant_id: str, cell_id: str, vector: list[float]) -> None
```

Restore one archived vector without inventing an enrichment job.

### Function `terminal_fail_embedding_job`

```python
terminal_fail_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

Mark a leased job terminally failed.

## `contextunity.brain.storage.postgres.store.graph`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/graph.py`

Knowledge graph operations.

### Class `GraphMixin`

```python
class GraphMixin
```

Mixin for knowledge graph operations.

## `contextunity.brain.storage.postgres.store.graph.GraphMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/graph.py`

### Function `graph_search`

```python
graph_search(*, tenant_id: str, user_id: str | None = None, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200) -> GraphTraversalResult
```

Structural graph traversal.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Upsert knowledge graph nodes and edges.

## `contextunity.brain.storage.postgres.store.helpers`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/helpers.py`

Shared helpers for PostgreSQL storage.

### Function `execute`

```python
execute(conn: PgConnection, query: str, params: Mapping[str, object]) -> object
```

Execute query with params.

### Function `fetch_all`

```python
fetch_all(conn: PgConnection, query: str, params: Mapping[str, object]) -> list[JsonDict]
```

Execute query and fetch all rows as dicts.

### Function `set_tenant_context`

```python
set_tenant_context(conn: PgConnection, tenant_id: str | None, user_id: str | None = None, *, search_path: str | None = None) -> None
```

Set the RLS execution role and tenant context for the current transaction.

### Function `vec`

```python
vec(v: list[float]) -> str
```

Format vector for pgvector: [0.1,0.2,0.3]

## `contextunity.brain.storage.postgres.store.outcomes`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/outcomes.py`

Transactional OutcomeObservation resolution for PostgreSQL/RLS.

### Class `OutcomeObservationsMixin`

```python
class OutcomeObservationsMixin
```

## `contextunity.brain.storage.postgres.store.outcomes.OutcomeObservationsMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/outcomes.py`

### Function `import_outcome_observation_record`

```python
import_outcome_observation_record(*, tenant_id: str, record: JsonDict) -> None
```

### Function `resolve_outcome_observation`

```python
resolve_outcome_observation(*, tenant_id: str, observation: OutcomeObservationPayload, policy_version: str) -> JsonDict
```

## `contextunity.brain.storage.postgres.store.search`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/search.py`

Hybrid search operations.

### Class `SearchMixin`

```python
class SearchMixin
```

Mixin for hybrid vector + text search.

## `contextunity.brain.storage.postgres.store.search.SearchMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/search.py`

### Function `hybrid_search`

```python
hybrid_search(kwargs: object = {}, *, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Hybrid vector + text search with configurable fusion.

## `contextunity.brain.storage.postgres.store.synapses`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/synapses.py`

BrainSynapse storage operations — Flat Memory learning-trace store (Postgres).

### Class `SynapsesMixin`

```python
class SynapsesMixin
```

Mixin that adds BrainSynapse CRUD operations to the PostgresStore.

## `contextunity.brain.storage.postgres.store.synapses.SynapsesMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/synapses.py`

### Function `decay_synapses`

```python
decay_synapses(*, tenant_id: str, factor: float = 0.99) -> int
```

Phase 5 Consolidation Cycle Q-decay hook — disabled by default.

### Function `query_synapses`

```python
query_synapses(*, tenant_id: str, action_type: str | None = None, agent_id: str | None = None, node_role: str | None = None, status: str | None = None, scope_path: str | None = None, min_q: float = 0.6, limit: int = 5) -> list[JsonDict]
```

Query Synapses ranked by ``q_composite DESC``, bounded by ``limit``.

### Function `record_synapse`

```python
record_synapse(*, tenant_id: str, agent_id: str, action_type: str, action_data: JsonDict | None = None, action_data_ref: str | None = None, thought_trace_ref: str | None = None, content_hash: str | None = None, graph_name: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, node_name: str | None = None, node_role: str = 'worker', scope_path: str | None = None, context_summary: str | None = None, client_id: str | None = None, fault_class: str | None = None, status: str = 'active', q_action: float = 0.5, q_hypothesis: float = 0.5, q_relevance: float = 0.5, metadata: JsonDict | None = None) -> JsonDict
```

Insert one BrainSynapse row; returns the generated id/Q-values/timestamp.

### Function `update_synapse_q`

```python
update_synapse_q(*, tenant_id: str, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata_patch: JsonDict | None = None, idempotency_key: str | None = None) -> JsonDict | None
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.brain.storage.postgres.store.trace_artifacts`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/trace_artifacts.py`

Protected Execution Trace artifact persistence for PostgreSQL.

### Class `TraceArtifactsMixin`

```python
class TraceArtifactsMixin
```

RLS-protected artifact CAS matching the SQLite contract.

## `contextunity.brain.storage.postgres.store.trace_artifacts.TraceArtifactsMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/trace_artifacts.py`

### Function `archive_execution_trace_artifact`

```python
archive_execution_trace_artifact(*, receipt: ExecutionTraceArtifactArchiveReceipt, expected_revision: int) -> JsonDict
```

### Function `begin_archive_execution_trace_artifact`

```python
begin_archive_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

### Function `begin_purge_execution_trace_artifact`

```python
begin_purge_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int, legal_hold: bool) -> JsonDict
```

### Function `begin_restore_execution_trace_artifact`

```python
begin_restore_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

### Function `complete_restore_execution_trace_artifact`

```python
complete_restore_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

### Function `finalize_execution_trace_artifact`

```python
finalize_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, expected_revision: int, request_bytes: int, response_bytes: int) -> JsonDict
```

### Function `get_execution_trace_artifact`

```python
get_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str) -> JsonDict | None
```

### Function `purge_execution_trace_artifact`

```python
purge_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int, legal_hold: bool) -> JsonDict
```

### Function `reserve_execution_trace_artifact`

```python
reserve_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, lifecycle_profile_id: str, request_bytes: int) -> JsonDict
```

### Function `stage_restore_execution_trace_artifact`

```python
stage_restore_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, expected_revision: int) -> JsonDict
```

## `contextunity.brain.storage.postgres.store.traces`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/traces.py`

Agent traces storage operations.

### Class `TracesMixin`

```python
class TracesMixin
```

Mixin for agent trace persistence and retrieval.

## `contextunity.brain.storage.postgres.store.traces.TracesMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/traces.py`

### Function `delete_old_execution_traces`

```python
delete_old_execution_traces(*, tenant_id: str, older_than_days: int = 30) -> int
```

Delete only this tenant's traces older than the age threshold.

### Function `finalize_execution_trace`

```python
finalize_execution_trace(*, terminal_trace: JsonDict) -> JsonDict
```

Durably create or deduplicate one terminal graph-run trace.

### Function `get_traces`

```python
get_traces(*, tenant_id: str, user_id: str | None = None, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[JsonDict]
```

Get agent traces with optional filters.

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[JsonDict] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an agent execution trace.

## `contextunity.brain.storage.postgres.store.udb`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/udb.py`

PostgreSQL persistence for Brain-owned UniversalDebugBus evidence.

### Class `UdbMixin`

```python
class UdbMixin
```

Postgres UDB aggregate operations with RLS and transactional CAS.

## `contextunity.brain.storage.postgres.store.udb.UdbMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/udb.py`

### Function `get_debug_case`

```python
get_debug_case(*, tenant_id: str, case_id: UUID) -> DebugCase | None
```

Read one tenant-owned DebugCase; PostgreSQL RLS enforces the same scope.

### Function `get_debug_case_detail`

```python
get_debug_case_detail(*, tenant_id: str, case_id: UUID, history_limit: int) -> DebugCaseDetail | None
```

Read one tenant-owned case and independently bounded closed history.

### Function `query_debug_cases`

```python
query_debug_cases(*, tenant_id: str, query: DebugCaseQuery, recurring_only: bool = False) -> list[DebugCase]
```

### Function `reopen_debug_case`

```python
reopen_debug_case(*, tenant_id: str, command: ReopenDebugCase) -> DebugCase
```

### Function `report_fault_occurrence`

```python
report_fault_occurrence(occurrence: FaultOccurrence) -> DebugCase
```

Persist one occurrence and atomically correlate it into a DebugCase.

### Function `report_mitigation_attempt`

```python
report_mitigation_attempt(*, tenant_id: str, attempt: MitigationAttempt) -> DebugCase
```

### Function `report_recovery_evidence`

```python
report_recovery_evidence(*, tenant_id: str, evidence: RecoveryEvidence) -> DebugCase
```

Store a unique comparable success and advance the aggregate with CAS.

### Function `resolve_debug_case`

```python
resolve_debug_case(*, tenant_id: str, command: ResolveDebugCase) -> DebugCase
```

## `contextunity.brain.storage.protocols`

Path: `services/brain/src/contextunity/brain/storage/protocols/__init__.py`

Ownership-focused components of the canonical Brain storage protocol.

## `contextunity.brain.storage.protocols.admin`

Path: `services/brain/src/contextunity/brain/storage/protocols/admin.py`

Cross-tenant admin observability storage protocol.

### Class `AdminQueryProtocol`

```python
class AdminQueryProtocol
```

Cross-tenant admin observability queries (Brain Admin RPC backing store).

## `contextunity.brain.storage.protocols.admin.AdminQueryProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/admin.py`

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None, kind: str | None, limit: int) -> list[JsonDict]
```

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None) -> JsonDict
```

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(*, tenant_id: str | None) -> JsonDict
```

### Function `get_session_traces`

```python
get_session_traces(*, session_id: str, tenant_id: str | None) -> list[JsonDict]
```

### Function `get_system_analytics`

```python
get_system_analytics(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

### Function `get_trace_tenant`

```python
get_trace_tenant(trace_id: str) -> str | None
```

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

### Function `search_traces`

```python
search_traces(*, tenant_id: str | None, agent_id: str | None, status: str | None = None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

## `contextunity.brain.storage.protocols.cells`

Path: `services/brain/src/contextunity/brain/storage/protocols/cells.py`

Canonical BrainCell persistence protocol.

### Class `BrainCellStorageProtocol`

```python
class BrainCellStorageProtocol
```

Canonical BrainCell persistence surface shared by service and admin stores.

## `contextunity.brain.storage.protocols.cells.BrainCellStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/cells.py`

### Function `delete_documentation_cells`

```python
delete_documentation_cells(*, tenant_id: str, targets: Sequence[tuple[str, str]]) -> JsonDict
```

Atomically delete exact documentation cells or report a version conflict.

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

Retrieve one tenant-owned BrainCell by ID.

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, offset: int = 0, user_id: str | None = None) -> list[JsonDict]
```

Query BrainCells with optional filters.

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

Upsert a canonical BrainCell (idempotent on content_hash when supplied).

## `contextunity.brain.storage.protocols.connection`

Path: `services/brain/src/contextunity/brain/storage/protocols/connection.py`

Connection type shared by Brain storage protocols.

## `contextunity.brain.storage.protocols.knowledge`

Path: `services/brain/src/contextunity/brain/storage/protocols/knowledge.py`

Knowledge graph and embedding-job storage protocols.

### Class `KnowledgeStorageProtocol`

```python
class KnowledgeStorageProtocol
```

## `contextunity.brain.storage.protocols.knowledge.KnowledgeStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/knowledge.py`

### Function `claim_embedding_jobs`

```python
claim_embedding_jobs(*, tenant_id: str, limit: int, lease_seconds: int) -> list[JsonDict]
```

### Function `complete_embedding_job`

```python
complete_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, vector: list[float]) -> JsonDict
```

### Function `enqueue_embedding_job`

```python
enqueue_embedding_job(*, tenant_id: str, cell_id: str, content_hash: str, profile: str, max_pending: int) -> JsonDict
```

### Function `fail_embedding_job`

```python
fail_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

### Function `get_embedding_job`

```python
get_embedding_job(*, tenant_id: str, job_id: str, lease_id: str) -> JsonDict | None
```

### Function `get_embedding_status`

```python
get_embedding_status(*, tenant_id: str, cell_id: str, content_hash: str | None, profile: str) -> JsonDict
```

### Function `graph_search`

```python
graph_search(*, tenant_id: str, user_id: str | None = None, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200) -> GraphTraversalResult
```

Perform a graph traversal query starting from specific root entity IDs.

### Function `hybrid_search`

```python
hybrid_search(_: object = {}, *, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Execute a unified search combining vector similarity and keyword search.

### Function `mark_embedding_skipped`

```python
mark_embedding_skipped(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

### Function `restore_cell_embedding`

```python
restore_cell_embedding(*, tenant_id: str, cell_id: str, vector: list[float]) -> None
```

Restore an archived vector for an existing canonical BrainCell.

### Function `terminal_fail_embedding_job`

```python
terminal_fail_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Insert or update entity nodes and relations in the Knowledge Graph.

## `contextunity.brain.storage.protocols.lifecycle`

Path: `services/brain/src/contextunity/brain/storage/protocols/lifecycle.py`

Schema, blackboard, and trace storage protocols.

### Class `LifecycleStorageProtocol`

```python
class LifecycleStorageProtocol
```

## `contextunity.brain.storage.protocols.lifecycle.LifecycleStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/lifecycle.py`

### Function `archive_execution_trace_artifact`

```python
archive_execution_trace_artifact(*, receipt: ExecutionTraceArtifactArchiveReceipt, expected_revision: int) -> JsonDict
```

Replace hot ciphertext with one verified URI-free archive receipt.

### Function `begin_archive_execution_trace_artifact`

```python
begin_archive_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

Claim one hot artifact for Worker cold offload by CAS.

### Function `begin_purge_execution_trace_artifact`

```python
begin_purge_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int, legal_hold: bool) -> JsonDict
```

Claim a hot or cold artifact for resumable purge by CAS.

### Function `begin_restore_execution_trace_artifact`

```python
begin_restore_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

Claim one cold artifact for Worker restore by CAS.

### Function `complete_restore_execution_trace_artifact`

```python
complete_restore_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

Commit hot authority only after the cold object was removed.

### Function `delete_old_execution_traces`

```python
delete_old_execution_traces(*, tenant_id: str, older_than_days: int = 30) -> int
```

Delete this tenant's execution traces older than the threshold.

### Function `ensure_schema`

```python
ensure_schema(*, vector_dim: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_EMBEDDING_DIMENSION'}) -> None
```

Create or migration-verify the database tables and indices.

### Function `finalize_execution_trace`

```python
finalize_execution_trace(*, terminal_trace: JsonDict) -> JsonDict
```

Create or deduplicate one canonical terminal execution trace.

### Function `finalize_execution_trace_artifact`

```python
finalize_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, expected_revision: int, request_bytes: int, response_bytes: int) -> JsonDict
```

Finalize one protected terminal model-I/O snapshot by CAS.

### Function `get_execution_trace_artifact`

```python
get_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str) -> JsonDict | None
```

Read one exact tenant/project-scoped protected artifact row.

### Function `get_traces`

```python
get_traces(*, tenant_id: str, user_id: str | None = None, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[JsonDict]
```

Retrieve historical execution traces matching the specified filters.

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[JsonDict] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an execution trace for observability, audit, or billing.

### Function `prune_expired_blackboard`

```python
prune_expired_blackboard(*, tenant_id: str | None = None) -> int
```

Remove blackboard entries whose TTL has passed.

### Function `purge_execution_trace_artifact`

```python
purge_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int, legal_hold: bool) -> JsonDict
```

Purge ciphertext while preserving a minimal tombstone.

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> list[JsonDict]
```

Retrieve blackboard records by their unique identifiers.

### Function `reserve_execution_trace_artifact`

```python
reserve_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, lifecycle_profile_id: str, request_bytes: int) -> JsonDict
```

Create or replay one protected request reservation.

### Function `stage_restore_execution_trace_artifact`

```python
stage_restore_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, expected_revision: int) -> JsonDict
```

Persist verified ciphertext while retaining the restoring claim.

### Function `vector_backend_available`

```python
vector_backend_available() -> bool
```

Return whether this backend can execute vector similarity operations.

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: JsonDict, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> JsonDict
```

Write a new entry or update an existing scoped entry in the blackboard.

## `contextunity.brain.storage.protocols.memory`

Path: `services/brain/src/contextunity/brain/storage/protocols/memory.py`

Conversation History and BrainSynapse storage protocols.

### Class `MemoryStorageProtocol`

```python
class MemoryStorageProtocol
```

## `contextunity.brain.storage.protocols.memory.MemoryStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/memory.py`

### Function `append_conversation_record`

```python
append_conversation_record(*, record_id: UUID, tenant_id: str, user_id: str, session_id: str | None, role: ConversationRole, kind: ConversationKind, content: str, content_hash: str, source_hash: str, graph_run_id: UUID | None, metadata_version: int, idempotency_key: str, metadata: JsonDict, created_at: datetime | None = None) -> ConversationAppendReceipt
```

Append one immutable record under durable idempotency authority.

### Function `apply_conversation_retention`

```python
apply_conversation_retention(*, tenant_id: str, record_ids: list[UUID], cutoff: datetime, policy_version: Literal['contextunity.conversation-retention/v1'], hold_evidence_hash: str) -> ConversationRetentionReceipt
```

Apply explicit evidence-backed owner retention.

### Function `decay_synapses`

```python
decay_synapses(*, tenant_id: str, factor: float = 0.99) -> int
```

Phase 3/5-ready Q-decay hook — not implemented before Consolidation Cycle lands.

### Function `get_conversation_history_stats`

```python
get_conversation_history_stats(*, tenant_id: str) -> ConversationHistoryStats
```

Return content-free tenant statistics.

### Function `import_outcome_observation_record`

```python
import_outcome_observation_record(*, tenant_id: str, record: JsonDict) -> None
```

Restore immutable evidence without replaying its learning effect.

### Function `query_conversation_history`

```python
query_conversation_history(*, tenant_id: str, projection: ConversationProjection, user_id: str | None, session_id: str | None, graph_run_id: UUID | None, older_than_days: int | None, limit: int, offset: int) -> list[ConversationRecord]
```

Return one bounded canonical projection.

### Function `query_synapses`

```python
query_synapses(*, tenant_id: str, action_type: str | None = None, agent_id: str | None = None, node_role: str | None = None, status: str | None = None, scope_path: str | None = None, min_q: float = 0.6, limit: int = 5) -> list[JsonDict]
```

Query BrainSynapses, ranked by ``q_composite`` and bounded by ``limit``.

### Function `record_synapse`

```python
record_synapse(*, tenant_id: str, agent_id: str, action_type: str, action_data: JsonDict | None = None, action_data_ref: str | None = None, thought_trace_ref: str | None = None, content_hash: str | None = None, graph_name: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, node_name: str | None = None, node_role: str = 'worker', scope_path: str | None = None, context_summary: str | None = None, client_id: str | None = None, fault_class: str | None = None, status: str = 'active', q_action: float = 0.5, q_hypothesis: float = 0.5, q_relevance: float = 0.5, metadata: JsonDict | None = None) -> JsonDict
```

Record one BrainSynapse learning trace.

### Function `resolve_outcome_observation`

```python
resolve_outcome_observation(*, tenant_id: str, observation: OutcomeObservationPayload, policy_version: str) -> JsonDict
```

Store one immutable observation and atomically resolve eligible learning.

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AbstractAsyncContextManager[TenantConnection]
```

Return an async context manager yielding a pool connection with RLS tenant context.

### Function `update_synapse_q`

```python
update_synapse_q(*, tenant_id: str, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata_patch: JsonDict | None = None, idempotency_key: str | None = None) -> JsonDict | None
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.brain.storage.protocols.udb`

Path: `services/brain/src/contextunity/brain/storage/protocols/udb.py`

Storage protocol for the Brain-owned UniversalDebugBus aggregate.

### Class `UdbStorageProtocol`

```python
class UdbStorageProtocol
```

Methods consumed by UDB handlers and the Brain-local reporter port.

## `contextunity.brain.storage.protocols.udb.UdbStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/udb.py`

### Function `get_debug_case`

```python
get_debug_case(*, tenant_id: str, case_id: UUID) -> DebugCase | None
```

Return one tenant-owned case without widening scope.

### Function `get_debug_case_detail`

```python
get_debug_case_detail(*, tenant_id: str, case_id: UUID, history_limit: int) -> DebugCaseDetail | None
```

Return one case and independently bounded closed history lists.

### Function `query_debug_cases`

```python
query_debug_cases(*, tenant_id: str, query: DebugCaseQuery, recurring_only: bool = False) -> list[DebugCase]
```

Return bounded tenant-owned cases.

### Function `reopen_debug_case`

```python
reopen_debug_case(*, tenant_id: str, command: ReopenDebugCase) -> DebugCase
```

Reopen a resolved case using a persisted trigger occurrence.

### Function `report_fault_occurrence`

```python
report_fault_occurrence(occurrence: FaultOccurrence) -> DebugCase
```

Persist an occurrence and correlate it into its tenant case.

### Function `report_mitigation_attempt`

```python
report_mitigation_attempt(*, tenant_id: str, attempt: MitigationAttempt) -> DebugCase
```

Persist a revision-bound mitigation attempt.

### Function `report_recovery_evidence`

```python
report_recovery_evidence(*, tenant_id: str, evidence: RecoveryEvidence) -> DebugCase
```

Persist comparable recovery evidence with case-revision CAS.

### Function `resolve_debug_case`

```python
resolve_debug_case(*, tenant_id: str, command: ResolveDebugCase) -> DebugCase
```

Resolve a recovered case with revision CAS.

## `contextunity.brain.storage.sqlite`

Path: `services/brain/src/contextunity/brain/storage/sqlite/__init__.py`

Modular SQLite-Vec storage backend for local Brain.

## `contextunity.brain.storage.sqlite.admin_analytics_ops`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py`

SQLite analytics queries for Brain Admin RPCs.

## `contextunity.brain.storage.sqlite.admin_memory_ops`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_memory_ops.py`

SQLite Conversation History and cell statistics for Brain Admin.

## `contextunity.brain.storage.sqlite.admin_ops`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_ops.py`

SQLite implementations for Brain Admin RPCs (local ``SqliteBrainStore``).

### Class `AsyncSqliteAdminOps`

```python
class AsyncSqliteAdminOps
```

Async ``AdminQueryProtocol`` wrapper over sync ``SqliteAdminOps``.

### Class `SqliteAdminOps`

```python
class SqliteAdminOps
```

Admin observability queries against the local SQLite Brain backend.

## `contextunity.brain.storage.sqlite.admin_ops.AsyncSqliteAdminOps`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_ops.py`

### Function `delete_documentation_cells`

```python
delete_documentation_cells(*, tenant_id: str, targets: Sequence[tuple[str, str]]) -> JsonDict
```

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None, kind: str | None, limit: int) -> list[JsonDict]
```

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None) -> JsonDict
```

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(*, tenant_id: str | None) -> JsonDict
```

### Function `get_session_traces`

```python
get_session_traces(*, session_id: str, tenant_id: str | None) -> list[JsonDict]
```

### Function `get_system_analytics`

```python
get_system_analytics(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

### Function `get_trace_tenant`

```python
get_trace_tenant(trace_id: str) -> str | None
```

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, offset: int = 0, user_id: str | None = None) -> list[JsonDict]
```

### Function `search_traces`

```python
search_traces(*, tenant_id: str | None, agent_id: str | None, status: str | None = None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

## `contextunity.brain.storage.sqlite.admin_payloads`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_payloads.py`

Payload decoding helpers shared by SQLite admin query modules.

## `contextunity.brain.storage.sqlite.admin_trace_ops`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py`

SQLite trace and tenant queries for Brain Admin RPCs.

## `contextunity.brain.storage.sqlite.blackboard`

Path: `services/brain/src/contextunity/brain/storage/sqlite/blackboard.py`

Blackboard storage — Flat Memory (SQLite implementation).

### Class `BlackboardMixin`

```python
class BlackboardMixin
```

SQLite blackboard operations matching Postgres contract.

## `contextunity.brain.storage.sqlite.blackboard.BlackboardMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/blackboard.py`

### Function `prune_expired_blackboard`

```python
prune_expired_blackboard(*, tenant_id: str | None = None) -> int
```

Delete blackboard records whose TTL has expired.

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> list[JsonDict]
```

Read blackboard records by UUIDs, excluding expired TTL.

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: JsonDict, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> JsonDict
```

Write a blackboard record, return its UUID.

## `contextunity.brain.storage.sqlite.codecs`

Path: `services/brain/src/contextunity/brain/storage/sqlite/codecs.py`

JSON and vector serialization helpers for SQLite storage.

### Function `fetchone_row`

```python
fetchone_row(cur) -> | None
```

Return a typed ``sqlite3.Row`` from ``fetchone()``, or ``None``.

### Function `json_dict_field`

```python
json_dict_field(raw: object) -> JsonDict
```

Parse a DB text/JSON column into ``JsonDict``.

### Function `json_dumps`

```python
json_dumps(data: object) -> str | None
```

Serialize to JSON string, None-safe.

### Function `json_loads`

```python
json_loads(raw: str | None) -> JsonValue
```

Deserialize JSON string, None-safe.

### Function `row_to_dict`

```python
row_to_dict(row) -> JsonDict
```

Convert sqlite3.Row to dict with JSON deserialization for known fields.

### Function `sqlite_cell`

```python
sqlite_cell(row, key: str) -> object
```

Read one column from a ``sqlite3.Row``.

### Function `vec_to_bytes`

```python
vec_to_bytes(embedding: list[float] | None) -> bytes | None
```

Serialize float list to raw bytes for sqlite-vec.

## `contextunity.brain.storage.sqlite.connection`

Path: `services/brain/src/contextunity/brain/storage/sqlite/connection.py`

SQLite connection lifecycle management.

### Class `SqliteConnectionMixin`

```python
class SqliteConnectionMixin
```

Provides ``_get_connection()`` for domain mixins.

## `contextunity.brain.storage.sqlite.connection.SqliteConnectionMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/connection.py`

### Function `get_sqlite_connection`

```python
get_sqlite_connection()
```

Public connection accessor for portable archive import/export.

### Function `has_sqlite_vec`

```python
has_sqlite_vec() -> bool
```

Check if the sqlite vec condition is satisfied.

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AsyncContextManager
```

Yield a SQLite connection (no RLS — tenant scope is application-level).

### Function `vector_backend_available`

```python
vector_backend_available() -> bool
```

Report whether this local backend can run sqlite-vec similarity queries.

## `contextunity.brain.storage.sqlite.conversation_history`

Path: `services/brain/src/contextunity/brain/storage/sqlite/conversation_history.py`

Canonical Conversation History storage for SQLite.

### Class `ConversationHistoryMixin`

```python
class ConversationHistoryMixin
```

SQLite implementation of the Brain-owned Conversation History contract.

## `contextunity.brain.storage.sqlite.conversation_history.ConversationHistoryMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/conversation_history.py`

### Function `append_conversation_record`

```python
append_conversation_record(*, record_id: UUID, tenant_id: str, user_id: str, session_id: str | None, role: ConversationRole, kind: ConversationKind, content: str, content_hash: str, source_hash: str, graph_run_id: UUID | None, metadata_version: int, idempotency_key: str, metadata: JsonDict, created_at: datetime | None = None) -> ConversationAppendReceipt
```

Append idempotently; reject conflicting reuse without overwrite.

### Function `apply_conversation_retention`

```python
apply_conversation_retention(*, tenant_id: str, record_ids: list[UUID], cutoff: datetime, policy_version: Literal['contextunity.conversation-retention/v1'], hold_evidence_hash: str) -> ConversationRetentionReceipt
```

Delete only explicit tenant rows older than the verified cutoff.

### Function `get_conversation_history_stats`

```python
get_conversation_history_stats(*, tenant_id: str) -> ConversationHistoryStats
```

Return content-free tenant count and time bounds.

### Function `query_conversation_history`

```python
query_conversation_history(*, tenant_id: str, projection: ConversationProjection, user_id: str | None, session_id: str | None, graph_run_id: UUID | None, older_than_days: int | None, limit: int, offset: int) -> list[ConversationRecord]
```

Return one bounded canonical projection in deterministic order.

## `contextunity.brain.storage.sqlite.embedding_jobs`

Path: `services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py`

Durable SQLite embedding job ledger and vector projection.

### Class `EmbeddingJobsMixin`

```python
class EmbeddingJobsMixin
```

SQLite implementation of the embedding enrichment storage contract.

## `contextunity.brain.storage.sqlite.embedding_jobs.EmbeddingJobsMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py`

### Function `claim_embedding_jobs`

```python
claim_embedding_jobs(*, tenant_id: str, limit: int, lease_seconds: int) -> list[JsonDict]
```

Lease a bounded batch, reclaiming expired processing jobs.

### Function `complete_embedding_job`

```python
complete_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, vector: list[float]) -> JsonDict
```

Persist a vector and mark a valid lease ready atomically.

### Function `enqueue_embedding_job`

```python
enqueue_embedding_job(*, tenant_id: str, cell_id: str, content_hash: str, profile: str, max_pending: int) -> JsonDict
```

Insert or return the idempotent job for a current cell hash.

### Function `fail_embedding_job`

```python
fail_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

Release a lease for retry; caller decides terminal failure.

### Function `get_embedding_job`

```python
get_embedding_job(*, tenant_id: str, job_id: str, lease_id: str) -> JsonDict | None
```

Return reference metadata for one valid processing lease.

### Function `get_embedding_status`

```python
get_embedding_status(*, tenant_id: str, cell_id: str, content_hash: str | None, profile: str) -> JsonDict
```

Read status without returning cell content or vector values.

### Function `mark_embedding_skipped`

```python
mark_embedding_skipped(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

Mark deterministic no-work status without touching a vector.

### Function `restore_cell_embedding`

```python
restore_cell_embedding(*, tenant_id: str, cell_id: str, vector: list[float]) -> None
```

Restore one archived vector without inventing an enrichment job.

### Function `terminal_fail_embedding_job`

```python
terminal_fail_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> JsonDict
```

Mark a leased job failed idempotently.

## `contextunity.brain.storage.sqlite.graph`

Path: `services/brain/src/contextunity/brain/storage/sqlite/graph.py`

Knowledge graph storage (SQLite implementation).

### Class `GraphMixin`

```python
class GraphMixin
```

SQLite graph operations matching Postgres contract.

## `contextunity.brain.storage.sqlite.graph.GraphMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/graph.py`

### Function `graph_search`

```python
graph_search(*, tenant_id: str, user_id: str | None = None, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200) -> GraphTraversalResult
```

Structural graph traversal from entrypoint_ids.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Upsert knowledge graph nodes and edges.

## `contextunity.brain.storage.sqlite.outcomes`

Path: `services/brain/src/contextunity/brain/storage/sqlite/outcomes.py`

Transactional OutcomeObservation resolution for the SQLite backend.

### Class `OutcomeObservationsMixin`

```python
class OutcomeObservationsMixin
```

## `contextunity.brain.storage.sqlite.outcomes.OutcomeObservationsMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/outcomes.py`

### Function `import_outcome_observation_record`

```python
import_outcome_observation_record(*, tenant_id: str, record: JsonDict) -> None
```

### Function `resolve_outcome_observation`

```python
resolve_outcome_observation(*, tenant_id: str, observation: OutcomeObservationPayload, policy_version: str) -> JsonDict
```

## `contextunity.brain.storage.sqlite.schema`

Path: `services/brain/src/contextunity/brain/storage/sqlite/schema.py`

SQLite DDL schema management for local Brain backend.

### Function `apply_documentation_cell_kind_migration`

```python
apply_documentation_cell_kind_migration(db) -> JsonDict
```

Repair legacy `_doc` document kinds with immutable evidence.

### Function `apply_documentation_visibility_migration`

```python
apply_documentation_visibility_migration(db) -> JsonDict
```

Reconcile CU-485 once and preserve its immutable first-apply receipt.

### Function `apply_preflight_renames`

```python
apply_preflight_renames(db) -> None
```

Rename legacy tables/columns to canonical names, in place.

### Function `apply_udb_digest_upgrade`

```python
apply_udb_digest_upgrade(db) -> None
```

Fail closed for legacy UDB mutation rows that lack command digests.

### Function `build_core_ddl`

```python
build_core_ddl() -> list[str]
```

Core table DDL statements (idempotent).

### Function `build_vector_ddl`

```python
build_vector_ddl(vector_dim: int) -> list[str]
```

Virtual table DDL for sqlite-vec (requires extension).

### Function `ensure_cell_kind_guards`

```python
ensure_cell_kind_guards(db) -> None
```

Enforce the canonical CellKind domain on upgraded SQLite tables.

### Function `ensure_cell_visibility_guards`

```python
ensure_cell_visibility_guards(db) -> None
```

Enforce the closed ACL domain on upgraded SQLite tables.

### Function `ensure_source_type_guards`

```python
ensure_source_type_guards(db) -> None
```

Enforce the bounded source-type domain on SQLite.

## `contextunity.brain.storage.sqlite.search`

Path: `services/brain/src/contextunity/brain/storage/sqlite/search.py`

Hybrid search (SQLite + sqlite-vec implementation).

### Class `SearchMixin`

```python
class SearchMixin
```

SQLite hybrid search matching Postgres contract.

## `contextunity.brain.storage.sqlite.search.SearchMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/search.py`

### Function `hybrid_search`

```python
hybrid_search(_: object = {}, *, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Hybrid vector + text search with configurable fusion.

## `contextunity.brain.storage.sqlite.store`

Path: `services/brain/src/contextunity/brain/storage/sqlite/store.py`

Composed SQLite-Vec storage backend for local Brain.

### Class `SqliteBrainStore`

```python
class SqliteBrainStore
```

Local SQLite backend for Brain Service.

## `contextunity.brain.storage.sqlite.store.SqliteBrainStore`

Path: `services/brain/src/contextunity/brain/storage/sqlite/store.py`

### Function `close`

```python
close() -> None
```

No-op — SQLite connections are per-call.

### Function `delete_documentation_cells`

```python
delete_documentation_cells(*, tenant_id: str, targets: Sequence[tuple[str, str]]) -> JsonDict
```

Atomically delete exact documentation chunks or preserve every chunk on conflict.

### Function `ensure_schema`

```python
ensure_schema(*, vector_dim: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_EMBEDDING_DIMENSION'}) -> None
```

Schema is ensured on ``__init__``.

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, offset: int = 0, user_id: str | None = None) -> list[JsonDict]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

Upsert BrainCell. Idempotent on content_hash if provided.

## `contextunity.brain.storage.sqlite.synapses`

Path: `services/brain/src/contextunity/brain/storage/sqlite/synapses.py`

BrainSynapse storage operations — Flat Memory Phase B (SQLite implementation).

### Class `SynapsesMixin`

```python
class SynapsesMixin
```

SQLite BrainSynapse operations matching the Postgres contract.

## `contextunity.brain.storage.sqlite.synapses.SynapsesMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/synapses.py`

### Function `decay_synapses`

```python
decay_synapses(*, tenant_id: str, factor: float = 0.99) -> int
```

Phase 5 Consolidation Cycle Q-decay hook — disabled by default.

### Function `query_synapses`

```python
query_synapses(*, tenant_id: str, action_type: str | None = None, agent_id: str | None = None, node_role: str | None = None, status: str | None = None, scope_path: str | None = None, min_q: float = 0.6, limit: int = 5) -> list[JsonDict]
```

Query Synapses ranked by ``q_composite DESC``, bounded by ``limit``.

### Function `record_synapse`

```python
record_synapse(*, tenant_id: str, agent_id: str, action_type: str, action_data: JsonDict | None = None, action_data_ref: str | None = None, thought_trace_ref: str | None = None, content_hash: str | None = None, graph_name: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, node_name: str | None = None, node_role: str = 'worker', scope_path: str | None = None, context_summary: str | None = None, client_id: str | None = None, fault_class: str | None = None, status: str = 'active', q_action: float = 0.5, q_hypothesis: float = 0.5, q_relevance: float = 0.5, metadata: JsonDict | None = None) -> JsonDict
```

Insert one BrainSynapse row; returns the generated id/Q-values/timestamp.

### Function `update_synapse_q`

```python
update_synapse_q(*, tenant_id: str, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata_patch: JsonDict | None = None, idempotency_key: str | None = None) -> JsonDict | None
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.brain.storage.sqlite.trace_artifacts`

Path: `services/brain/src/contextunity/brain/storage/sqlite/trace_artifacts.py`

Protected Execution Trace artifact persistence for SQLite.

### Class `TraceArtifactsMixin`

```python
class TraceArtifactsMixin
```

Tenant/project/attempt-scoped artifact CAS with no content deduplication.

## `contextunity.brain.storage.sqlite.trace_artifacts.TraceArtifactsMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/trace_artifacts.py`

### Function `archive_execution_trace_artifact`

```python
archive_execution_trace_artifact(*, receipt: ExecutionTraceArtifactArchiveReceipt, expected_revision: int) -> JsonDict
```

Move one exact hot envelope to a URI-free cold receipt by CAS.

### Function `begin_archive_execution_trace_artifact`

```python
begin_archive_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

Claim one finalized hot artifact for cold offload by CAS.

### Function `begin_purge_execution_trace_artifact`

```python
begin_purge_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int, legal_hold: bool) -> JsonDict
```

Claim one stable hot or cold artifact for resumable purge.

### Function `begin_restore_execution_trace_artifact`

```python
begin_restore_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

Claim one cold artifact for restore by CAS.

### Function `complete_restore_execution_trace_artifact`

```python
complete_restore_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int) -> JsonDict
```

Commit hot authority and clear the cold receipt by CAS.

### Function `finalize_execution_trace_artifact`

```python
finalize_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, expected_revision: int, request_bytes: int, response_bytes: int) -> JsonDict
```

Replace the request reservation with one protected terminal snapshot.

### Function `get_execution_trace_artifact`

```python
get_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str) -> JsonDict | None
```

Read one protected envelope only through exact tenant/project scope.

### Function `purge_execution_trace_artifact`

```python
purge_execution_trace_artifact(*, tenant_id: str, project_id: str, artifact_id: str, expected_revision: int, legal_hold: bool) -> JsonDict
```

Remove ciphertext while preserving a minimal trace-bound tombstone.

### Function `reserve_execution_trace_artifact`

```python
reserve_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, lifecycle_profile_id: str, request_bytes: int) -> JsonDict
```

Create or idempotently replay one protected request reservation.

### Function `stage_restore_execution_trace_artifact`

```python
stage_restore_execution_trace_artifact(*, envelope: ProtectedExecutionTraceArtifactEnvelope, expected_revision: int) -> JsonDict
```

Persist identity-verified ciphertext while retaining the restore claim.

## `contextunity.brain.storage.sqlite.traces`

Path: `services/brain/src/contextunity/brain/storage/sqlite/traces.py`

Agent traces storage (SQLite implementation).

### Class `TracesMixin`

```python
class TracesMixin
```

SQLite trace operations matching Postgres contract.

### Function `sqlite_row_to_json_dict`

```python
sqlite_row_to_json_dict(row) -> JsonDict
```

## `contextunity.brain.storage.sqlite.traces.TracesMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/traces.py`

### Function `delete_old_execution_traces`

```python
delete_old_execution_traces(*, tenant_id: str, older_than_days: int = 30) -> int
```

Delete only this tenant's traces older than the age threshold.

### Function `finalize_execution_trace`

```python
finalize_execution_trace(*, terminal_trace: JsonDict) -> JsonDict
```

Durably create or deduplicate one terminal graph-run trace.

### Function `get_traces`

```python
get_traces(*, tenant_id: str, user_id: str | None = None, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[JsonDict]
```

Get agent traces with optional filters.

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[JsonDict] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an agent execution trace. Returns generated trace UUID.

## `contextunity.brain.storage.sqlite.udb`

Path: `services/brain/src/contextunity/brain/storage/sqlite/udb.py`

SQLite persistence for Brain-owned UniversalDebugBus evidence.

### Class `UdbMixin`

```python
class UdbMixin
```

SQLite UDB aggregate operations with database-enforced identities.

## `contextunity.brain.storage.sqlite.udb.UdbMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/udb.py`

### Function `get_debug_case`

```python
get_debug_case(*, tenant_id: str, case_id: UUID) -> DebugCase | None
```

Read one tenant-owned DebugCase without widening the storage scope.

### Function `get_debug_case_detail`

```python
get_debug_case_detail(*, tenant_id: str, case_id: UUID, history_limit: int) -> DebugCaseDetail | None
```

Read one tenant-owned case and independently bounded closed history.

### Function `query_debug_cases`

```python
query_debug_cases(*, tenant_id: str, query: DebugCaseQuery, recurring_only: bool = False) -> list[DebugCase]
```

Return a bounded tenant-owned projection ordered by recent evidence.

### Function `reopen_debug_case`

```python
reopen_debug_case(*, tenant_id: str, command: ReopenDebugCase) -> DebugCase
```

Explicitly reopen a resolved case linked to a persisted occurrence.

### Function `report_fault_occurrence`

```python
report_fault_occurrence(occurrence: FaultOccurrence) -> DebugCase
```

Persist an immutable occurrence and atomically create/update its case.

### Function `report_mitigation_attempt`

```python
report_mitigation_attempt(*, tenant_id: str, attempt: MitigationAttempt) -> DebugCase
```

Append an idempotent mitigation attempt and advance case revision.

### Function `report_recovery_evidence`

```python
report_recovery_evidence(*, tenant_id: str, evidence: RecoveryEvidence) -> DebugCase
```

Record one verified comparable success with revision-CAS protection.

### Function `resolve_debug_case`

```python
resolve_debug_case(*, tenant_id: str, command: ResolveDebugCase) -> DebugCase
```

Resolve an open case only after comparable recovery evidence exists.

## `contextunity.brain.storage.user_facts_guard`

Path: `services/brain/src/contextunity/brain/storage/user_facts_guard.py`

Phase 3 M01: fail-closed guard before removing legacy ``user_facts``.

### Function `guard_and_drop_postgres_user_facts`

```python
guard_and_drop_postgres_user_facts(conn: AsyncConnection) -> None
```

Drop empty legacy ``user_facts`` or fail closed if rows remain.

### Function `guard_and_drop_sqlite_user_facts`

```python
guard_and_drop_sqlite_user_facts(db) -> None
```

Drop empty legacy ``user_facts`` or fail closed if rows remain.

## `contextunity.brain.udb_application`

Path: `services/brain/src/contextunity/brain/udb_application.py`

Brain-local application port for UniversalDebugBus lifecycle operations.

### Class `UdbApplication`

```python
class UdbApplication
```

Gate-owning application service shared by gRPC and Brain-local callers.

## `contextunity.brain.udb_application.UdbApplication`

Path: `services/brain/src/contextunity/brain/udb_application.py`

### Function `get_debug_case`

```python
get_debug_case(*, tenant_id: str, case_id: UUID) -> DebugCase | None
```

### Function `get_debug_case_detail`

```python
get_debug_case_detail(*, tenant_id: str, case_id: UUID, history_limit: int) -> DebugCaseDetail | None
```

### Function `query_debug_cases`

```python
query_debug_cases(*, tenant_id: str, query: DebugCaseQuery, recurring_only: bool = False) -> list[DebugCase]
```

### Function `reopen_debug_case`

```python
reopen_debug_case(*, tenant_id: str, command: ReopenDebugCase) -> DebugCase
```

### Function `report_fault_occurrence`

```python
report_fault_occurrence(occurrence: FaultOccurrence) -> DebugCase
```

### Function `report_mitigation_attempt`

```python
report_mitigation_attempt(*, tenant_id: str, attempt: MitigationAttempt) -> DebugCase
```

### Function `report_recovery_evidence`

```python
report_recovery_evidence(*, tenant_id: str, evidence: RecoveryEvidence) -> DebugCase
```

### Function `resolve_debug_case`

```python
resolve_debug_case(*, tenant_id: str, command: ResolveDebugCase) -> DebugCase
```

## `contextunity.brain.udb_reporter`

Path: `services/brain/src/contextunity/brain/udb_reporter.py`

Brain-local, non-recursive UDB reporting for proven negative paths.

### Class `BrainUdbReporter`

```python
class BrainUdbReporter
```

Direct Brain-local reporter with sanitized, non-recursive failure handling.

## `contextunity.brain.udb_reporter.BrainUdbReporter`

Path: `services/brain/src/contextunity/brain/udb_reporter.py`

### Function `report_embedding_provider_failure`

```python
report_embedding_provider_failure(*, tenant_id: str, job_id: str, lease_id: str) -> None
```

Record one failed embedding provider attempt without embedding content.
