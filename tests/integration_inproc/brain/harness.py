"""Declarative in-process Brain gRPC harness backed by shared-cache in-memory SQLite."""

from __future__ import annotations

import importlib
import sqlite3
import types
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self, override
from uuid import uuid4

import grpc
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingEnrichmentConfig,
    EmbeddingProviderConfig,
    get_core_config,
    set_core_config,
)
from contextunity.brain.core.config.main import (
    BrainReadBulkheadConfig,
    CellEdgesConfig,
    EngramsConfig,
    EngramViewConfig,
    SynapsesConfig,
)
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.embeddings import Embedder
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.service.read_bulkhead import reset_brain_read_bulkhead
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.brain.storage.sqlite.codecs import utc_instant_text
from contextunity.core import ContextToken, TokenBuilder, brain_pb2_grpc
from contextunity.core.sdk import BrainClient
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound

from tests.integration_inproc.loopback import open_channel
from tests.integration_inproc.trace_terminal_harness import (
    terminal_trace as _build_terminal_trace,
)
from tests.integration_inproc.trace_terminal_harness import (
    terminal_trace_with_artifact_user as _build_terminal_trace_with_artifact_user,
)

if TYPE_CHECKING:
    from contextunity.core.brain_pb2_grpc import BrainServiceAsyncStub

BrainRole = Literal[
    "writer",
    "reader",
    "memory",
    "admin",
    "curator",
    "materializer",
    "trace_writer",
    "router_reader",
    "denied",
]

_ROLE_PERMISSIONS: dict[BrainRole, tuple[str, ...]] = {
    "writer": ("brain:write", "memory:write"),
    "reader": ("brain:read", "memory:read"),
    "memory": ("memory:read", "memory:write"),
    "admin": ("admin:all",),
    "curator": ("brain:write", "admin:write"),
    "materializer": ("brain:embed",),
    "trace_writer": ("trace:write",),
    "router_reader": ("brain:read", "memory:read", "memory:write", "router:execute"),
    "denied": ("worker:read",),
}

_sqlite_vec_module: types.ModuleType | None
try:
    _sqlite_vec_module = importlib.import_module("sqlite_vec")
except ImportError:
    _sqlite_vec_module = None


def _load_sqlite_vec(conn: sqlite3.Connection) -> None:
    """Load the optional sqlite-vec extension onto one connection."""
    load_ext = getattr(_sqlite_vec_module, "load", None)
    if not callable(load_ext):
        return
    conn.enable_load_extension(True)
    try:
        _ = load_ext(conn)
    finally:
        conn.enable_load_extension(False)


class _ClosingInMemoryConnection(sqlite3.Connection):
    """Close per-call shared-memory SQLite connections after commit or rollback."""

    @override
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: types.TracebackType | None,
    ) -> Literal[False]:
        try:
            _ = super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()
        return False


class InMemorySqliteBrainStore(SqliteBrainStore):
    """Zero-disk SQLite Brain store backed by a unique shared-cache memory URI.

    Maintains one anchor connection so per-call connections opened on Brain's
    SQLite worker thread share the initialized schema without creating files on
    disk. Callers close the anchor deterministically via ``await store.close()``.
    """

    def __init__(
        self,
        *,
        vector_dim: int = 8,
        vector_backend_available: bool | None = None,
    ) -> None:
        self._uri = f"file:brain_harness_{uuid4().hex}?mode=memory&cache=shared"
        self._vector_backend_override = vector_backend_available
        self.db_path = Path(self._uri)
        self.vector_dim = vector_dim
        self._anchor: sqlite3.Connection | None = sqlite3.connect(
            self._uri,
            uri=True,
            check_same_thread=False,
            timeout=30.0,
        )
        try:
            self._init_schema()
        except BaseException:
            self._close_anchor()
            raise

    @override
    def _get_connection(self, *, load_vector: bool = True) -> sqlite3.Connection:
        if self._anchor is None:
            raise RuntimeError("InMemorySqliteBrainStore is closed")
        conn = sqlite3.connect(
            self._uri,
            uri=True,
            check_same_thread=False,
            factory=_ClosingInMemoryConnection,
            timeout=30.0,
        )
        try:
            conn.row_factory = sqlite3.Row
            _ = conn.execute("PRAGMA foreign_keys=ON;")
            conn.create_function("cu_utc", 1, utc_instant_text, deterministic=True)
            if load_vector:
                _load_sqlite_vec(conn)
        except BaseException:
            conn.close()
            raise
        return conn

    @override
    def vector_backend_available(self) -> bool:
        if self._vector_backend_override is not None:
            return self._vector_backend_override
        return super().vector_backend_available()

    def _close_anchor(self) -> None:
        anchor = self._anchor
        if anchor is not None:
            self._anchor = None
            anchor.close()

    @override
    async def close(self) -> None:
        """Close the keepalive anchor connection on the SQLite worker thread."""
        self._close_anchor()


