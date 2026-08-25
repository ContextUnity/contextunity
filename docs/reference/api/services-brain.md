# ContextBrain

Generated from Python AST and docstrings with Griffe.

Component: `services-brain`
Package: `contextunity.brain`
Code path: `services/brain`
Role: Memory service: knowledge, graph, episodic/user facts, Blackboard, traces, storage backends.

Modules: `381`
Public classes/functions/methods: `1034`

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

## `contextunity.brain._cell_edge_batch_decisions`

Path: `services/brain/src/contextunity/brain/_cell_edge_batch_decisions.py`

Atomic CellEdge batch rejection and duplicate-decision helpers.

### Function `create_duplicate_faults`

```python
create_duplicate_faults(request: CreateCellEdgesInput) -> dict[int, CellEdgeFaultCode]
```

### Function `reject_batch`

```python
reject_batch(*, count: int, code: CellEdgeFaultCode, offending_indices: frozenset[int] | None = None) -> CellEdgeBatchResult
```

Build an all-or-nothing external fault without leaking sibling state.

### Function `reject_batch_faults`

```python
reject_batch_faults(*, count: int, faults: dict[int, CellEdgeFaultCode]) -> CellEdgeBatchResult
```

Preserve every independently established item fault in an atomic rejection.

### Function `revise_duplicate_faults`

```python
revise_duplicate_faults(request: ReviseCellEdgesInput) -> dict[int, CellEdgeFaultCode]
```

## `contextunity.brain._cell_edge_contracts`

Path: `services/brain/src/contextunity/brain/_cell_edge_contracts.py`

Brain-private CellEdge policy, authority, and storage contracts.

### Class `CellEdgeAuthority`

```python
class CellEdgeAuthority
```

Verified request identity after token/project binding.

### Class `CellEdgePolicySettings`

```python
class CellEdgePolicySettings
```

Resolved operator policy captured once by the Brain service.

### Class `CellEdgeStoragePort`

```python
class CellEdgeStoragePort
```

Closed Brain-private port implemented by both persistence backends.

### Class `DocumentGraphCellEdgeAuthority`

```python
class DocumentGraphCellEdgeAuthority
```

Locked private source authority accepted only by graph publication.

### Class `PreparedDocumentGraphCellEdgeCommand`

```python
class PreparedDocumentGraphCellEdgeCommand
```

Immutable document-graph command accepted before storage opens its transaction.

### Class `PreparedDocumentGraphCellEdgeMutation`

```python
class PreparedDocumentGraphCellEdgeMutation
```

Frozen value-only projection of one canonical derived-graph mutation.

## `contextunity.brain._cell_edge_contracts.CellEdgeStoragePort`

Path: `services/brain/src/contextunity/brain/_cell_edge_contracts.py`

### Function `create_cell_edges`

```python
create_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None, request: CreateCellEdgesInput) -> CellEdgeBatchResult
```

Atomically create validated logical heads and initial revisions.

### Function `create_prepared_document_graph_cell_edges_in_transaction`

```python
create_prepared_document_graph_cell_edges_in_transaction(*, transaction: object, prepared: PreparedDocumentGraphCellEdgeCommand, receipt: DerivedDocumentGraphCellReceipt) -> CellEdgeBatchResult
```

Create prepared document-graph edges against canonical insertion results.

### Function `revise_cell_edges`

```python
revise_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None, request: ReviseCellEdgesInput, allowed_relations: tuple[CellRelation, ...]) -> CellEdgeBatchResult
```

Atomically append revisions only for relations allowed at commit time.

### Function `traverse_cell_graph`

```python
traverse_cell_graph(*, authorized_scope: AuthorizedSearchScope, project_id: str | None, request: TraverseCellGraphInput, allowed_relations: tuple[CellRelation, ...]) -> CellGraphTraversal
```

Return only tenant/scope-authorized current topology.

### Function `validate_cell_edge_endpoints`

```python
validate_cell_edge_endpoints(*, tenant_id: str, user_id: str | None, endpoint_pairs: tuple[tuple[UUID, UUID], ...]) -> tuple[bool, ...]
```

Return one non-oracular visibility bit for each endpoint pair.

### Function `validate_cell_edge_evidence`

```python
validate_cell_edge_evidence(*, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...]) -> bool
```

Return one non-oracular validity bit for every evidence reference.

### Function `validate_cell_edge_revision_targets`

```python
validate_cell_edge_revision_targets(*, tenant_id: str, user_id: str | None, edge_ids: tuple[UUID, ...]) -> tuple[bool, ...]
```

Return one non-oracular edge-and-endpoint visibility bit per edge.

## `contextunity.brain._cell_edge_contracts.PreparedDocumentGraphCellEdgeCommand`

Path: `services/brain/src/contextunity/brain/_cell_edge_contracts.py`

### Function `from_preflight`

```python
from_preflight(*, authority: DocumentGraphCellEdgeAuthority, request: CreateCellEdgesInput) -> 'PreparedDocumentGraphCellEdgeCommand'
```

Deep-copy all mutable public inputs into frozen command values.

## `contextunity.brain._cell_edge_contracts.PreparedDocumentGraphCellEdgeMutation`

Path: `services/brain/src/contextunity/brain/_cell_edge_contracts.py`

### Function `create_mutation`

```python
create_mutation() -> CreateCellEdgeMutation
```

Return a fresh public-model projection without exposing prepared state.

## `contextunity.brain._cell_edge_use_case`

Path: `services/brain/src/contextunity/brain/_cell_edge_use_case.py`

Brain-owned CellEdge lifecycle policy implementation.

### Class `CellEdgeUseCase`

```python
class CellEdgeUseCase
```

One policy owner shared by public handlers and private ingestion.

## `contextunity.brain._cell_edge_use_case.CellEdgeUseCase`

Path: `services/brain/src/contextunity/brain/_cell_edge_use_case.py`

### Function `create`

```python
create(*, authority: CellEdgeAuthority, request: CreateCellEdgesInput) -> CellEdgeBatchResult
```

### Function `prepare_document_graph_create`

```python
prepare_document_graph_create(*, authority: object, request: CreateCellEdgesInput) -> PreparedDocumentGraphCellEdgeCommand
```

Freeze the only supported derived-graph edge command before persistence.

### Function `revise`

```python
revise(*, authority: CellEdgeAuthority, request: ReviseCellEdgesInput) -> CellEdgeBatchResult
```

### Function `traverse`

```python
traverse(*, authority: CellEdgeAuthority, authorized_scope: AuthorizedSearchScope, request: TraverseCellGraphInput) -> CellGraphTraversal
```

### Function `validate_create`

```python
validate_create(*, authority: CellEdgeAuthority, request: CreateCellEdgesInput) -> CellEdgeBatchResult | None
```

Run the public create-command gate before canonical storage mutation.

## `contextunity.brain.cell_confidence`

Path: `services/brain/src/contextunity/brain/cell_confidence.py`

Source-type confidence caps for canonical BrainCells (Phase 3 M01).

### Function `cap_confidence`

```python
cap_confidence(source_type: str, confidence: float) -> float
```

Clamp confidence to the cap for ``source_type`` (anti-theater rule).

## `contextunity.brain.cell_edges`

Path: `services/brain/src/contextunity/brain/cell_edges.py`

Brain-owned CellEdge policy and lifecycle use case.

## `contextunity.brain.cli`

Path: `services/brain/src/contextunity/brain/cli.py`

contextunity.brain CLI entry point.

### Function `main`

```python
main(ctx: typer.Context)
```

CLI entry point. Backwards-compatible argument routing.

### Function `publish_ingestion`

```python
publish_ingestion(assets_root: Path = typer.Option(..., exists=True, file_okay=False, resolve_path=True), tenant_id: str = typer.Option(...), project_id: str = typer.Option(...), scope_path: str | None = typer.Option(None), bearer_credential: str = typer.Option('brain_ingestion_service_bearer')) -> None
```

Publish complete admitted private-ingestion artifacts through Brain.

### Function `serve`

```python
serve()
```

Start the gRPC service.

## `contextunity.brain.core`

Path: `services/brain/src/contextunity/brain/core/__init__.py`

Core configuration and shared primitives for :mod:`contextunity.brain`.

## `contextunity.brain.core.config`

Path: `services/brain/src/contextunity/brain/core/config/__init__.py`

Modular configuration system for contextunity.brain.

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

### Class `CellEdgesConfig`

```python
class CellEdgesConfig
```

Operator-owned gate and bounded policy for revisioned CellEdges.

### Class `EmbeddingEnrichmentConfig`

```python
class EmbeddingEnrichmentConfig
```

Bounded, operator-controlled asynchronous embedding settings.

### Class `GraphEnrichmentConfig`

```python
class GraphEnrichmentConfig
```

C0 operator policy for private revision-bound graph enrichment only.

### Class `SearchCellsConfig`

```python
class SearchCellsConfig
```

Brain-owned gate and descendant-depth cap for canonical SearchCells.

### Class `SourceLifecycleConfig`

```python
class SourceLifecycleConfig
```

C0 bounds and purge gate for the canonical source aggregate.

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

## `contextunity.brain.core.config.main.CellEdgesConfig`

Path: `services/brain/src/contextunity/brain/core/config/main.py`

### Function `validate_relation_allowlist`

```python
validate_relation_allowlist() -> CellEdgesConfig
```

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

### Class `CellEdgeRevisionConflictError`

```python
class CellEdgeRevisionConflictError
```

A concurrent head advance invalidated a revision compare-and-swap.

### Class `CellEdgeUnavailableError`

```python
class CellEdgeUnavailableError
```

CellEdge traversal was rejected by the Brain-owned rollout policy.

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

### Class `SourceLifecycleStateError`

```python
class SourceLifecycleStateError
```

A source transition is forbidden from its persisted lifecycle state.

### Class `SourceOperationConflictError`

```python
class SourceOperationConflictError
```

An operation UUID was replayed with different canonical command bytes.

### Class `StaleSourceRevisionError`

```python
class StaleSourceRevisionError
```

A source transition did not name the exact current revision.

### Class `SynapseDataContractError`

```python
class SynapseDataContractError
```

Persisted BrainSynapse data violates its canonical public contract.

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

## `contextunity.brain.core.types`

Path: `services/brain/src/contextunity/brain/core/types.py`

Core type definitions and utilities for contextunity.brain.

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

## `contextunity.brain.graph_enrichment`

Path: `services/brain/src/contextunity/brain/graph_enrichment/__init__.py`

Private revision-bound document graph enrichment contracts.

## `contextunity.brain.graph_enrichment._canonical`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_canonical.py`

Private RFC 8785 serialization for closed graph-enrichment values.

### Function `canonical_json_bytes`

```python
canonical_json_bytes(value: JsonValue) -> bytes
```

Serialize a JSON value as RFC 8785 canonical UTF-8 bytes.

## `contextunity.brain.graph_enrichment._models`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

Closed private contracts for revision-bound document graph enrichment.

### Class `DerivedDocumentGraphBatch`

```python
class DerivedDocumentGraphBatch
```

Complete deterministic extractor output for one exact snapshot.

### Class `DerivedDocumentGraphCellReceipt`

```python
class DerivedDocumentGraphCellReceipt
```

Immutable persisted Cell receipt consumed by the publication edge seam.

### Class `DerivedDocumentGraphCellReceiptItem`

```python
class DerivedDocumentGraphCellReceiptItem
```

One exact Cell identity returned by canonical derived-cell insertion.

### Class `DerivedDocumentGraphEdge`

```python
class DerivedDocumentGraphEdge
```

Closed adjacent source-local edge descriptor.

### Class `DerivedDocumentGraphNode`

```python
class DerivedDocumentGraphNode
```

Closed derived Cell descriptor for one immutable snapshot member.

### Class `GraphEnrichmentClaim`

```python
class GraphEnrichmentClaim
```

One claimed job and its exact lease fence.

### Class `GraphEnrichmentJob`

```python
class GraphEnrichmentJob
```

Private fenced state for a single exact source snapshot.

### Class `GraphEnrichmentJobRef`

```python
class GraphEnrichmentJobRef
```

Private durable semantic identity for a graph-enrichment job.

### Class `GraphEnrichmentLease`

```python
class GraphEnrichmentLease
```

Private claimant fence for one graph-enrichment job.

### Class `GraphEnrichmentRequest`

```python
class GraphEnrichmentRequest
```

Private enqueue request bound to one immutable snapshot.

### Class `GraphEnrichmentTransition`

```python
class GraphEnrichmentTransition
```

One lease-fenced terminal or publication progress transition.

### Class `ImmutableSourceRevisionSnapshot`

```python
class ImmutableSourceRevisionSnapshot
```

Locked source revision and its canonical manifest projection.

### Class `SnapshotMember`

```python
class SnapshotMember
```

One exact lifecycle manifest member in persisted ordinal order.

### Function `document_graph_batch_canonical_bytes`

```python
document_graph_batch_canonical_bytes(*, tenant_id: str, source_id: UUID, source_revision_id: UUID, snapshot_digest: str, nodes: tuple[DerivedDocumentGraphNode, ...], edges: tuple[DerivedDocumentGraphEdge, ...]) -> bytes
```

Return the v1 batch bytes before its derived byte-count field is added.

### Function `graph_enrichment_semantic_commitment_bytes`

```python
graph_enrichment_semantic_commitment_bytes(*, request: GraphEnrichmentRequest) -> bytes
```

Return the exact JCS commitment for a durable enqueue identity.

### Function `graph_enrichment_semantic_digest`

```python
graph_enrichment_semantic_digest(*, request: GraphEnrichmentRequest) -> str
```

Bind durable identity to the fixed extractor and exact snapshot.

### Function `graph_source_owner_eligibility`

```python
graph_source_owner_eligibility(owner: str | None) -> GraphSourceOwnerEligibility
```

Classify whether a source owner may trigger graph work.

### Function `has_concrete_graph_source_owner`

```python
has_concrete_graph_source_owner(owner: str | None) -> bool
```

Return whether a source owner can safely authorize graph publication.

### Function `has_concrete_graph_tenant`

```python
has_concrete_graph_tenant(tenant_id: str) -> bool
```

Return whether a tenant identity can address graph-job storage.

### Function `has_valid_graph_enrichment_semantic_identity`

```python
has_valid_graph_enrichment_semantic_identity(ref: GraphEnrichmentJobRef) -> bool
```

Validate that a durable job receipt names its own semantic commitment.

## `contextunity.brain.graph_enrichment._models.DerivedDocumentGraphBatch`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

### Function `batch_digest`

```python
batch_digest() -> str
```

### Function `canonical_bytes`

```python
canonical_bytes() -> bytes
```

### Function `validate_canonical_shape`

```python
validate_canonical_shape() -> Self
```

## `contextunity.brain.graph_enrichment._models.DerivedDocumentGraphCellReceipt`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

### Function `validate_exact_cells`

```python
validate_exact_cells() -> Self
```

## `contextunity.brain.graph_enrichment._models.DerivedDocumentGraphEdge`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

### Function `validate_contract`

```python
validate_contract() -> Self
```

## `contextunity.brain.graph_enrichment._models.GraphEnrichmentJob`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

### Function `validate_state_shape`

```python
validate_state_shape() -> Self
```

## `contextunity.brain.graph_enrichment._models.GraphEnrichmentTransition`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

### Function `reject_published_state`

```python
reject_published_state(value: object) -> object
```

### Function `validate_error_shape`

```python
validate_error_shape() -> Self
```

## `contextunity.brain.graph_enrichment._models.ImmutableSourceRevisionSnapshot`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

### Function `canonical_bytes`

```python
canonical_bytes() -> bytes
```

### Function `snapshot_digest`

```python
snapshot_digest() -> str
```

### Function `validate_members`

```python
validate_members() -> Self
```

## `contextunity.brain.graph_enrichment._models.SnapshotMember`

Path: `services/brain/src/contextunity/brain/graph_enrichment/_models.py`

### Function `validate_integrity`

```python
validate_integrity() -> Self
```

## `contextunity.brain.graph_enrichment.errors`

Path: `services/brain/src/contextunity/brain/graph_enrichment/errors.py`

Closed private failure vocabulary for document graph enrichment.

### Class `DocumentGraphAuthorityRejected`

```python
class DocumentGraphAuthorityRejected
```

### Class `GraphEnrichmentBatchRejected`

```python
class GraphEnrichmentBatchRejected
```

### Class `GraphEnrichmentDisabled`

```python
class GraphEnrichmentDisabled
```

### Class `GraphEnrichmentError`

```python
class GraphEnrichmentError
```

Base class for the closed Brain-private graph failure vocabulary.

### Class `GraphEnrichmentExtractorRejected`

```python
class GraphEnrichmentExtractorRejected
```

### Class `GraphEnrichmentLeaseLost`

```python
class GraphEnrichmentLeaseLost
```

### Class `GraphEnrichmentOperationConflict`

```python
class GraphEnrichmentOperationConflict
```

### Class `GraphEnrichmentPublicationFailed`

```python
class GraphEnrichmentPublicationFailed
```

### Class `GraphEnrichmentRetryExhausted`

```python
class GraphEnrichmentRetryExhausted
```

### Class `GraphEnrichmentSemanticConflict`

```python
class GraphEnrichmentSemanticConflict
```

### Class `GraphEnrichmentSnapshotRejected`

```python
class GraphEnrichmentSnapshotRejected
```

### Class `GraphEnrichmentSourceNotCurrent`

```python
class GraphEnrichmentSourceNotCurrent
```

### Function `durable_graph_enrichment_error_code`

```python
durable_graph_enrichment_error_code(error: GraphEnrichmentError) -> GraphEnrichmentErrorCode
```

Derive a persisted failure code only from a closed typed error.

## `contextunity.brain.graph_enrichment.extractor`

Path: `services/brain/src/contextunity/brain/graph_enrichment/extractor.py`

Deterministic local ``document_graph/v1`` extraction.

### Function `extract_document_graph`

```python
extract_document_graph(*, snapshot: ImmutableSourceRevisionSnapshot, config: GraphEnrichmentConfig) -> DerivedDocumentGraphBatch
```

Transform one locked snapshot without I/O, selection, or truncation.

### Function `validate_document_graph_batch`

```python
validate_document_graph_batch(*, snapshot: ImmutableSourceRevisionSnapshot, batch: DerivedDocumentGraphBatch, config: GraphEnrichmentConfig) -> None
```

Reject any batch that is not the one deterministic output for its snapshot.

## `contextunity.brain.graph_enrichment.publication`

Path: `services/brain/src/contextunity/brain/graph_enrichment/publication.py`

Private composition seam for atomic revision-bound graph publication.

### Class `DocumentGraphCellEdgeAuthorityResolver`

```python
class DocumentGraphCellEdgeAuthorityResolver
```

Derive the sole graph-writer authority from one locked source snapshot.

### Class `DocumentGraphPublicationPort`

```python
class DocumentGraphPublicationPort
```

Composition-only adapter that preserves locked source authority at commit.

### Function `document_graph_edge_request`

```python
document_graph_edge_request(*, batch: DerivedDocumentGraphBatch) -> CreateCellEdgesInput
```

Project only canonical deterministic derived edges into the CellEdge command form.

## `contextunity.brain.graph_enrichment.publication.DocumentGraphCellEdgeAuthorityResolver`

Path: `services/brain/src/contextunity/brain/graph_enrichment/publication.py`

### Function `resolve`

```python
resolve(*, snapshot: ImmutableSourceRevisionSnapshot) -> DocumentGraphCellEdgeAuthority
```

## `contextunity.brain.graph_enrichment.publication.DocumentGraphPublicationPort`

Path: `services/brain/src/contextunity/brain/graph_enrichment/publication.py`

### Function `publish_fenced_in_transaction`

```python
publish_fenced_in_transaction(*, snapshot: ImmutableSourceRevisionSnapshot, batch: DerivedDocumentGraphBatch, lease: GraphEnrichmentLease) -> GraphEnrichmentDisabled | None
```

## `contextunity.brain.graph_enrichment.runner`

Path: `services/brain/src/contextunity/brain/graph_enrichment/runner.py`

Bounded Brain-owned execution for private document graph enrichment.

### Class `GraphEnrichmentRunner`

```python
class GraphEnrichmentRunner
```

Run a bounded tenant sweep under durable lease and publication fences.

## `contextunity.brain.graph_enrichment.runner.GraphEnrichmentRunner`

Path: `services/brain/src/contextunity/brain/graph_enrichment/runner.py`

### Function `run_once`

```python
run_once(stop: asyncio.Event | None = None) -> None
```

Claim at most the configured global concurrency across configured tenants.

### Function `serve`

```python
serve(stop: asyncio.Event, *, interval_seconds: float = 1.0) -> None
```

Sweep until the server-owned stop signal is set.

## `contextunity.brain.ingestion`

Path: `services/brain/src/contextunity/brain/ingestion/__init__.py`

Generic private ingestion pipeline and source-normalisation helpers.

## `contextunity.brain.ingestion.config`

Path: `services/brain/src/contextunity/brain/ingestion/config.py`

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
get_assets_paths(config: IngestionConfig | None = None) -> dict[str, Path]
```

Get standardized asset paths from configuration.

### Function `get_plugin_source_dir`

```python
get_plugin_source_dir(plugin_type: str, config: IngestionConfig | None = None, plugin_instance: IngestionPluginWithSourceDir | None = None) -> Path
```

Get source directory for a specific plugin type.

### Function `load_config`

```python
load_config(config_path: Path | None = None, *, force: bool = False) -> IngestionConfig
```

Load configuration from TOML file (cached).

## `contextunity.brain.ingestion.core`

Path: `services/brain/src/contextunity/brain/ingestion/core/__init__.py`

Core ingestion pipeline components.

## `contextunity.brain.ingestion.core.batch`

Path: `services/brain/src/contextunity/brain/ingestion/core/batch.py`

Unified batch processing utilities for LLM operations.

### Class `BatchResult`

```python
class BatchResult
```

Result of batch processing with success/failure tracking.

### Function `batch_transform`

```python
batch_transform(items: Sequence[T], *, core_cfg: BrainConfig, prompt_builder: Callable[[list[tuple[int, T]]], str], result_parser: Callable[[str, int], R | None], batch_size: int = 50, model: str | None = None, label: str = 'items') -> dict[int, R]
```

Batch transform items, returning dict of index -> result.

### Function `batch_validate`

```python
batch_validate(items: Sequence[T], *, core_cfg: BrainConfig, prompt_builder: Callable[[list[tuple[int, T]]], str], batch_size: int = 50, model: str | None = None, parse_decision: Callable[[str], bool] = lambda s: 'VALUABLE' in s.upper(), on_error: str = 'keep', label: str = 'items') -> set[int]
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

## `contextunity.brain.ingestion.core.batch.BatchResult`

Path: `services/brain/src/contextunity/brain/ingestion/core/batch.py`

### Function `get`

```python
get(idx: int, default: T | None = None) -> T | None
```

Get result by original index.

## `contextunity.brain.ingestion.core.constants`

Path: `services/brain/src/contextunity/brain/ingestion/core/constants.py`

Named constants for ingestion pipeline.

## `contextunity.brain.ingestion.core.loaders`

Path: `services/brain/src/contextunity/brain/ingestion/core/loaders.py`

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
iter_files(directory: Path, *, extensions: tuple[str, ...] = ('.txt', '.md'), recursive: bool = False, skip_hidden: bool = True) -> Iterator[Path]
```

Iterate over files matching extensions in directory.

### Function `load_text_files`

```python
load_text_files(directory: Path, *, extensions: tuple[str, ...] = ('.txt', '.md'), transform: Callable[[LoadedFile], LoadedFile | None] | None = None) -> list[LoadedFile]
```

Load all text files from directory.

### Function `read_text_file`

```python
read_text_file(path: Path, *, encodings: tuple[str, ...] = ('utf-8', 'cp1252', 'latin-1')) -> LoadedFile | None
```

Read text file with encoding fallback.

## `contextunity.brain.ingestion.core.plugins`

Path: `services/brain/src/contextunity/brain/ingestion/core/plugins.py`

Source-normalisation plugin contract for the private ingestion pipeline.

### Class `IngestionPlugin`

```python
class IngestionPlugin
```

Abstract base class for ingestion plugins.

## `contextunity.brain.ingestion.core.plugins.IngestionPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/core/plugins.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Scans the assets directory and loads raw content.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[[str], TaxonomyEnrichmentResult], *, taxonomy_path: Path | None = None, config: IngestionConfig | None = None, core_cfg: BrainConfig | None = None) -> list[ShadowRecord]
```

Chunks the raw data and transforms it into ShadowRecords.

## `contextunity.brain.ingestion.core.prompts`

Path: `services/brain/src/contextunity/brain/ingestion/core/prompts.py`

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

## `contextunity.brain.ingestion.core.registry`

Path: `services/brain/src/contextunity/brain/ingestion/core/registry.py`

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

## `contextunity.brain.ingestion.core.types`

Path: `services/brain/src/contextunity/brain/ingestion/core/types.py`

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

### Class `TaxonomyEnrichmentResult`

```python
class TaxonomyEnrichmentResult
```

Result of taxonomy-only enrichment used during ingestion.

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

## `contextunity.brain.ingestion.core.utils`

Path: `services/brain/src/contextunity/brain/ingestion/core/utils.py`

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

### Function `get_taxonomy_enrichment`

```python
get_taxonomy_enrichment(*, text: str, enrichment_func: Callable[[str], TaxonomyEnrichmentResult]) -> tuple[list[str], str, list[str]]
```

Normalize taxonomy enrichment to keywords, summary, and parent categories.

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

### Function `load_taxonomy`

```python
load_taxonomy(taxonomy_path: Path) -> StructData
```

Load the required taxonomy document for a shadow-record run.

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
parallel_map(items: Iterable[T], fn: Callable[[T], R], *, workers: int, ordered: bool = False, swallow_exceptions: bool = True) -> list[R | None]
```

Run fn(item) across items with bounded parallelism.

### Function `parse_tsv_line`

```python
parse_tsv_line(line: str) -> list[str]
```

Split TSV line, handling both real tabs and literal '<TAB>'.

### Function `resolve_workers`

```python
resolve_workers(*, config: IngestionConfig, workers: int | None) -> int
```

Resolve requested worker count.

### Function `strip_markdown_from_text`

```python
strip_markdown_from_text(text: str) -> str
```

Strip markdown formatting from text (headers, bold, italic, etc.).

## `contextunity.brain.ingestion.plugins`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/__init__.py`

Ingestion plugins for various content types.

## `contextunity.brain.ingestion.plugins.book`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/__init__.py`

Book plugin components.

## `contextunity.brain.ingestion.plugins.book.analyzer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/analyzer.py`

Book analysis component for Book plugin.

### Class `BookAnalyzer`

```python
class BookAnalyzer
```

Handles batch analysis and chunking of book content.

## `contextunity.brain.ingestion.plugins.book.analyzer.BookAnalyzer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/analyzer.py`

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

## `contextunity.brain.ingestion.plugins.book.extractor`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/extractor.py`

PDF extraction component for Book plugin.

### Class `PDFExtractor`

```python
class PDFExtractor
```

Handles PDF parsing and table of contents extraction.

## `contextunity.brain.ingestion.plugins.book.extractor.PDFExtractor`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/extractor.py`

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

## `contextunity.brain.ingestion.plugins.book.normalizer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/normalizer.py`

Content normalization component for Book plugin.

### Class `ContentNormalizer`

```python
class ContentNormalizer
```

Handles text cleaning and normalization for book content.

## `contextunity.brain.ingestion.plugins.book.normalizer.ContentNormalizer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/normalizer.py`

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

## `contextunity.brain.ingestion.plugins.book.plugin`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/plugin.py`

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