class RecordingBoundaryInterceptor(grpc.aio.ServerInterceptor):
    """Pass-through gRPC interceptor recording every invoked RPC method path."""

    def __init__(self, methods: list[str] | None = None) -> None:
        self.methods: list[str] = methods if methods is not None else []

    @override
    async def intercept_service[_TRequest, _TResponse](
        self,
        continuation: Callable[
            [grpc.HandlerCallDetails],
            Awaitable[grpc.RpcMethodHandler[_TRequest, _TResponse] | None],
        ],
        handler_call_details: grpc.HandlerCallDetails,
    ) -> grpc.RpcMethodHandler[_TRequest, _TResponse] | None:
        self.methods.append(handler_call_details.method)
        return await continuation(handler_call_details)


class BrainHarness:
    """In-process Brain gRPC test harness with zero-disk SQLite and role presets.

    ``storage`` injects a caller-owned store (file-backed, corrupt, or restarted):
    the harness serves it but never closes it, so it stays readable after exit.
    """

    terminal_trace = staticmethod(_build_terminal_trace)
    terminal_trace_with_artifact_user = staticmethod(_build_terminal_trace_with_artifact_user)

    def __init__(
        self,
        *,
        config: BrainConfig | None = None,
        vector_dim: int = 8,
        embeddings: EmbeddingProviderConfig | None = None,
        read_bulkhead: BrainReadBulkheadConfig | None = None,
        cell_edges: CellEdgesConfig | None = None,
        engrams: EngramsConfig | None = None,
        engram_view: EngramViewConfig | None = None,
        embedding_enrichment: EmbeddingEnrichmentConfig | None = None,
        synapses: SynapsesConfig | None = None,
        embedder: Embedder | None = None,
        vector_backend_available: bool | None = None,
        storage: SqliteBrainStore | None = None,
        service_factory: Callable[[SqliteBrainStore], BrainService] | None = None,
        extra_interceptors: Sequence[grpc.aio.ServerInterceptor] = (),
    ) -> None:
        self._base_config = config
        self._vector_dim = vector_dim
        self._embeddings = embeddings
        self._read_bulkhead = read_bulkhead
        self._cell_edges = cell_edges
        self._engrams = engrams
        self._engram_view = engram_view
        self._embedding_enrichment = embedding_enrichment
        self._synapses = synapses
        self._embedder = embedder
        self._vector_backend_available = vector_backend_available
        self._injected_storage = storage
        self._service_factory = service_factory
        self._extra_interceptors = tuple(extra_interceptors)
        self._token_builder = TokenBuilder()
        self._previous_config: BrainConfig | None = None
        self._config: BrainConfig | None = None
        self._storage: SqliteBrainStore | None = None
        self._server: grpc.aio.Server | None = None
        self._address: str | None = None
        self._recorded_methods: list[str] = []

    @property
    def address(self) -> str:
        if self._address is None:
            raise RuntimeError("BrainHarness must be entered via 'async with BrainHarness() as harness:'")
        return self._address

    @property
    def storage(self) -> SqliteBrainStore:
        if self._storage is None:
            raise RuntimeError("BrainHarness must be entered via 'async with BrainHarness() as harness:'")
        return self._storage

    @property
    def config(self) -> BrainConfig:
        if self._config is None:
            raise RuntimeError("BrainHarness must be entered via 'async with BrainHarness() as harness:'")
        return self._config

    @property
    def recorded_methods(self) -> list[str]:
        return self._recorded_methods

    def _resolve_config(self, base: BrainConfig) -> tuple[BrainConfig, int]:
        resolved_embeddings = self._embeddings or EmbeddingProviderConfig(
            provider="deterministic",
            dimension=self._vector_dim,
            space_id="brain-harness-v1",
        )
        resolved_dim = resolved_embeddings.dimension
        updates: dict[str, object] = {
            "debug": True if resolved_embeddings.provider == "deterministic" else base.debug,
            "postgres": base.postgres.model_copy(update={"vector_dim": resolved_dim}),
            "embeddings": resolved_embeddings,
            "cell_edges": (
                self._cell_edges
                if self._cell_edges is not None
                else base.cell_edges.model_copy(update={"enabled": True})
            ),
        }
        if self._read_bulkhead is not None:
            updates["read_bulkhead"] = self._read_bulkhead
        if self._engrams is not None:
            updates["engrams"] = self._engrams
        if self._engram_view is not None:
            updates["engram_view"] = self._engram_view
        if self._embedding_enrichment is not None:
            updates["embedding_enrichment"] = self._embedding_enrichment
        if self._synapses is not None:
            updates["synapses"] = self._synapses
        return base.model_copy(update=updates), resolved_dim

    def _build_interceptors(self, resolved_config: BrainConfig) -> list[grpc.aio.ServerInterceptor]:
        existing_recorder = next(
            (ic for ic in self._extra_interceptors if isinstance(ic, RecordingBoundaryInterceptor)),
            None,
        )
        permission_interceptor = BrainPermissionInterceptor(shield_url="", config=resolved_config)
        if existing_recorder is not None:
            self._recorded_methods = existing_recorder.methods
            return [*self._extra_interceptors, permission_interceptor]
        self._recorded_methods = []
        return [
            RecordingBoundaryInterceptor(self._recorded_methods),
            *self._extra_interceptors,
            permission_interceptor,
        ]

    async def __aenter__(self) -> Self:
        previous_config = get_core_config()
        resolved_config, resolved_dim = self._resolve_config(self._base_config or previous_config)
        self._previous_config = previous_config
        self._config = resolved_config
        try:
            set_core_config(resolved_config)
            reset_brain_read_bulkhead()
            storage = self._injected_storage or InMemorySqliteBrainStore(
                vector_dim=resolved_dim,
                vector_backend_available=self._vector_backend_available,
            )
            self._storage = storage
            servicer = (
                self._service_factory(storage)
                if self._service_factory is not None
                else BrainService(storage=storage, embedder=self._embedder)
            )
            server = grpc.aio.server(interceptors=self._build_interceptors(resolved_config))
            self._server = server
            brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            self._address = f"127.0.0.1:{port}"
        except BaseException:
            await self._teardown()
            raise
        return self

    async def _teardown(self) -> None:
        server = self._server
        storage = self._storage
        previous_config = self._previous_config
        self._server = None
        self._address = None
        self._storage = None
        self._config = None
        self._previous_config = None
        try:
            if server is not None:
                await server.stop(5.0)
        finally:
            try:
                if storage is not None and storage is not self._injected_storage:
                    await storage.close()
            finally:
                reset_brain_read_bulkhead()
                if previous_config is not None:
                    set_core_config(previous_config)

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: types.TracebackType | None,
    ) -> None:
        _ = exc_type, exc_val, exc_tb
        await self._teardown()

    def token(
        self,
        *,
        tenant: str | None = "tenant-a",
        role: BrainRole = "memory",
        permissions: tuple[str, ...] | None = None,
        project_id: str = "test-project",
        user_id: str | None = "user-a",
        ttl_s: float = 3600.0,
    ) -> ContextToken:
        """Mint a signed test ``ContextToken`` for one tenant and role preset."""
        resolved_permissions = permissions if permissions is not None else _ROLE_PERMISSIONS[role]
        allowed_tenants: tuple[str, ...] = (tenant,) if tenant is not None else ()
        return self._token_builder.mint_root(
            user_ctx={},
            permissions=resolved_permissions,
            project_binding=ProjectBound(project_id),
            allowed_tenants=allowed_tenants,
            user_id=user_id,
            ttl_s=ttl_s,
        )

    def _signing_backend(self, token: ContextToken) -> HmacBackend:
        binding = token.project_binding
        if not isinstance(binding, ProjectBound):
            raise TypeError("BrainHarness signs project-bound tokens only")
        return HmacBackend(binding.project_id, project_secret=self.config.security.platform_secret)

    def metadata(self, token: ContextToken) -> GrpcMetadata:
        """Sign one token as raw-stub call metadata accepted by the real interceptor."""
        return self._signing_backend(token).create_grpc_metadata(token)

    @asynccontextmanager
    async def stub(self) -> AsyncGenerator[BrainServiceAsyncStub]:
        """Yield the generated raw stub for malformed or unauthenticated calls."""
        async with open_channel(self.address) as channel:
            yield brain_pb2_grpc.BrainServiceStub(channel)

    @asynccontextmanager
    async def client(
        self,
        *,
        tenant: str | None = "tenant-a",
        role: BrainRole = "memory",
        token: ContextToken | None = None,
        permissions: tuple[str, ...] | None = None,
        project_id: str = "test-project",
        user_id: str | None = "user-a",
    ) -> AsyncGenerator[BrainClient]:
        """Yield an authenticated ``BrainClient`` connected to this harness."""
        resolved_token = token or self.token(
            tenant=tenant,
            role=role,
            permissions=permissions,
            project_id=project_id,
            user_id=user_id,
        )
        async with BrainClient(
            host=self.address,
            token=resolved_token,
            tenant_id=tenant,
            auth_backend=self._signing_backend(resolved_token),
        ) as brain_client:
            yield brain_client


__all__ = [
    "BrainHarness",
    "BrainRole",
    "InMemorySqliteBrainStore",
    "RecordingBoundaryInterceptor",
]