## `contextunity.brain.ingestion.plugins.book.plugin.BookPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/plugin.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load PDF files using PyMuPDF TOC for chapter extraction and pymupdf4llm for content.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[[str], TaxonomyEnrichmentResult], taxonomy_path: Path | None = None, config: IngestionConfig | None = None, core_cfg: BrainConfig | None = None, **kwargs: object) -> list[ShadowRecord]
```

Transform book data by chunking within chapters (by paragraphs, avoid mid-sentence breaks).

## `contextunity.brain.ingestion.plugins.book.transformer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/transformer.py`

Main Book transformer that orchestrates all book processing components.

### Class `BookTransformer`

```python
class BookTransformer
```

Main book transformer that orchestrates all book processing.

## `contextunity.brain.ingestion.plugins.book.transformer.BookTransformer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/book/transformer.py`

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

## `contextunity.brain.ingestion.plugins.qa`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/__init__.py`

QA plugin components.

## `contextunity.brain.ingestion.plugins.qa.analyzer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/analyzer.py`

Question analysis component for QA plugin.

### Class `QuestionAnalyzer`

```python
class QuestionAnalyzer
```

Handles question extraction, validation, and analysis.

## `contextunity.brain.ingestion.plugins.qa.analyzer.QuestionAnalyzer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/analyzer.py`

### Function `analyze_segments_batch`

```python
analyze_segments_batch(chunks: list[JsonDict]) -> dict[int, dict[str, str]]
```

Analyze conversation segments in batch using LLM.

## `contextunity.brain.ingestion.plugins.qa.plugin`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/plugin.py`

Q&A ingestion plugin for conversational transcripts.

### Class `QAPlugin`

```python
class QAPlugin
```

Plugin for processing conversational Q&A transcripts with speaker identification.

## `contextunity.brain.ingestion.plugins.qa.plugin.QAPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/plugin.py`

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
transform(data: list[RawData], enrichment_func: Callable[[str], TaxonomyEnrichmentResult], taxonomy_path: Path | None = None, config: IngestionConfig | None = None, core_cfg: BrainConfig | None = None, **kwargs: object) -> list[ShadowRecord]
```

Transform conversational transcripts into Q&A chunks.

## `contextunity.brain.ingestion.plugins.qa.speaker`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/speaker.py`

Speaker processing component for QA plugin.

### Class `SpeakerProcessor`

```python
class SpeakerProcessor
```

Handles speaker detection and conversation segmentation.

## `contextunity.brain.ingestion.plugins.qa.speaker.SpeakerProcessor`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/speaker.py`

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

## `contextunity.brain.ingestion.plugins.qa.taxonomy_mapper`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/taxonomy_mapper.py`

Taxonomy mapping component for QA plugin.

### Class `TaxonomyMapper`

```python
class TaxonomyMapper
```

Handles mapping of content to taxonomy categories.

## `contextunity.brain.ingestion.plugins.qa.taxonomy_mapper.TaxonomyMapper`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/taxonomy_mapper.py`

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

## `contextunity.brain.ingestion.plugins.qa.transformer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/transformer.py`

Main QA transformer that orchestrates all QA processing components.

### Class `QATransformer`

```python
class QATransformer
```

Main QA transformer that orchestrates all QA processing.

## `contextunity.brain.ingestion.plugins.qa.transformer.QATransformer`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/qa/transformer.py`

### Function `transform_content`

```python
transform_content(content: str, taxonomy: StructData | None = None, *, session_title: str = '') -> list[JsonDict]
```

Transform raw QA content into structured Q&A pairs.

## `contextunity.brain.ingestion.plugins.text`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/text.py`

Generic text/knowledge ingestion plugin.

### Class `TextPlugin`

```python
class TextPlugin
```

Plugin for processing generic text/knowledge files.

## `contextunity.brain.ingestion.plugins.text.TextPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/text.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load .txt or .md files as-is.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[[str], TaxonomyEnrichmentResult], taxonomy_path: Path | None = None, config: IngestionConfig | None = None, **kwargs: object) -> list[ShadowRecord]
```

Transform text data with taxonomy term matching for enhanced retrieval.

## `contextunity.brain.ingestion.plugins.video`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/video.py`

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

## `contextunity.brain.ingestion.plugins.video.VideoPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/video.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load video transcripts from JSON files or youtube_transcript_api format.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[[str], TaxonomyEnrichmentResult], taxonomy_path: Path | None = None, config: IngestionConfig | None = None, core_cfg: BrainConfig | None = None, **kwargs: object) -> list[ShadowRecord]
```

Transform video data using sliding window chunking.

## `contextunity.brain.ingestion.plugins.web`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/web.py`

Web content ingestion plugin.

### Class `WebPlugin`

```python
class WebPlugin
```

Plugin for processing web content.

## `contextunity.brain.ingestion.plugins.web.WebPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/plugins/web.py`

### Function `load`

```python
load(assets_path: str, config: IngestionConfig | None = None) -> list[RawData]
```

Load web content from multiple supported formats.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[[str], TaxonomyEnrichmentResult], taxonomy_path: Path | None = None, config: IngestionConfig | None = None, core_cfg: BrainConfig | None = None, **kwargs: object) -> list[ShadowRecord]
```

Transform web data using standard text splitting with taxonomy keywords.

## `contextunity.brain.ingestion.processors`

Path: `services/brain/src/contextunity/brain/ingestion/processors/__init__.py`

Processors for ingestion pipeline.

### Function `generate_persona_profile`

```python
generate_persona_profile(all_data: list[RawData], output_path: Path, *, core_cfg: BrainConfig, persona_name: str = 'Speaker Name', bio_text: str | None = None, sample_count: int = 50, max_chars_per_sample: int = 500, max_output_tokens: int = 8192) -> None
```

Lazy import wrapper to avoid circular imports at module import time.

## `contextunity.brain.ingestion.processors.style`

Path: `services/brain/src/contextunity/brain/ingestion/processors/style.py`

Style processor for persona profile generation.

### Function `generate_persona_profile`

```python
generate_persona_profile(all_data: list[RawData], output_path: Path, *, core_cfg: BrainConfig, persona_name: str = 'Speaker Name', bio_text: str | None = None, sample_count: int = 50, max_chars_per_sample: int = 500, max_output_tokens: int = 8192) -> None
```

Generate a persona system instruction from content samples.

## `contextunity.brain.ingestion.processors.taxonomy`

Path: `services/brain/src/contextunity/brain/ingestion/processors/taxonomy/__init__.py`

Taxonomy ingestion helpers (sampling, triage, guided extraction).

## `contextunity.brain.ingestion.processors.taxonomy.common`

Path: `services/brain/src/contextunity/brain/ingestion/processors/taxonomy/common.py`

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

## `contextunity.brain.ingestion.processors.taxonomy.sampling`

Path: `services/brain/src/contextunity/brain/ingestion/processors/taxonomy/sampling.py`

Module providing Module docstring is missing capabilities.

### Function `collect_clean_text_samples_from_dir`

```python
collect_clean_text_samples_from_dir(*, clean_text_dir: Path, config: IngestionConfig, max_samples: int) -> list[TaxonomySample]
```

Pass A: deterministic, doc-aware sampling from CleanText JSONL files.

## `contextunity.brain.ingestion.processors.taxonomy_builder`

Path: `services/brain/src/contextunity/brain/ingestion/processors/taxonomy_builder.py`

Taxonomy builder (CleanText -> taxonomy.json).

### Function `build_taxonomy`

```python
build_taxonomy(source_root: Path, output_path: Path, config: IngestionConfig, core_cfg: BrainConfig, *, force_rebuild: bool = False, workers: int = 4) -> JsonDict
```

Build taxonomy from CleanText samples.

## `contextunity.brain.ingestion.protocols`

Path: `services/brain/src/contextunity/brain/ingestion/protocols.py`

Protocol surfaces for optional third-party ingestion dependencies.

### Function `bs4_parse`

```python
bs4_parse(html: str) -> _HtmlSoup
```

Parse HTML with BeautifulSoup when ``bs4`` is installed.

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

Open a PDF via PyMuPDF through a narrowed dynamic-import boundary.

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

### Function `import_module_object`

```python
import_module_object(name: str) -> object
```

Load a module through a narrowed dynamic-import boundary.

### Function `pymupdf4llm_to_markdown`

```python
pymupdf4llm_to_markdown(path: str | Path, **kwargs: object) -> str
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

## `contextunity.brain.ingestion.publication_receipts`

Path: `services/brain/src/contextunity/brain/ingestion/publication_receipts.py`

Atomic retry receipts for private-ingestion lifecycle publication.

### Class `PublicationReceipt`

```python
class PublicationReceipt
```

## `contextunity.brain.ingestion.publication_receipts.PublicationReceipt`

Path: `services/brain/src/contextunity/brain/ingestion/publication_receipts.py`

### Function `from_result`

```python
from_result(*, identity_hash: str, manifest_hash: str, operation_id: UUID, result: CellSourceResult) -> PublicationReceipt
```

### Function `load`

```python
load(path: Path, *, identity_hash: str) -> PublicationReceipt | None
```

### Function `write`

```python
write(path: Path) -> None
```

## `contextunity.brain.ingestion.publisher`

Path: `services/brain/src/contextunity/brain/ingestion/publisher.py`

Fail-closed publication of admitted private-ingestion artifacts.

### Class `PrivateIngestionClient`

```python
class PrivateIngestionClient
```

### Function `publish_private_ingestion`

```python
publish_private_ingestion(*, assets_root: Path, brain: PrivateIngestionClient, tenant_id: str, user_id: str | None = None, scope_path: str | None = None) -> tuple[CellSourceResult, ...]
```

Validate every staged artifact before publishing complete source groups.

## `contextunity.brain.ingestion.publisher.PrivateIngestionClient`

Path: `services/brain/src/contextunity/brain/ingestion/publisher.py`

### Function `ingest_document`

```python
ingest_document(*, command: CellSourceCommand) -> CellSourceResult
```

## `contextunity.brain.ingestion.settings`

Path: `services/brain/src/contextunity/brain/ingestion/settings.py`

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

### Class `IngestionConfig`

```python
class IngestionConfig
```

Configuration settings for IngestionConfig.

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

### Class `TaxonomySection`

```python
class TaxonomySection
```

Represent and manage Taxonomy Section logic within the system.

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

## `contextunity.brain.ingestion.settings.IngestionConfig`

Path: `services/brain/src/contextunity/brain/ingestion/settings.py`

### Function `assets_paths`

```python
assets_paths() -> dict[str, Path]
```

Assets paths.

## `contextunity.brain.ingestion.stages`

Path: `services/brain/src/contextunity/brain/ingestion/stages/__init__.py`

Composable source-normalisation stages.

## `contextunity.brain.ingestion.stages.enrich`

Path: `services/brain/src/contextunity/brain/ingestion/stages/enrich.py`

Enrichment stage: add NER + keyphrases metadata to CleanText.

### Function `enrich_clean_text`

```python
enrich_clean_text(*, config: IngestionConfig, core_cfg: BrainConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Enrich clean text.

## `contextunity.brain.ingestion.stages.persona`

Path: `services/brain/src/contextunity/brain/ingestion/stages/persona.py`

Stage 1b: CleanText -> persona.txt (optional).

### Function `build_persona`

```python
build_persona(*, config: IngestionConfig, core_cfg: BrainConfig) -> Path | None
```

Build persona.

## `contextunity.brain.ingestion.stages.preprocess`

Path: `services/brain/src/contextunity/brain/ingestion/stages/preprocess.py`

Stage 1: Raw -> CleanText (persisted per source type).

### Function `preprocess_to_clean_text`

```python
preprocess_to_clean_text(*, core_cfg: BrainConfig, config: IngestionConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, Path]
```

Preprocess raw sources into clean_text JSONL per type.

## `contextunity.brain.ingestion.stages.report`

Path: `services/brain/src/contextunity/brain/ingestion/stages/report.py`

Stage: Build ingestion report for taxonomy and shadow artifacts.

### Function `build_ingestion_report`

```python
build_ingestion_report(*, config: IngestionConfig, types: list[str] | None = None) -> Path
```

Build a single JSON report summarizing ingestion artifacts.

## `contextunity.brain.ingestion.stages.store`

Path: `services/brain/src/contextunity/brain/ingestion/stages/store.py`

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

## `contextunity.brain.ingestion.taxonomy_enricher`

Path: `services/brain/src/contextunity/brain/ingestion/taxonomy_enricher.py`

Taxonomy-only enrichment for shadow records.

### Class `TaxonomyEnricher`

```python
class TaxonomyEnricher
```

Project configured taxonomy terms into private shadow-record enrichment.

## `contextunity.brain.ingestion.taxonomy_enricher.TaxonomyEnricher`

Path: `services/brain/src/contextunity/brain/ingestion/taxonomy_enricher.py`

### Function `get_context`

```python
get_context(text_chunk: str) -> TaxonomyEnrichmentResult
```

Return deterministic taxonomy matches without graph neighbors or facts.

## `contextunity.brain.ingestion.utils`

Path: `services/brain/src/contextunity/brain/ingestion/utils/__init__.py`

Ingestion utility modules.

## `contextunity.brain.ingestion.utils.keywords`

Path: `services/brain/src/contextunity/brain/ingestion/utils/keywords.py`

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

## `contextunity.brain.ingestion.utils.llm`

Path: `services/brain/src/contextunity/brain/ingestion/utils/llm.py`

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

## `contextunity.brain.ingestion.utils.records`

Path: `services/brain/src/contextunity/brain/ingestion/utils/records.py`

Record identifiers and text-formatting helpers.

### Function `format_timestamp`

```python
format_timestamp(seconds: float) -> str
```

Format timestamp.

### Function `generate_id`

```python
generate_id(*parts: str) -> str
```

Generate a stable SHA-256 identifier from string parts.

### Function `slugify`

```python
slugify(value: str, max_length: int = 50) -> str
```

Convert string to URL-safe slug.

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

### Class `GetCellPayload`

```python
class GetCellPayload
```

Payload for GetCell RPC.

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
validate_evidence_ref_kinds(refs: list[CanonicalEvidenceRef]) -> list[CanonicalEvidenceRef]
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
normalize_provider_detail_wire(value: object) -> object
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

### Class `SearchEmbeddingResult`

```python
class SearchEmbeddingResult
```

One query vector plus authoritative ranking degradation metadata.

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
build_search_cells_use_case(*, storage: BrainStorageProtocol, embedder: Embedder, bulkhead: SearchCellsBulkhead, config: BrainConfig, embedding_runtime_available: bool = True) -> 'SearchCellsUseCase'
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
embed(query_text: str) -> SearchEmbeddingResult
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

### Function `authorize_scope`

```python
authorize_scope(*, authority: SearchCellsAuthority, tenant_id: str, scope: SearchScope, settings: SearchCellsPolicySettings) -> AuthorizedSearchScope
```

Mint the sole private search-scope capability for a verified caller.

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
embed(query_text: str) -> 'SearchEmbeddingResult'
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

## `contextunity.brain.service._shutdown`

Path: `services/brain/src/contextunity/brain/service/_shutdown.py`

Bounded shutdown ownership for Brain background tasks.

### Class `TaskShutdownTimeout`

```python
class TaskShutdownTimeout
```

An owned task ignored both shutdown deadlines.

### Function `stop_owned_task`

```python
stop_owned_task(task: asyncio.Task[None], *, stop: asyncio.Event | None = None) -> BaseException | None
```

Stop a task cooperatively, then by cancellation, without releasing ownership.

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
run_coroutine_sync(factory: Callable[[], Coroutine[object, object, _T]]) -> _T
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
AdminGetAnalyticsSummary(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Rich analytics summary with per-hour breakdown, token costs, tool usage.

### Function `AdminGetCells`

```python
AdminGetCells(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

List cells with optional tenant/kind filter (cross-tenant).

### Function `AdminGetFilterOptions`

```python
AdminGetFilterOptions(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Distinct filter values from execution traces for admin UI dropdowns.

### Function `AdminGetMemoryLayerStats`

```python
AdminGetMemoryLayerStats(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Cross-tenant memory layer stats.

### Function `AdminGetSessionTraces`

```python
AdminGetSessionTraces(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Fetch all traces for a given session_id (cross-tenant, admin-only).

### Function `AdminGetSystemAnalytics`

```python
AdminGetSystemAnalytics(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Cross-tenant system analytics aggregates.

### Function `AdminGetTraceDetails`

```python
AdminGetTraceDetails(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Get full trace details scoped to the resolved tenant.

### Function `AdminSearchTraces`

```python
AdminSearchTraces(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Cross-tenant trace search using canonical storage-backed filters.

### Function `ListTenants`

```python
ListTenants(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
PruneExpiredBlackboard(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Prune expired Blackboard records for one tenant.

### Function `ReadBlackboard`

```python
ReadBlackboard(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Read blackboard records by UUID(s) — strictly batched.

### Function `WriteBlackboard`

```python
WriteBlackboard(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Write data to the blackboard, return UUID reference.

## `contextunity.brain.service.handlers.cell_edges`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_edges.py`

Canonical CellEdge ContextUnit handlers owned by Brain policy.

### Class `CellEdgeHandlersMixin`

```python
class CellEdgeHandlersMixin
```

Thin gRPC adapters for the Brain-owned revisioned CellEdge use case.

## `contextunity.brain.service.handlers.cell_edges.CellEdgeHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/cell_edges.py`

### Function `CreateCellEdges`

```python
CreateCellEdges(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Decode exactly once, authorize the tenant selector, then create atomically.

### Function `ReviseCellEdges`

```python
ReviseCellEdges(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Decode exactly once, authorize the tenant selector, then revise atomically.

### Function `TraverseCellGraph`

```python
TraverseCellGraph(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Return only current authorized topology; no Cell content is projected.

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
SearchCells(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> AsyncIterator[contextunit_pb2.ContextUnit]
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

### Function `DeleteDocument`

```python
DeleteDocument(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Apply one exact source-head logical deletion through the aggregate owner.

### Function `GetCell`

```python
GetCell(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Get one canonical BrainCell by id.

### Function `IngestDocument`

```python
IngestDocument(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Validate and atomically apply one complete canonical source revision.

### Function `QueryCells`

```python
QueryCells(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> AsyncIterator[contextunit_pb2.ContextUnit]
```

Query canonical BrainCells through bounded direct filters.

### Function `UpsertCell`

```python
UpsertCell(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
MatchDuckDB(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
ClaimCellEmbeddingJobs(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Lease reference-only jobs for a tenant-scoped Worker sweep.

### Function `EmbedClaimedCell`

```python
EmbedClaimedCell(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Generate and persist one vector for a valid lease.

### Function `EnqueueCellEmbedding`

```python
EnqueueCellEmbedding(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Durably enqueue a current cell hash without invoking a provider.

### Function `FailCellEmbeddingJob`

```python
FailCellEmbeddingJob(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Record one terminal failure after Worker retry exhaustion.

### Function `GetCellEmbeddingStatus`

```python
GetCellEmbeddingStatus(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Read truthful status and vector presence for one cell.

### Function `GetEmbeddingCapability`

```python
GetEmbeddingCapability(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
AppendConversationRecord(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Append one immutable tenant/user-scoped conversation record.

### Function `ApplyConversationRetention`

```python
ApplyConversationRetention(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Apply explicit owner retention with immutable evidence fields.

### Function `ApplyExecutionTraceRetention`

```python
ApplyExecutionTraceRetention(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Apply terminal Execution Trace retention without conversation selectors.

### Function `GetConversationHistoryStats`

```python
GetConversationHistoryStats(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Return content-free tenant statistics.

### Function `QueryConversationHistory`

```python
QueryConversationHistory(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> AsyncIterator[contextunit_pb2.ContextUnit]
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
ReportOutcomeObservation(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
QuerySynapses(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> AsyncIterator[contextunit_pb2.ContextUnit]
```

Query BrainSynapses, ranked by q_composite and bounded by limit.

### Function `RecordSynapse`

```python
RecordSynapse(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Record one BrainSynapse learning trace.

### Function `UpdateSynapseQ`

```python
UpdateSynapseQ(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
ArchiveExecutionTraceArtifact(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Offload one finalized artifact through Worker and commit cold state by CAS.

### Function `FinalizeExecutionTraceArtifact`

```python
FinalizeExecutionTraceArtifact(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Finalize one visible model response through protected CAS storage.

### Function `GetExecutionTraceArtifact`

```python
GetExecutionTraceArtifact(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Authorize, unprotect and return one bounded model-attempt detail.

### Function `GetTraces`

```python
GetTraces(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> AsyncIterator[contextunit_pb2.ContextUnit]
```

Get agent traces with optional filters.

### Function `LogTrace`

```python
LogTrace(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Log an agent execution trace.

### Function `PurgeExecutionTraceArtifact`

```python
PurgeExecutionTraceArtifact(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Apply one C0 lifecycle-profile CAS purge and preserve a tombstone.

### Function `ReserveExecutionTraceArtifact`

```python
ReserveExecutionTraceArtifact(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

Protect and reserve provider-bound request content before model egress.

### Function `RestoreExecutionTraceArtifact`

```python
RestoreExecutionTraceArtifact(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
GetDebugCase(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

### Function `QueryDebugCases`

```python
QueryDebugCases(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> AsyncIterator[contextunit_pb2.ContextUnit]
```

### Function `QueryRecurringFaults`

```python
QueryRecurringFaults(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> AsyncIterator[contextunit_pb2.ContextUnit]
```

### Function `ReopenDebugCase`

```python
ReopenDebugCase(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

### Function `ReportFaultOccurrence`

```python
ReportFaultOccurrence(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

### Function `ReportMitigationAttempt`

```python
ReportMitigationAttempt(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

### Function `ReportRecoveryEvidence`

```python
ReportRecoveryEvidence(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
```

### Function `ResolveDebugCase`

```python
ResolveDebugCase(request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext) -> contextunit_pb2.ContextUnit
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
validate_tenant_access(token: ContextToken | None, tenant_id: str, _context: grpc.ServicerContext, *, operation: Literal['read', 'write'] = 'read', record_kind: str | None = None) -> None
```

Validate the token grants access to the specified tenant.

### Function `validate_tenant_write_policy`

```python
validate_tenant_write_policy(token: ContextToken | None, tenant_id: str, _context: grpc.ServicerContext, *, content: str | None = None, cell_kind: str | None = None, source_type: str | None = None, visibility: CellVisibility | str | None = None, record_kind: str = 'cell') -> None
```

Enforce reserved-tenant write rules after permission validation.

### Function `validate_token_for_read`

```python
validate_token_for_read(_request: object, token: ContextToken | None, _context: grpc.ServicerContext, *, required_permission: str | None = None) -> None
```

Validate ContextToken for read operations.

### Function `validate_token_for_write`

```python
validate_token_for_write(_request: object, token: ContextToken | None, _context: grpc.ServicerContext, *, required_permission: str | None = None) -> None
```

Validate ContextToken for write operations.

### Function `validate_user_access`

```python
validate_user_access(token: ContextToken | None, user_id: str | None, _context: grpc.ServicerContext) -> None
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

gRPC server wrapper with local bounded maintenance lifecycle.

### Function `create_local_brain`

```python
create_local_brain() -> LocalBrainServer
```

Create a gracefully degraded local Brain service.

### Function `validate_local_vector_support`

```python
validate_local_vector_support(*, enrichment_enabled: bool, provider: str, has_sqlite_vec: bool) -> bool
```

Return whether configured local vector enrichment can run.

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
get_instance(language: str = 'en') -> NLPEnricher
```

Retrieve the instance information.

## `contextunity.brain.service.nlp.TopicExtractor`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `extract`

```python
extract(text: str, top_n: int = 5, ngram_range: tuple[int, int] = (1, 2), diversity: float = 0.5) -> list[str]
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

## `contextunity.brain.source_lifecycle`

Path: `services/brain/src/contextunity/brain/source_lifecycle/__init__.py`

Brain-owned validation and use case for canonical source aggregates.

### Class `OperatorGateSourcePurgePolicy`

```python
class OperatorGateSourcePurgePolicy
```

Produce the internal purge decision resolved from the operator C0 gate.

### Class `ResolvedAdapterEvidence`

```python
class ResolvedAdapterEvidence
```

Brain-owned immutable identity of an approved normalization adapter.

### Class `SourceLifecycleUseCase`

```python
class SourceLifecycleUseCase
```

Single Brain owner for accepted source lifecycle transitions.

### Class `SourcePurgePolicy`

```python
class SourcePurgePolicy
```

C0 policy seam; an absent or indeterminate decision denies purge.

### Function `cell_kind_for_command`

```python
cell_kind_for_command(command: CellSourceCommand) -> CellKind
```

Use the existing tenant-owned Cell-kind projection for source records.

### Function `cell_visibility_for_command`

```python
cell_visibility_for_command(command: CellSourceCommand) -> CellVisibility
```

### Function `compose_source_lifecycle_use_case`

```python
compose_source_lifecycle_use_case(storage: BrainStorageProtocol) -> SourceLifecycleUseCase
```

Build the single graph-aware source-lifecycle application for a composition root.

### Function `ingestion_kind`

```python
ingestion_kind(command_source: object) -> str | None
```

### Function `record_content_hash`

```python
record_content_hash(*, command: CellSourceCommand, record: CellSourceRecord, producer_source_type: str) -> str
```

Use the canonical BrainCell hash policy for every revision-scoped Cell.

### Function `record_metadata`

```python
record_metadata(*, command: CellSourceCommand, record: CellSourceRecord, source_id: str, revision_id: str, ordinal: int) -> JsonDict
```

Build clean presentation metadata plus immutable lifecycle provenance.

### Function `resolve_normalization_evidence`

```python
resolve_normalization_evidence(command: CellSourceCommand) -> ResolvedAdapterEvidence | None
```

Resolve trusted adapter evidence only from Brain's approved profile registry.

### Function `source_family`

```python
source_family(command_source: object) -> str
```

### Function `source_identity_hash`

```python
source_identity_hash(command: CellSourceCommand | DeleteCellSourceCommand) -> str
```

Hash the complete authorized source identity, excluding display/content data.

### Function `source_key`

```python
source_key(command_source: object) -> str
```

Project one strict source variant to its stable kind-owned key.

### Function `validate_normalization_profile`

```python
validate_normalization_profile(command: CellSourceCommand) -> None
```

Accept only a registered normalization profile for the source's typed kind.

### Function `validate_source_lifecycle_bounds`

```python
validate_source_lifecycle_bounds(command: CellSourceCommand, *, max_records: int, max_record_bytes: int, max_revision_bytes: int) -> None
```

Reject a command that exceeds the resolved Brain C0 limits.

## `contextunity.brain.source_lifecycle.OperatorGateSourcePurgePolicy`

Path: `services/brain/src/contextunity/brain/source_lifecycle/__init__.py`

### Function `decide`

```python
decide(*, command: DeleteCellSourceCommand, producer_source_type: str) -> PurgeDecision
```

## `contextunity.brain.source_lifecycle.SourceLifecycleUseCase`

Path: `services/brain/src/contextunity/brain/source_lifecycle/__init__.py`

### Function `delete`

```python
delete(*, command: DeleteCellSourceCommand, producer_source_type: str) -> CellSourceResult
```

### Function `ingest`

```python
ingest(*, command: CellSourceCommand, producer_source_type: str) -> CellSourceResult
```

## `contextunity.brain.source_lifecycle.SourcePurgePolicy`

Path: `services/brain/src/contextunity/brain/source_lifecycle/__init__.py`

### Function `decide`

```python
decide(*, command: DeleteCellSourceCommand, producer_source_type: str) -> PurgeDecision
```

## `contextunity.brain.source_lifecycle._graph_snapshot`

Path: `services/brain/src/contextunity/brain/source_lifecycle/_graph_snapshot.py`

Typed graph-enrichment projections for accepted source revisions.

### Function `accepted_revision_snapshot`

```python
accepted_revision_snapshot(*, command: CellSourceCommand, source_id: str, revision_id: str, manifest_hash: str, cell_rows: list[ManifestSnapshotRow]) -> ImmutableSourceRevisionSnapshot
```

Project the accepted current revision with the same closed member fields as reread.

### Function `record_reference`

```python
record_reference(*, record: CellSourceRecord) -> tuple[str | None, str | None, str | None]
```

Project closed SnapshotMember/v1 reference fields from typed presentation.

### Function `record_title`

```python
record_title(*, record: CellSourceRecord) -> str | None
```

Project the declared presentation label into the canonical Cell title.

## `contextunity.brain.storage`

Path: `services/brain/src/contextunity/brain/storage/__init__.py`

Unified Storage Layer for contextunity.brain.

## `contextunity.brain.storage._braincell_hash_rows`

Path: `services/brain/src/contextunity/brain/storage/_braincell_hash_rows.py`

Typed, side-effect-free durable BrainCell hash row validation.

### Function `validate_persisted_braincell_hash_rows`

```python
validate_persisted_braincell_hash_rows(rows: Iterable[Sequence[object]]) -> None
```

Validate every selected durable Cell row without normalizing or writing it.

## `contextunity.brain.storage.admin_factory`

Path: `services/brain/src/contextunity/brain/storage/admin_factory.py`

Factory for backend-specific admin query implementations.

### Function `create_admin_ops`

```python
create_admin_ops(storage: object) -> AdminQueryProtocol
```

Return the admin query backend matching ``storage``.

## `contextunity.brain.storage.braincell_hash_preflight`

Path: `services/brain/src/contextunity/brain/storage/braincell_hash_preflight.py`

Fail-closed validation for durable BrainCell identity hashes.

### Function `validate_persisted_braincell_content_hash`

```python
validate_persisted_braincell_content_hash(*, tenant_id: str, user_id: str | None, cell_kind: str, source_type: str | None, content: str, metadata: JsonDict, content_hash: str | None) -> None
```

Reject one durable row whose hash is not the Core-owned canonical value.

## `contextunity.brain.storage.contracts`

Path: `services/brain/src/contextunity/brain/storage/contracts.py`

Canonical storage protocol for Brain backends.

### Class `BrainStorageProtocol`

```python
class BrainStorageProtocol
```

Minimum storage interface consumed by Brain gRPC handlers.

## `contextunity.brain.storage.contracts.BrainStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/contracts.py`

### Function `create_cell_edges`

```python
create_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None, request: CreateCellEdgesInput) -> CellEdgeBatchResult
```

### Function `create_prepared_document_graph_cell_edges_in_transaction`

```python
create_prepared_document_graph_cell_edges_in_transaction(*, transaction: object, prepared: 'PreparedDocumentGraphCellEdgeCommand', receipt: 'DerivedDocumentGraphCellReceipt') -> CellEdgeBatchResult
```

### Function `revise_cell_edges`

```python
revise_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None, request: ReviseCellEdgesInput, allowed_relations: tuple[CellRelation, ...]) -> CellEdgeBatchResult
```

### Function `traverse_cell_graph`

```python
traverse_cell_graph(*, authorized_scope: AuthorizedSearchScope, project_id: str | None, request: TraverseCellGraphInput, allowed_relations: tuple[CellRelation, ...]) -> CellGraphTraversal
```

### Function `validate_cell_edge_endpoints`

```python
validate_cell_edge_endpoints(*, tenant_id: str, user_id: str | None, endpoint_pairs: tuple[tuple[UUID, UUID], ...]) -> tuple[bool, ...]
```

### Function `validate_cell_edge_evidence`

```python
validate_cell_edge_evidence(*, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...]) -> bool
```

### Function `validate_cell_edge_revision_targets`

```python
validate_cell_edge_revision_targets(*, tenant_id: str, user_id: str | None, edge_ids: tuple[UUID, ...]) -> tuple[bool, ...]
```

## `contextunity.brain.storage.currentness`

Path: `services/brain/src/contextunity/brain/storage/currentness.py`

Single backend-parity SQL predicate for public BrainCell currentness.

### Function `cell_currentness_sql`

```python
cell_currentness_sql(cell_alias: str) -> str
```

Return the sole currentness predicate qualified by one fixed SQL alias.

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

## `contextunity.brain.storage.postgres`

Path: `services/brain/src/contextunity/brain/storage/postgres/__init__.py`

PostgreSQL storage subpackage.

## `contextunity.brain.storage.postgres._schema_blackboard`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_blackboard.py`

Private blackboard owner.

## `contextunity.brain.storage.postgres._schema_catalog_snapshot`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_catalog_snapshot.py`

Raw PostgreSQL catalog projection used by the v1 baseline proof.

### Function `catalog_ddl_digest`

```python
catalog_ddl_digest(*, vector_dimension: int = VECTOR_DIMENSION) -> str
```

Return the exact canonical DDL input digest for the v1 artifact.

### Function `catalog_from_json_text`

```python
catalog_from_json_text(snapshot: str, *, require_canonical_extension_versions: bool = True, schema_name: str = 'brain') -> Catalog
```

Strictly decode a catalog snapshot without SQL-definition normalization.

### Function `catalog_snapshot_select_sql`

```python
catalog_snapshot_select_sql(*, vector_dimension: int = VECTOR_DIMENSION) -> str
```

Return the one read-only statement used by migration and startup validation.

### Function `catalog_snapshot_sql`

```python
catalog_snapshot_sql(*, vector_dimension: int = VECTOR_DIMENSION) -> str
```

Return a read-only PostgreSQL catalog expression for the v1 schema.

## `contextunity.brain.storage.postgres._schema_catalog_validation`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_catalog_validation.py`

Fail-closed, read-only PostgreSQL v1 catalog validation.

### Function `catalog_validation_query`

```python
catalog_validation_query(*, vector_dimension: int = VECTOR_DIMENSION) -> str
```

Return the sole catalog-read query used to validate the v1 baseline.

### Function `validate_catalog_snapshot`

```python
validate_catalog_snapshot(snapshot: str, *, vector_dimension: int = VECTOR_DIMENSION, schema_name: str = 'brain') -> None
```

Reject any catalog difference without mutating the connected database.

## `contextunity.brain.storage.postgres._schema_cell_edges`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_cell_edges.py`

Canonical PostgreSQL CellEdge DDL.

### Function `cell_edge_schema`

```python
cell_edge_schema(*, if_not_exists: bool) -> list[str]
```

Return the sole PostgreSQL CellEdge table and index definitions.

## `contextunity.brain.storage.postgres._schema_cells_catalog`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_cells_catalog.py`

Private cells catalog DDL owner.

### Function `cells_catalog_statements`

```python
cells_catalog_statements(vector_dim: int) -> tuple[str, ...]
```

## `contextunity.brain.storage.postgres._schema_ddl`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_ddl.py`

Private ddl owner.

### Function `build_schema_sql`

```python
build_schema_sql(*, vector_dim: int) -> Sequence[str]
```

Build schema SQL statements.

## `contextunity.brain.storage.postgres._schema_extensions`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_extensions.py`

Private extensions owner.

### Function `build_extension_sql`

```python
build_extension_sql() -> Sequence[str]
```

Return CREATE EXTENSION statements (require superuser).

## `contextunity.brain.storage.postgres._schema_graph_batch_validation`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_graph_batch_validation.py`

Private PostgreSQL graph batch validation owner.

### Function `build_graph_enrichment_batch_schema_validation_sql`

```python
build_graph_enrichment_batch_schema_validation_sql() -> str
```

Fail closed unless the v1 baseline retained the private batch RLS fence.

## `contextunity.brain.storage.postgres._schema_graph_catalog`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_graph_catalog.py`

Private graph catalog DDL owner.

### Function `graph_catalog_statements`

```python
graph_catalog_statements(vector_dim: int) -> tuple[str, ...]
```

## `contextunity.brain.storage.postgres._schema_history_catalog`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_history_catalog.py`

Private history catalog DDL owner.

### Function `history_catalog_statements`

```python
history_catalog_statements(vector_dim: int) -> tuple[str, ...]
```

## `contextunity.brain.storage.postgres._schema_policy_catalog`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_policy_catalog.py`

Authoritative PostgreSQL RLS policy catalog.

### Class `RlsPolicy`

```python
class RlsPolicy
```

One policy's installer and ``pg_policies`` identity.

### Function `cells_policy_statements`

```python
cells_policy_statements() -> tuple[str, ...]
```

Return canonical Cells policy and grant statements.

### Function `cells_update_grant_sql`

```python
cells_update_grant_sql() -> str
```

Return the exact column-limited Cells UPDATE grant.

### Function `graph_batch_policy_statements`

```python
graph_batch_policy_statements(table: str) -> tuple[str, ...]
```

Return canonical RLS policies and grants for one graph batch table.

### Function `graph_enrichment_job_policy_statements`

```python
graph_enrichment_job_policy_statements() -> tuple[str, ...]
```

Return installer statements in the canonical graph-job policy order.

### Function `source_lifecycle_policy_statements`

```python
source_lifecycle_policy_statements(table: str) -> tuple[str, ...]
```

Return canonical source visibility and ownership policies for one table.

### Function `source_lifecycle_update_grant_sql`

```python
source_lifecycle_update_grant_sql(table: str, role: str) -> str
```

Return the exact source lifecycle column-limited UPDATE grant.

## `contextunity.brain.storage.postgres._schema_rls`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_rls.py`

PostgreSQL tenant RLS installer.

### Function `build_rls_sql`

```python
build_rls_sql() -> Sequence[str]
```

Return canonical tenant RLS statements in table-catalog order.

## `contextunity.brain.storage.postgres._schema_synapses`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_synapses.py`

Private synapses owner.

### Function `synapses_schema`

```python
synapses_schema(vector_dim: int) -> list[str]
```

Synapses table — Flat Memory Phase B.

## `contextunity.brain.storage.postgres._schema_udb`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_udb.py`

Private udb owner.

### Function `udb_schema`

```python
udb_schema() -> list[str]
```

Return UDB tables; they are a separate negative-experience authority.

## `contextunity.brain.storage.postgres._schema_v1_catalog_artifact`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_v1_catalog_artifact.py`

Strict loader for the generated PostgreSQL v1 catalog artifact.

### Class `CatalogArtifact`

```python
class CatalogArtifact
```

Immutable derived catalog with independently checked content provenance.

### Function `load_catalog_artifact`

```python
load_catalog_artifact() -> CatalogArtifact
```

Load the artifact from installed package resources, never a source-path fallback.

### Function `parse_catalog_artifact`

```python
parse_catalog_artifact(text: str) -> CatalogArtifact
```

Parse one artifact strictly, rejecting unknown, malformed, and tampered data.

## `contextunity.brain.storage.postgres._schema_validation`

Path: `services/brain/src/contextunity/brain/storage/postgres/_schema_validation.py`

PostgreSQL graph schema validation facade.

## `contextunity.brain.storage.postgres.models`

Path: `services/brain/src/contextunity/brain/storage/postgres/models.py`

PostgreSQL storage models using Pydantic.

### Class `BrainStorageInterface`

```python
class BrainStorageInterface
```

Abstract interface for knowledge storage.

### Class `CellSearchResult`

```python
class CellSearchResult
```

Result from hybrid search.

### Class `ScopePath`

```python
class ScopePath
```

Hierarchical memory scope using ltree-compatible path.

### Class `StoredCell`

```python
class StoredCell
```

Storage projection for one BrainCell returned by internal search.

## `contextunity.brain.storage.postgres.models.BrainStorageInterface`

Path: `services/brain/src/contextunity/brain/storage/postgres/models.py`

### Function `hybrid_search`

```python
hybrid_search(*, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, source_key_prefix: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[CellSearchResult]
```

Perform hybrid (semantic + keyword) search over the vector storage.

## `contextunity.brain.storage.postgres.schema`

Path: `services/brain/src/contextunity/brain/storage/postgres/schema.py`

Stable PostgreSQL schema facade.

## `contextunity.brain.storage.postgres.store`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/__init__.py`

PostgreSQL Knowledge Store module.

### Class `PostgresBrainStore`

```python
class PostgresBrainStore
```

PostgreSQL knowledge store with pgvector and ltree support.

## `contextunity.brain.storage.postgres.store._cell_edges_common`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_common.py`

Canonical revisioned CellEdge persistence for PostgreSQL.

### Function `acquire_mutation_locks`

```python
acquire_mutation_locks(conn: PgConnection, lock_keys: set[str]) -> None
```

Serialize absent-row identity and command claims in a global key order.

### Function `lock_source_cell_lifecycle`

```python
lock_source_cell_lifecycle(conn: PgConnection, *, tenant_id: str, source_id: object, source_revision_id: object) -> bool
```

Lock a source aggregate without invoking generic Cell mutation policy.

### Function `reject`

```python
reject(count: int, code: CellEdgeFaultCode, offender: int | None = None) -> CellEdgeBatchResult
```

### Function `reject_faults`

```python
reject_faults(count: int, faults: dict[int, CellEdgeFaultCode]) -> CellEdgeBatchResult
```

### Function `scope_allows`

```python
scope_allows(scope: SearchScope, scope_path: object) -> bool
```

### Function `scope_sql`

```python
scope_sql(alias: str, scope: SearchScope, parameter: str) -> tuple[str, dict[str, object]]
```

Return a parameterized scope predicate equivalent to ``_scope_allows``.

### Function `visibility_sql`

```python
visibility_sql(alias: str) -> str
```

### Function `visible`

```python
visible(row: JsonDict, user_id: str | None) -> bool
```

## `contextunity.brain.storage.postgres.store._cell_edges_create`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_create.py`

PostgreSQL CellEdge create transaction.

### Class `PostgresCellEdgeCreateLayer`

```python
class PostgresCellEdgeCreateLayer
```

## `contextunity.brain.storage.postgres.store._cell_edges_create.PostgresCellEdgeCreateLayer`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_create.py`

### Function `create_cell_edges`

```python
create_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None = None, request: CreateCellEdgesInput) -> CellEdgeBatchResult
```

Translate database failures into the portable batch-fault contract.

### Function `create_prepared_document_graph_cell_edges_in_transaction`

```python
create_prepared_document_graph_cell_edges_in_transaction(*, transaction: object, prepared: PreparedDocumentGraphCellEdgeCommand, receipt: DerivedDocumentGraphCellReceipt) -> CellEdgeBatchResult
```

Create prepared derived edges against canonical PostgreSQL insertion results.

## `contextunity.brain.storage.postgres.store._cell_edges_projection`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_projection.py`

PostgreSQL CellEdge projection and visibility loading.

### Class `PostgresCellEdgeProjectionLayer`

```python
class PostgresCellEdgeProjectionLayer
```

## `contextunity.brain.storage.postgres.store._cell_edges_revise`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_revise.py`

PostgreSQL CellEdge revise transaction.

### Class `PostgresCellEdgeReviseLayer`

```python
class PostgresCellEdgeReviseLayer
```

## `contextunity.brain.storage.postgres.store._cell_edges_revise.PostgresCellEdgeReviseLayer`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_revise.py`

### Function `revise_cell_edges`

```python
revise_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None = None, request: ReviseCellEdgesInput, allowed_relations: tuple[CellRelation, ...]) -> CellEdgeBatchResult
```

## `contextunity.brain.storage.postgres.store._cell_edges_traversal`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_traversal.py`

PostgreSQL CellEdge bounded traversal.

### Class `PostgresCellEdgeTraversalLayer`

```python
class PostgresCellEdgeTraversalLayer
```

## `contextunity.brain.storage.postgres.store._cell_edges_traversal.PostgresCellEdgeTraversalLayer`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_traversal.py`

### Function `traverse_cell_graph`

```python
traverse_cell_graph(*, authorized_scope: AuthorizedSearchScope, project_id: str | None, request: TraverseCellGraphInput, allowed_relations: tuple[CellRelation, ...]) -> CellGraphTraversal
```

## `contextunity.brain.storage.postgres.store._cell_edges_validation`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_validation.py`

PostgreSQL CellEdge evidence and endpoint validation.

### Class `PostgresCellEdgeValidationLayer`

```python
class PostgresCellEdgeValidationLayer
```

Persist logical heads and immutable revisions without merge or upsert semantics.

### Function `cell_edge_evidence_visible`

```python
cell_edge_evidence_visible(conn: PgConnection, *, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...], lock: bool = False) -> bool
```

Resolve evidence through the transaction-owned validation implementation.

## `contextunity.brain.storage.postgres.store._cell_edges_validation.PostgresCellEdgeValidationLayer`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_validation.py`

### Function `resolve_cell_edge_evidence`

```python
resolve_cell_edge_evidence(conn: PgConnection, *, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...], lock: bool = False) -> bool
```

Resolve closed refs in their tenant-local owner without an existence oracle.

### Function `validate_cell_edge_endpoints`

```python
validate_cell_edge_endpoints(*, tenant_id: str, user_id: str | None, endpoint_pairs: tuple[tuple[UUID, UUID], ...]) -> tuple[bool, ...]
```

Preflight endpoint visibility before any evidence-owner lookup.

### Function `validate_cell_edge_evidence`

```python
validate_cell_edge_evidence(*, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...]) -> bool
```

### Function `validate_cell_edge_revision_targets`

```python
validate_cell_edge_revision_targets(*, tenant_id: str, user_id: str | None, edge_ids: tuple[UUID, ...]) -> tuple[bool, ...]
```

Preflight edge and current endpoint visibility before evidence lookup.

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
get_trace_details(trace_id: str, *, tenant_id: str | None = None) -> JsonDict | None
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
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str | None = None, source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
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

### Function `admin_connection`

```python
admin_connection() -> AbstractAsyncContextManager[AsyncConnection[object]]
```

Return the explicit privileged connection for authorized admin operations.

### Function `close`

```python
close() -> None
```

Close the connection pool.

### Function `ensure_schema`

```python
ensure_schema(*, vector_dim: int = DEFAULT_EMBEDDING_DIMENSION) -> None
```

Verify the sole migration-owned Brain v1 schema.

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AbstractAsyncContextManager[AsyncConnection[object]]
```

Async context manager: pool connection with RLS tenant context.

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

## `contextunity.brain.storage.postgres.store.cell_edges`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/cell_edges.py`

Revisioned canonical CellEdge storage for the PostgreSQL backend.

### Class `CellEdgesMixin`

```python
class CellEdgesMixin
```

Compose PostgreSQL CellEdge validation, mutation, and traversal storage.

## `contextunity.brain.storage.postgres.store.cells`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/cells.py`

Canonical BrainCell persistence and direct reads for PostgreSQL.

### Class `CellsMixin`

```python
class CellsMixin
```

PostgreSQL implementation of canonical BrainCell operations.

## `contextunity.brain.storage.postgres.store.cells.CellsMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/cells.py`

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, offset: int = 0, user_id: str | None = None) -> list[JsonDict]
```

Query canonical Cells with explicit public visibility parity.

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str | None = None, source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

Upsert BrainCell with content-hash idempotency.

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

## `contextunity.brain.storage.postgres.store.graph_enrichment`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py`

PostgreSQL persistence for private revision-bound graph jobs.

### Class `DocumentGraphStorageMixin`

```python
class DocumentGraphStorageMixin
```

Implement replay-safe enqueue and lease-fenced lifecycle mutations.

## `contextunity.brain.storage.postgres.store.graph_enrichment.DocumentGraphStorageMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py`

### Function `claim_graph_enrichment_jobs`

```python
claim_graph_enrichment_jobs(*, tenant_id: str, limit: int, claimant_id: str, lease_ttl_seconds: int) -> tuple[GraphEnrichmentClaim, ...]
```

Reap expired leases before deterministically claiming queued jobs.

### Function `enqueue_graph_enrichment`

```python
enqueue_graph_enrichment(*, request: GraphEnrichmentRequest, retry_limit: int) -> GraphEnrichmentJobRef
```

Append the exact semantic job or return its deterministic receipt.

### Function `enqueue_graph_enrichment_in_transaction`

```python
enqueue_graph_enrichment_in_transaction(*, transaction: object, request: GraphEnrichmentRequest, retry_limit: int) -> GraphEnrichmentJobRef
```

Append one semantic job in the caller-owned source transaction.

### Function `publish_fenced_in_transaction`

```python
publish_fenced_in_transaction(*, snapshot: ImmutableSourceRevisionSnapshot, batch: DerivedDocumentGraphBatch, lease: GraphEnrichmentLease, authority: 'DocumentGraphCellEdgeAuthority', prepared_edges: 'PreparedDocumentGraphCellEdgeCommand | None') -> None
```

Atomically commit only a current-source batch under its active lease fence.

### Function `renew_graph_enrichment_lease`

```python
renew_graph_enrichment_lease(*, lease: GraphEnrichmentLease, lease_ttl_seconds: int) -> GraphEnrichmentLease
```

Renew only the current, unexpired lease epoch.

### Function `transition_graph_enrichment_job`

```python
transition_graph_enrichment_job(*, transition: GraphEnrichmentTransition) -> GraphEnrichmentJob
```

Compare-and-swap a state under its exact active lease fence.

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

### Function `fetch_all_normalized`

```python
fetch_all_normalized(conn: PgConnection, query: str, params: Mapping[str, object]) -> list[dict[str, object]]
```

Fetch rows after scalar normalization without dropping invalid values.

### Function `fetch_all_raw`

```python
fetch_all_raw(conn: PgConnection, query: str, params: Mapping[str, object]) -> list[dict[str, object]]
```

Fetch rows without coercing PostgreSQL BYTEA into JSON-safe text.

### Function `fetch_cell_edge_command`

```python
fetch_cell_edge_command(conn: PgConnection, *, tenant_id: str, command_id: str) -> dict[str, object] | None
```

Read one CellEdge command ledger row without JSON-normalizing BYTEA.

### Function `set_admin_context`

```python
set_admin_context(conn: PgConnection, *, search_path: str | None = None) -> None
```

Set the privileged cross-tenant RLS context for authorized admin operations.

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
hybrid_search(*, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, source_key_prefix: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2, current_only: bool = False, **kwargs: object) -> list[CellSearchResult]
```

Hybrid vector + text search with configurable fusion.

## `contextunity.brain.storage.postgres.store.source_lifecycle`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle.py`

PostgreSQL source-lifecycle composition surface.

### Class `SourceLifecycleMixin`

```python
class SourceLifecycleMixin
```

PostgreSQL implementation of source revision lifecycle persistence.

## `contextunity.brain.storage.postgres.store.source_lifecycle_common`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_common.py`

Shared PostgreSQL source-lifecycle transaction helpers.

### Class `SourceLifecycleCommonMixin`

```python
class SourceLifecycleCommonMixin
```

Shared PostgreSQL source-lifecycle transaction helpers.

### Class `SourceLifecycleOperationProtocol`

```python
class SourceLifecycleOperationProtocol
```

Internal typed requirements shared by source-lifecycle operations.

### Function `lock_source_lifecycle`

```python
lock_source_lifecycle(conn: PgConnection, *, tenant_id: str, source_id: str) -> None
```

Serialize lifecycle replacement with source-backed CellEdge mutation.

### Function `manifest_hash`

```python
manifest_hash(rows: list[ManifestRow]) -> str
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_common.SourceLifecycleCommonMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_common.py`

### Function `get_cell_source_replay`

```python
get_cell_source_replay(*, tenant_id: str, user_id: str | None, operation_id: str, command_hash: str, producer_source_type: str) -> CellSourceResult | None
```

Read one exact durable receipt before applying mutable C0 bounds.

## `contextunity.brain.storage.postgres.store.source_lifecycle_common.SourceLifecycleOperationProtocol`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_common.py`

### Function `enqueue_graph_enrichment_in_transaction`

```python
enqueue_graph_enrichment_in_transaction(*, transaction: PgConnection, request: GraphEnrichmentRequest, retry_limit: int) -> object
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_currentness`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_currentness.py`

PostgreSQL source currentness query.

### Class `SourceLifecycleCurrentnessMixin`

```python
class SourceLifecycleCurrentnessMixin
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_currentness.SourceLifecycleCurrentnessMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_currentness.py`

### Function `current_cell_ids`

```python
current_cell_ids(*, tenant_id: str, cell_ids: Sequence[str]) -> frozenset[str]
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_delete`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_delete.py`

PostgreSQL logical source deletion.

### Class `SourceLifecycleDeleteMixin`

```python
class SourceLifecycleDeleteMixin
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_delete.SourceLifecycleDeleteMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_delete.py`

### Function `delete_cell_source`

```python
delete_cell_source(*, command: DeleteCellSourceCommand, producer_source_type: str) -> CellSourceResult
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_ingest`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_ingest.py`

PostgreSQL source revision ingestion.

### Class `SourceLifecycleIngestMixin`

```python
class SourceLifecycleIngestMixin
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_ingest.SourceLifecycleIngestMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_ingest.py`

### Function `apply_cell_source_command`

```python
apply_cell_source_command(*, command: CellSourceCommand, producer_source_type: str, graph_enrichment_retry_limit: int | None = None) -> CellSourceResult
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_purge`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_purge.py`

PostgreSQL physical source purge.

### Class `SourceLifecyclePurgeMixin`

```python
class SourceLifecyclePurgeMixin
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_purge.SourceLifecyclePurgeMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_purge.py`

### Function `purge_cell_source`

```python
purge_cell_source(*, command: DeleteCellSourceCommand, producer_source_type: str, max_dependency_rows: int) -> CellSourceResult
```

## `contextunity.brain.storage.postgres.store.source_lifecycle_purge_write`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_purge_write.py`

PostgreSQL source purge mutation statements.

### Function `purge_source_rows`

```python
purge_source_rows(*, conn: PgConnection, tenant_id: str, source_id: str, revision_cell: int, prior: JsonDict, operation_id: str, command_hash: str, expected_revision_id: str, producer_source_type: str, graph_cell_ids: frozenset[str], graph_edge_ids: frozenset[str], edge_command_ids: list[str], edge_ingestion_ids: list[str]) -> str
```

Write the bounded source purge and return its terminal revision ID.

## `contextunity.brain.storage.postgres.store.source_lifecycle_snapshot`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_snapshot.py`

PostgreSQL immutable-source snapshot and graph-cell persistence.

### Class `SourceLifecycleSnapshotMixin`

```python
class SourceLifecycleSnapshotMixin
```

### Function `insert_derived_document_graph_cells_in_transaction`

```python
insert_derived_document_graph_cells_in_transaction(*, transaction: AsyncConnection[object], snapshot: ImmutableSourceRevisionSnapshot, nodes: tuple[DerivedDocumentGraphNode, ...]) -> DerivedDocumentGraphCellReceipt
```

Persist graph-owned Cells and mint an exact receipt from insert results.

## `contextunity.brain.storage.postgres.store.source_lifecycle_snapshot.SourceLifecycleSnapshotMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_snapshot.py`

### Function `insert_derived_document_graph_cells_in_transaction`

```python
insert_derived_document_graph_cells_in_transaction(*, transaction: object, snapshot: ImmutableSourceRevisionSnapshot, nodes: tuple[DerivedDocumentGraphNode, ...]) -> DerivedDocumentGraphCellReceipt
```

Persist graph-owned Cells without changing immutable source manifests.

### Function `read_immutable_source_revision`

```python
read_immutable_source_revision(*, tenant_id: str, source_id: UUID, source_revision_id: UUID) -> ImmutableSourceRevisionSnapshot
```

Read the exact active head and its immutable manifest projection.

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
get_trace_details(trace_id: str, *, tenant_id: str | None = None) -> JsonDict | None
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
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str | None = None, source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

Upsert a canonical BrainCell (idempotent on content_hash when supplied).

## `contextunity.brain.storage.protocols.connection`

Path: `services/brain/src/contextunity/brain/storage/protocols/connection.py`

Connection type shared by Brain storage protocols.

## `contextunity.brain.storage.protocols.document_graph`

Path: `services/brain/src/contextunity/brain/storage/protocols/document_graph.py`

Private future ports for fenced document-graph publication.

### Class `DocumentGraphRunnerStoragePort`

```python
class DocumentGraphRunnerStoragePort
```

Private storage aggregate needed by the Brain-owned runner.

### Class `DocumentGraphStoragePort`

```python
class DocumentGraphStoragePort
```

Own the future backend transaction enclosing a fenced publication.

## `contextunity.brain.storage.protocols.document_graph.DocumentGraphRunnerStoragePort`

Path: `services/brain/src/contextunity/brain/storage/protocols/document_graph.py`

### Function `claim_graph_enrichment_jobs`

```python
claim_graph_enrichment_jobs(*, tenant_id: str, limit: int, claimant_id: str, lease_ttl_seconds: int) -> tuple[GraphEnrichmentClaim, ...]
```

### Function `read_immutable_source_revision`

```python
read_immutable_source_revision(*, tenant_id: str, source_id: UUID, source_revision_id: UUID) -> ImmutableSourceRevisionSnapshot
```

### Function `renew_graph_enrichment_lease`

```python
renew_graph_enrichment_lease(*, lease: GraphEnrichmentLease, lease_ttl_seconds: int) -> GraphEnrichmentLease
```

### Function `transition_graph_enrichment_job`

```python
transition_graph_enrichment_job(*, transition: GraphEnrichmentTransition) -> GraphEnrichmentJob
```

## `contextunity.brain.storage.protocols.document_graph.DocumentGraphStoragePort`

Path: `services/brain/src/contextunity/brain/storage/protocols/document_graph.py`

### Function `publish_fenced_in_transaction`

```python
publish_fenced_in_transaction(*, snapshot: ImmutableSourceRevisionSnapshot, batch: DerivedDocumentGraphBatch, lease: GraphEnrichmentLease, authority: 'DocumentGraphCellEdgeAuthority', prepared_edges: 'PreparedDocumentGraphCellEdgeCommand | None') -> None
```

## `contextunity.brain.storage.protocols.graph_enrichment`

Path: `services/brain/src/contextunity/brain/storage/protocols/graph_enrichment.py`

Private persistence port for revision-bound graph-enrichment jobs.

### Class `GraphEnrichmentStorageProtocol`

```python
class GraphEnrichmentStorageProtocol
```

Durable semantic enqueue and fenced job lifecycle without publication.

## `contextunity.brain.storage.protocols.graph_enrichment.GraphEnrichmentStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/graph_enrichment.py`

### Function `claim_graph_enrichment_jobs`

```python
claim_graph_enrichment_jobs(*, tenant_id: str, limit: int, claimant_id: str, lease_ttl_seconds: int) -> tuple[GraphEnrichmentClaim, ...]
```

### Function `enqueue_graph_enrichment`

```python
enqueue_graph_enrichment(*, request: GraphEnrichmentRequest, retry_limit: int) -> GraphEnrichmentJobRef
```

### Function `renew_graph_enrichment_lease`

```python
renew_graph_enrichment_lease(*, lease: GraphEnrichmentLease, lease_ttl_seconds: int) -> GraphEnrichmentLease
```

### Function `transition_graph_enrichment_job`

```python
transition_graph_enrichment_job(*, transition: GraphEnrichmentTransition) -> GraphEnrichmentJob
```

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

### Function `hybrid_search`

```python
hybrid_search(*, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, source_key_prefix: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2, current_only: bool = False, **_: object) -> list[CellSearchResult]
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
ensure_schema(*, vector_dim: int = DEFAULT_EMBEDDING_DIMENSION) -> None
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

## `contextunity.brain.storage.protocols.source_lifecycle`

Path: `services/brain/src/contextunity/brain/storage/protocols/source_lifecycle.py`

Persistence port for the canonical Cell-source aggregate.

### Class `CellSourceStorageProtocol`

```python
class CellSourceStorageProtocol
```

Atomic source transitions and the shared public-read currentness gate.

## `contextunity.brain.storage.protocols.source_lifecycle.CellSourceStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/protocols/source_lifecycle.py`

### Function `apply_cell_source_command`

```python
apply_cell_source_command(*, command: CellSourceCommand, producer_source_type: str, graph_enrichment_retry_limit: int | None = None) -> CellSourceResult
```

### Function `current_cell_ids`

```python
current_cell_ids(*, tenant_id: str, cell_ids: Sequence[str]) -> frozenset[str]
```

Return only standalone or active-current source-managed Cell IDs.

### Function `delete_cell_source`

```python
delete_cell_source(*, command: DeleteCellSourceCommand, producer_source_type: str) -> CellSourceResult
```

### Function `get_cell_source_replay`

```python
get_cell_source_replay(*, tenant_id: str, user_id: str | None, operation_id: str, command_hash: str, producer_source_type: str) -> CellSourceResult | None
```

### Function `insert_derived_document_graph_cells_in_transaction`

```python
insert_derived_document_graph_cells_in_transaction(*, transaction: object, snapshot: ImmutableSourceRevisionSnapshot, nodes: tuple[DerivedDocumentGraphNode, ...]) -> DerivedDocumentGraphCellReceipt
```

Persist graph-owned Cells and return their exact immutable insertion receipt.

### Function `purge_cell_source`

```python
purge_cell_source(*, command: DeleteCellSourceCommand, producer_source_type: str, max_dependency_rows: int) -> CellSourceResult
```

### Function `read_immutable_source_revision`

```python
read_immutable_source_revision(*, tenant_id: str, source_id: UUID, source_revision_id: UUID) -> ImmutableSourceRevisionSnapshot
```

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

## `contextunity.brain.storage.source_purge_receipts`

Path: `services/brain/src/contextunity/brain/storage/source_purge_receipts.py`

Typed matching for CellEdge replay receipts invalidated by source purge.

### Function `encoded_payload_contains_cell_ids`

```python
encoded_payload_contains_cell_ids(value: object, cell_ids: frozenset[str]) -> bool
```

Decode one stored JSON/JSONB payload and inspect its typed value tree.

### Function `payload_contains_cell_ids`

```python
payload_contains_cell_ids(value: object, cell_ids: frozenset[str]) -> bool
```

Return whether a decoded JSON payload names one of the purged Cells.

### Function `receipt_payloads_contain_cell_ids`

```python
receipt_payloads_contain_cell_ids(payloads: Iterable[object], cell_ids: frozenset[str]) -> bool
```

Match a replay receipt when any canonical/result payload names a Cell.

## `contextunity.brain.storage.sqlite`

Path: `services/brain/src/contextunity/brain/storage/sqlite/__init__.py`

Modular SQLite-Vec storage backend for local Brain.

## `contextunity.brain.storage.sqlite._cell_edges_common`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_common.py`

Revisioned canonical CellEdge storage for the SQLite backend.

### Function `cell_visible`

```python
cell_visible(row: sqlite3.Row, user_id: str | None) -> bool
```

### Function `encode_json`

```python
encode_json(value: object) -> str
```

### Function `reject`

```python
reject(count: int, code: CellEdgeFaultCode, offender: int | None = None) -> CellEdgeBatchResult
```

### Function `reject_faults`

```python
reject_faults(count: int, faults: dict[int, CellEdgeFaultCode]) -> CellEdgeBatchResult
```

### Function `scope_allows`

```python
scope_allows(scope: SearchScope, scope_path: str | None) -> bool
```

### Function `stored_time`

```python
stored_time(value: object) -> datetime
```

### Function `utc_now`

```python
utc_now() -> datetime
```

## `contextunity.brain.storage.sqlite._cell_edges_mutation_results`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_mutation_results.py`

Shared closed result construction for SQLite CellEdge mutations.

### Function `applied_mutation_result`

```python
applied_mutation_result(*, count: int, changed_indices: set[int], projections: dict[int, CellEdgeProjection], changed_status: Literal['created', 'revised']) -> CellEdgeBatchResult
```

Build one ordered successful batch without duplicating projection logic.

### Function `cell_edge_owner_refs`

```python
cell_edge_owner_refs(evidence_refs: tuple[CellEdgeEvidenceRef, ...], review_ref: CellEdgeEvidenceRef | None) -> tuple[CellEdgeEvidenceRef, ...]
```

Return the complete evidence-owner set for one immutable revision.

### Function `record_applied_command`

```python
record_applied_command(db: sqlite3.Connection, *, tenant_id: str, mutation: CreateCellEdgeMutation | ReviseCellEdgeMutation, projection: CellEdgeProjection) -> None
```

Persist the canonical command ledger row bound to its exact projection.

## `contextunity.brain.storage.sqlite._cell_edges_mutations`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_mutations.py`

SQLite CellEdge create and revise transactions.

### Class `SqliteCellEdgeMutationLayer`

```python
class SqliteCellEdgeMutationLayer
```

## `contextunity.brain.storage.sqlite._cell_edges_mutations.SqliteCellEdgeMutationLayer`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_mutations.py`

### Function `create_cell_edges`

```python
create_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None = None, request: CreateCellEdgesInput, _reconcile_unique_conflict: bool = True) -> CellEdgeBatchResult
```

### Function `create_prepared_document_graph_cell_edges_in_transaction`

```python
create_prepared_document_graph_cell_edges_in_transaction(*, transaction: object, prepared: PreparedDocumentGraphCellEdgeCommand, receipt: DerivedDocumentGraphCellReceipt) -> CellEdgeBatchResult
```

Create prepared derived edges against canonical SQLite insertion results.

### Function `revise_cell_edges`

```python
revise_cell_edges(*, tenant_id: str, user_id: str | None, project_id: str | None = None, request: ReviseCellEdgesInput, allowed_relations: tuple[CellRelation, ...]) -> CellEdgeBatchResult
```

Append full immutable revisions and advance every head by CAS.

## `contextunity.brain.storage.sqlite._cell_edges_projection`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_projection.py`

SQLite CellEdge projection and authorized-node loading.

### Class `SqliteCellEdgeProjectionLayer`

```python
class SqliteCellEdgeProjectionLayer
```

## `contextunity.brain.storage.sqlite._cell_edges_traversal`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_traversal.py`

SQLite CellEdge bounded traversal.

### Class `SqliteCellEdgeTraversalLayer`

```python
class SqliteCellEdgeTraversalLayer
```

## `contextunity.brain.storage.sqlite._cell_edges_traversal.SqliteCellEdgeTraversalLayer`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_traversal.py`

### Function `traverse_cell_graph`

```python
traverse_cell_graph(*, authorized_scope: AuthorizedSearchScope, project_id: str | None, request: TraverseCellGraphInput, allowed_relations: tuple[CellRelation, ...]) -> CellGraphTraversal
```

Traverse only current revisions whose two endpoint Cells are authorized.

## `contextunity.brain.storage.sqlite._cell_edges_validation`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_validation.py`

SQLite CellEdge evidence and endpoint validation.

### Class `SqliteCellEdgeValidationLayer`

```python
class SqliteCellEdgeValidationLayer
```

Persist immutable revisions; never use conflict-update merge semantics.

### Function `cell_edge_evidence_visible`

```python
cell_edge_evidence_visible(db: sqlite3.Connection, *, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...]) -> bool
```

Resolve evidence through the transaction-owned validation implementation.

## `contextunity.brain.storage.sqlite._cell_edges_validation.SqliteCellEdgeValidationLayer`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_cell_edges_validation.py`

### Function `resolve_cell_edge_evidence`

```python
resolve_cell_edge_evidence(db: sqlite3.Connection, *, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...]) -> bool
```

Resolve closed refs using an existing tenant-local transaction.

### Function `validate_cell_edge_endpoints`

```python
validate_cell_edge_endpoints(*, tenant_id: str, user_id: str | None, endpoint_pairs: tuple[tuple[UUID, UUID], ...]) -> tuple[bool, ...]
```

Preflight endpoint visibility before any evidence-owner lookup.

### Function `validate_cell_edge_evidence`

```python
validate_cell_edge_evidence(*, tenant_id: str, user_id: str | None, project_id: str | None, refs: tuple[CellEdgeEvidenceRef, ...]) -> bool
```

### Function `validate_cell_edge_revision_targets`

```python
validate_cell_edge_revision_targets(*, tenant_id: str, user_id: str | None, edge_ids: tuple[UUID, ...]) -> tuple[bool, ...]
```

Preflight edge and current endpoint visibility before evidence lookup.

## `contextunity.brain.storage.sqlite._schema_catalog_validation`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_catalog_validation.py`

Exact SQLite v1 catalog validation with sqlite-vec ownership checks.

### Function `sqlite_v1_catalog_is_canonical`

```python
sqlite_v1_catalog_is_canonical(db: sqlite3.Connection) -> bool
```

Return whether durable objects are canonical, including sqlite-vec shadows.

## `contextunity.brain.storage.sqlite._schema_constants`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_constants.py`

SQLite Brain v1 schema constants.

## `contextunity.brain.storage.sqlite._schema_core_catalog`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_core_catalog.py`

Private core catalog DDL owner.

### Function `core_catalog_statements`

```python
core_catalog_statements() -> tuple[str, ...]
```

## `contextunity.brain.storage.sqlite._schema_ddl`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_ddl.py`

SQLite DDL coordinator; statement group order is canonical.

### Function `build_core_ddl`

```python
build_core_ddl() -> list[str]
```

Core table DDL statements (idempotent).

## `contextunity.brain.storage.sqlite._schema_graph_enrichment`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_graph_enrichment.py`

Private graph enrichment DDL owner.

### Function `graph_enrichment_statements`

```python
graph_enrichment_statements() -> tuple[str, ...]
```

## `contextunity.brain.storage.sqlite._schema_runtime_catalog`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_runtime_catalog.py`

Private runtime catalog DDL owner.

### Function `runtime_catalog_statements`

```python
runtime_catalog_statements() -> tuple[str, ...]
```

## `contextunity.brain.storage.sqlite._schema_source_lifecycle`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_source_lifecycle.py`

SQLite v1 source-lifecycle schema facade owner.

### Function `ensure_cell_source_lifecycle_cells`

```python
ensure_cell_source_lifecycle_cells(db: sqlite3.Connection) -> None
```

Verify the v1 source-lifecycle contract without modifying an existing DB.

### Function `reject_legacy_documentation_for_clean_start`

```python
reject_legacy_documentation_for_clean_start(db: sqlite3.Connection) -> None
```

Reject documentation inventory that cannot be part of a clean v1 baseline.

## `contextunity.brain.storage.sqlite._schema_vector`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_schema_vector.py`

Private vector owner.

### Function `build_vector_ddl`

```python
build_vector_ddl(vector_dim: int) -> list[str]
```

Virtual table DDL for sqlite-vec (requires extension).

## `contextunity.brain.storage.sqlite._source_lifecycle_common`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_common.py`

Shared SQLite source-lifecycle primitives.

### Class `SourceLifecycleCommonMixin`

```python
class SourceLifecycleCommonMixin
```

Connection-bound lifecycle helpers shared by operation mixins.

### Function `manifest_hash`

```python
manifest_hash(rows: list[ManifestRow]) -> str
```

Hash the immutable manifest projection.

### Function `restore_source_history_delete_guards`

```python
restore_source_history_delete_guards(cursor: sqlite3.Cursor) -> None
```

Reinstall immutable-history delete guards after an authorized purge.

### Function `result_from_row`

```python
result_from_row(row: sqlite3.Row, *, replayed: bool) -> CellSourceResult
```

Deserialize an immutable operation receipt.

### Function `snapshot_optional_str`

```python
snapshot_optional_str(value: object, *, field: str) -> str | None
```

### Function `snapshot_ordinal`

```python
snapshot_ordinal(value: object) -> int
```

### Function `snapshot_required_str`

```python
snapshot_required_str(value: object, *, field: str) -> str
```

### Function `snapshot_visibility`

```python
snapshot_visibility(value: object) -> Literal['user', 'tenant']
```

## `contextunity.brain.storage.sqlite._source_lifecycle_common.SourceLifecycleCommonMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_common.py`

### Function `current_cell_ids`

```python
current_cell_ids(*, tenant_id: str, cell_ids: Sequence[str]) -> frozenset[str]
```

### Function `enqueue_graph_enrichment_in_transaction`

```python
enqueue_graph_enrichment_in_transaction(*, transaction: sqlite3.Connection, request: GraphEnrichmentRequest, retry_limit: int) -> object
```

### Function `get_cell_source_replay`

```python
get_cell_source_replay(*, tenant_id: str, user_id: str | None, operation_id: str, command_hash: str, producer_source_type: str) -> CellSourceResult | None
```

Read one exact durable receipt before applying mutable C0 bounds.

## `contextunity.brain.storage.sqlite._source_lifecycle_delete`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_delete.py`

SQLite soft-deletion source-lifecycle operation.

### Class `SourceLifecycleDeleteMixin`

```python
class SourceLifecycleDeleteMixin
```

Mark an active source deleted while retaining immutable history.

## `contextunity.brain.storage.sqlite._source_lifecycle_delete.SourceLifecycleDeleteMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_delete.py`

### Function `delete_cell_source`

```python
delete_cell_source(*, command: DeleteCellSourceCommand, producer_source_type: str) -> CellSourceResult
```

## `contextunity.brain.storage.sqlite._source_lifecycle_graph_cells`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_graph_cells.py`

SQLite derived document-graph Cell persistence.

### Class `SourceLifecycleGraphCellsMixin`

```python
class SourceLifecycleGraphCellsMixin
```

Expose transaction validation through the storage protocol.

### Function `insert_derived_document_graph_cells_in_transaction`

```python
insert_derived_document_graph_cells_in_transaction(*, transaction: sqlite3.Connection, snapshot: ImmutableSourceRevisionSnapshot, nodes: tuple[DerivedDocumentGraphNode, ...]) -> DerivedDocumentGraphCellReceipt
```

Persist graph-owned Cells and mint an exact receipt from insert results.

## `contextunity.brain.storage.sqlite._source_lifecycle_graph_cells.SourceLifecycleGraphCellsMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_graph_cells.py`

### Function `insert_derived_document_graph_cells_in_transaction`

```python
insert_derived_document_graph_cells_in_transaction(*, transaction: object, snapshot: ImmutableSourceRevisionSnapshot, nodes: tuple[DerivedDocumentGraphNode, ...]) -> DerivedDocumentGraphCellReceipt
```

## `contextunity.brain.storage.sqlite._source_lifecycle_ingest`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_ingest.py`

SQLite source-ingestion lifecycle operation.

### Class `SourceLifecycleIngestMixin`

```python
class SourceLifecycleIngestMixin
```

Persist source records, their immutable manifest, and enqueue work.

## `contextunity.brain.storage.sqlite._source_lifecycle_ingest.SourceLifecycleIngestMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_ingest.py`

### Function `apply_cell_source_command`

```python
apply_cell_source_command(*, command: CellSourceCommand, producer_source_type: str, graph_enrichment_retry_limit: int | None = None) -> CellSourceResult
```

## `contextunity.brain.storage.sqlite._source_lifecycle_purge`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_purge.py`

SQLite physical source-purge lifecycle operation.

### Class `SourceLifecyclePurgeMixin`

```python
class SourceLifecyclePurgeMixin
```

Erase bounded Brain-owned source data while retaining a purge receipt.

## `contextunity.brain.storage.sqlite._source_lifecycle_purge.SourceLifecyclePurgeMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_purge.py`

### Function `purge_cell_source`

```python
purge_cell_source(*, command: DeleteCellSourceCommand, producer_source_type: str, max_dependency_rows: int) -> CellSourceResult
```

## `contextunity.brain.storage.sqlite._source_lifecycle_purge_dependencies`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_purge_dependencies.py`

SQLite source-purge dependency accounting and deletion.

### Function `base_dependency_count`

```python
base_dependency_count(cursor: sqlite3.Cursor, tenant_id: str, source_id: str) -> int
```

### Function `delete_source_dependents`

```python
delete_source_dependents(cursor: sqlite3.Cursor, tenant_id: str, source_id: str, graph_cell_ids: frozenset[str], graph_edge_ids: frozenset[str], vector_cell_ids: frozenset[str], edge_command_ids: list[str], edge_ingestion_ids: list[str]) -> None
```

### Function `edge_dependency_count`

```python
edge_dependency_count(cursor: sqlite3.Cursor, tenant_id: str, source_id: str) -> int
```

### Function `has_vector_table`

```python
has_vector_table(cursor: sqlite3.Cursor) -> bool
```

### Function `receipt_dependents`

```python
receipt_dependents(cursor: sqlite3.Cursor, tenant_id: str, source_cell_ids: frozenset[str]) -> tuple[list[str], list[str]]
```

## `contextunity.brain.storage.sqlite._source_lifecycle_read`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_read.py`

SQLite immutable source-revision reader.

### Class `SourceLifecycleReadMixin`

```python
class SourceLifecycleReadMixin
```

Read active immutable manifests as graph-enrichment snapshots.

## `contextunity.brain.storage.sqlite._source_lifecycle_read.SourceLifecycleReadMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/_source_lifecycle_read.py`

### Function `read_immutable_source_revision`

```python
read_immutable_source_revision(*, tenant_id: str, source_id: uuid.UUID, source_revision_id: uuid.UUID) -> ImmutableSourceRevisionSnapshot
```

Read the exact active head and its immutable manifest projection.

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
get_trace_details(trace_id: str, *, tenant_id: str | None = None) -> JsonDict | None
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
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str | None = None, source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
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

## `contextunity.brain.storage.sqlite.cell_edges`

Path: `services/brain/src/contextunity/brain/storage/sqlite/cell_edges.py`

Revisioned canonical CellEdge storage for the SQLite backend.

### Class `CellEdgesMixin`

```python
class CellEdgesMixin
```

Compose SQLite CellEdge validation, mutation, and traversal storage.

## `contextunity.brain.storage.sqlite.cells`

Path: `services/brain/src/contextunity/brain/storage/sqlite/cells.py`

Canonical BrainCell persistence and direct reads for SQLite.

### Class `CellsMixin`

```python
class CellsMixin
```

SQLite implementation of canonical BrainCell operations.

## `contextunity.brain.storage.sqlite.cells.CellsMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/cells.py`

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
upsert_cell(*, tenant_id: str, cell_kind: CellKind, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str | None = None, source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> JsonDict
```

Upsert a Cell without crossing its immutable tenant/owner boundary.

## `contextunity.brain.storage.sqlite.codecs`

Path: `services/brain/src/contextunity/brain/storage/sqlite/codecs.py`

JSON and vector serialization helpers for SQLite storage.

### Function `fetchone_row`

```python
fetchone_row(cur: sqlite3.Cursor) -> sqlite3.Row | None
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
row_to_dict(row: sqlite3.Row) -> JsonDict
```

Convert sqlite3.Row to dict with JSON deserialization for known fields.

### Function `sqlite_cell`

```python
sqlite_cell(row: sqlite3.Row, key: str) -> object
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
get_sqlite_connection() -> sqlite3.Connection
```

Public connection accessor for internal admin and reporting adapters.

### Function `has_sqlite_vec`

```python
has_sqlite_vec() -> bool
```

Check if the sqlite vec condition is satisfied.

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AsyncContextManager[sqlite3.Connection]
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

## `contextunity.brain.storage.sqlite.graph_enrichment`

Path: `services/brain/src/contextunity/brain/storage/sqlite/graph_enrichment.py`

SQLite persistence for the private, revision-bound graph job ledger.

### Class `DocumentGraphStorageMixin`

```python
class DocumentGraphStorageMixin
```

Implement replay-safe enqueue and lease-fenced graph job transitions.

## `contextunity.brain.storage.sqlite.graph_enrichment.DocumentGraphStorageMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/graph_enrichment.py`

### Function `claim_graph_enrichment_jobs`

```python
claim_graph_enrichment_jobs(*, tenant_id: str, limit: int, claimant_id: str, lease_ttl_seconds: int) -> tuple[GraphEnrichmentClaim, ...]
```

Reap expired fences deterministically then claim a bounded ordered batch.

### Function `enqueue_graph_enrichment`

```python
enqueue_graph_enrichment(*, request: GraphEnrichmentRequest, retry_limit: int) -> GraphEnrichmentJobRef
```

Append one strict semantic identity or return its exact replay receipt.

### Function `enqueue_graph_enrichment_in_transaction`

```python
enqueue_graph_enrichment_in_transaction(*, transaction: object, request: GraphEnrichmentRequest, retry_limit: int) -> GraphEnrichmentJobRef
```

Append one semantic job in the caller-owned source transaction.

### Function `publish_fenced_in_transaction`

```python
publish_fenced_in_transaction(*, snapshot: ImmutableSourceRevisionSnapshot, batch: DerivedDocumentGraphBatch, lease: GraphEnrichmentLease, authority: 'DocumentGraphCellEdgeAuthority', prepared_edges: 'PreparedDocumentGraphCellEdgeCommand | None') -> None
```

Atomically fence, persist, and publish one exact private graph batch.

### Function `renew_graph_enrichment_lease`

```python
renew_graph_enrichment_lease(*, lease: GraphEnrichmentLease, lease_ttl_seconds: int) -> GraphEnrichmentLease
```

Extend only the current unexpired claimant fence.

### Function `transition_graph_enrichment_job`

```python
transition_graph_enrichment_job(*, transition: GraphEnrichmentTransition) -> GraphEnrichmentJob
```

Apply a compare-and-swap transition under its unexpired lease fence.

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

Stable SQLite schema facade.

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
hybrid_search(*, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, scope_match: PathMatch = 'descendants', max_depth: int | None = None, cell_kinds: list[str] | None = None, source_types: list[str] | None = None, user_id: str | None = None, metadata_filter: dict[str, str] | None = None, source_key_prefix: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2, current_only: bool = False, **_: object) -> list[CellSearchResult]
```

Hybrid vector + text search with configurable fusion.

## `contextunity.brain.storage.sqlite.source_lifecycle`

Path: `services/brain/src/contextunity/brain/storage/sqlite/source_lifecycle.py`

Public SQLite source-lifecycle facade.

### Class `SourceLifecycleMixin`

```python
class SourceLifecycleMixin
```

SQLite implementation of source revision CAS, replay, and currentness.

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

### Function `ensure_schema`

```python
ensure_schema(*, vector_dim: int = DEFAULT_EMBEDDING_DIMENSION) -> None
```

Schema is ensured on ``__init__``.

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
sqlite_row_to_json_dict(row: sqlite3.Row) -> JsonDict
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

## `contextunity.brain.storage.synapse_row_contract`

Path: `services/brain/src/contextunity/brain/storage/synapse_row_contract.py`

Canonical public BrainSynapse query-row contract.

### Function `validate_synapse_query_row`

```python
validate_synapse_query_row(row: Mapping[str, object]) -> JsonDict
```

Return one closed public row or reject a malformed durable projection.

### Function `validate_synapse_record_result`

```python
validate_synapse_record_result(row: Mapping[str, object]) -> JsonDict
```

Return the closed RecordSynapse receipt or reject malformed durable output.

### Function `validate_synapse_update_result`

```python
validate_synapse_update_result(row: Mapping[str, object]) -> JsonDict
```

Return the closed UpdateSynapseQ receipt or reject malformed durable output.

## `contextunity.brain.storage.tenant_context`

Path: `services/brain/src/contextunity/brain/storage/tenant_context.py`

Concrete tenant authority for ordinary Brain storage access.

### Function `require_concrete_tenant_id`

```python
require_concrete_tenant_id(tenant_id: object) -> str
```

Reject non-tenant and wildcard identities before storage access.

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

### Function `report_cell_edge_rejection`

```python
report_cell_edge_rejection(*, tenant_id: str, command_id: str, fault_code: CellEdgeFaultCode) -> None
```

Record one public CellEdge rejection without endpoints or evidence payload.

### Function `report_embedding_provider_failure`

```python
report_embedding_provider_failure(*, tenant_id: str, job_id: str, lease_id: str) -> None
```

Record one failed embedding provider attempt without embedding content.
