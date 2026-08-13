"""Local factory for ContextBrain gracefully degraded execution."""

from __future__ import annotations

import asyncio
from importlib.util import find_spec
from typing import Literal, Protocol

import grpc
from contextunity.core import brain_pb2_grpc, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError

from ..graph_enrichment.runner import GraphEnrichmentRunner
from ..storage.duckdb_store import DuckDBStore
from ..storage.sqlite import SqliteBrainStore
from .brain_service import BrainService
from .embeddings import get_embedder

logger = get_contextunit_logger(__name__)

_RUNNER_STOP_TIMEOUT_SECONDS = 2.0


async def _stop_task(
    task: asyncio.Task[None],
    *,
    timeout_seconds: float = _RUNNER_STOP_TIMEOUT_SECONDS,
) -> BaseException | None:
    """Bound cooperative shutdown, then cancel and await the owned task."""
    cancelled_by_owner = False
    if not task.done():
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=timeout_seconds)
        except TimeoutError:
            task.cancel()
            cancelled_by_owner = True
            # Keep ownership until the task is terminal; gRPC shutdown must not
            # race a cancellation-resistant storage mutator.
        except asyncio.CancelledError as cancellation:
            current_task = asyncio.current_task()
            if current_task is not None and current_task.cancelling():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    raise cancellation
                except BaseException as exc:
                    raise BaseExceptionGroup(
                        "Task cancellation and cleanup failed",
                        [cancellation, exc],
                    )
                raise cancellation
            return cancellation
        except BaseException as exc:
            return exc
    try:
        await task
    except asyncio.CancelledError as exc:
        return None if cancelled_by_owner else exc
    except BaseException as exc:
        return exc
    return None


def _raise_lifecycle_failures(message: str, failures: list[BaseException]) -> None:
    if not failures:
        return
    if len(failures) == 1:
        raise failures[0]
    raise BaseExceptionGroup(message, failures)


class _GrpcServer(Protocol):
    async def start(self) -> None: ...

    async def stop(self, grace: float | None) -> None: ...

    async def wait_for_termination(self, timeout: float | None = None) -> bool: ...


class _LocalStorageMaintenance(Protocol):
    async def prune_expired_blackboard(self, *, tenant_id: str | None = None) -> int: ...


def validate_local_vector_support(
    *, enrichment_enabled: bool, provider: str, has_sqlite_vec: bool
) -> None:
    """Fail before local startup when enabled enrichment lacks its vector runtime."""
    if not enrichment_enabled:
        return
    missing: list[str] = []
    if not has_sqlite_vec:
        missing.append("sqlite-vec")
    provider_modules = {
        "onnx": ("onnxruntime", "huggingface_hub", "numpy", "tokenizers"),
        "sentence_transformers": ("sentence_transformers",),
    }
    for module in provider_modules.get(provider, ()):
        if find_spec(module) is None:
            missing.append(module)
    if missing:
        raise ConfigurationError(
            "Local embedding enrichment requires vector support that is not installed: "
            + ", ".join(missing)
            + ". Install with: uv sync --package contextunity-cli --extra local-vectors"
        )


class LocalBrainServer:
    """gRPC server wrapper with local bounded maintenance lifecycle."""

    def __init__(
        self,
        *,
        grpc_server: _GrpcServer,
        storage: _LocalStorageMaintenance,
        graph_enrichment_runner: GraphEnrichmentRunner | None,
        prune_interval_seconds: float,
    ) -> None:
        self.grpc_server = grpc_server
        self._storage = storage
        self._graph_enrichment_runner = graph_enrichment_runner
        self._prune_interval_seconds = prune_interval_seconds
        self._prune_task: asyncio.Task[None] | None = None
        self._graph_enrichment_stop = asyncio.Event()
        self._graph_enrichment_task: asyncio.Task[None] | None = None
        self._lifecycle_state: Literal["new", "running", "stopping", "stopped"] = "new"
        self._lifecycle_lock = asyncio.Lock()

    async def start(self) -> None:
        async with self._lifecycle_lock:
            if self._lifecycle_state != "new":
                raise RuntimeError("Local Brain server may only be started once")
            try:
                await self.grpc_server.start()
                if self._graph_enrichment_runner is not None:
                    self._graph_enrichment_task = asyncio.create_task(
                        self._graph_enrichment_runner.serve(self._graph_enrichment_stop),
                        name="local-brain-document-graph-runner",
                    )
                if self._prune_interval_seconds > 0:
                    self._prune_task = asyncio.create_task(
                        self._blackboard_prune_loop(),
                        name="local-brain-blackboard-prune",
                    )
            except BaseException as primary:
                failures: list[BaseException] = [primary]
                self._lifecycle_state = "stopping"
                self._graph_enrichment_stop.set()
                for task in (self._graph_enrichment_task, self._prune_task):
                    if task is None:
                        continue
                    try:
                        task_failure = await _stop_task(task)
                    except BaseException as exc:
                        failures.append(exc)
                    else:
                        if task_failure is not None:
                            failures.append(task_failure)
                self._graph_enrichment_task = None
                self._prune_task = None
                try:
                    await self.grpc_server.stop(None)
                except BaseException as exc:
                    failures.append(exc)
                else:
                    self._lifecycle_state = "stopped"
                _raise_lifecycle_failures("Local Brain startup and cleanup failed", failures)
                raise AssertionError("unreachable: startup failure was not raised")
            self._lifecycle_state = "running"

    async def stop(self, grace: float | None = None) -> None:
        async with self._lifecycle_lock:
            if self._lifecycle_state == "stopped":
                return
            self._lifecycle_state = "stopping"
            self._graph_enrichment_stop.set()
            failures: list[BaseException] = []
            if self._graph_enrichment_task is not None:
                try:
                    runner_failure = await _stop_task(self._graph_enrichment_task)
                except BaseException as exc:
                    failures.append(exc)
                else:
                    if runner_failure is not None:
                        failures.append(runner_failure)
                if self._graph_enrichment_task.done():
                    self._graph_enrichment_task = None
            if self._prune_task is not None:
                try:
                    prune_failure = await _stop_task(self._prune_task)
                except BaseException as exc:
                    failures.append(exc)
                else:
                    if prune_failure is not None:
                        failures.append(prune_failure)
                if self._prune_task.done():
                    self._prune_task = None
            if self._graph_enrichment_task is None and self._prune_task is None:
                try:
                    await self.grpc_server.stop(grace)
                except BaseException as exc:
                    failures.append(exc)
                else:
                    self._lifecycle_state = "stopped"
            _raise_lifecycle_failures("Local Brain runner and service shutdown failed", failures)

    async def wait_for_termination(self, timeout: float | None = None) -> bool:
        if self._graph_enrichment_task is None:
            termination_failures: list[BaseException] = []
            result = False
            try:
                result = await self.grpc_server.wait_for_termination(timeout)
            except BaseException as exc:
                termination_failures.append(exc)
            try:
                await self.stop()
            except BaseException as exc:
                termination_failures.append(exc)
            _raise_lifecycle_failures(
                "Local Brain termination and maintenance shutdown failed",
                termination_failures,
            )
            return result
        grpc_termination = asyncio.create_task(
            self.grpc_server.wait_for_termination(timeout),
            name="local-brain-grpc-termination",
        )
        try:
            done, _ = await asyncio.wait(
                {grpc_termination, self._graph_enrichment_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
        except asyncio.CancelledError as cancellation:
            failures: list[BaseException] = [cancellation]
            grpc_termination.cancel()
            try:
                await grpc_termination
            except asyncio.CancelledError:
                pass
            except BaseException as exc:
                failures.append(exc)
            try:
                await self.stop()
            except BaseException as exc:
                failures.append(exc)
            _raise_lifecycle_failures(
                "Local Brain termination wait cancellation and cleanup failed",
                failures,
            )
            raise cancellation
        if self._graph_enrichment_task in done:
            failures = []
            runner_task = self._graph_enrichment_task
            expected_stop = self._graph_enrichment_stop.is_set()
            try:
                await runner_task
            except BaseException as exc:
                failures.append(exc)
            else:
                if not expected_stop:
                    failures.append(
                        RuntimeError("Local Brain graph enrichment runner terminated unexpectedly")
                    )
            self._graph_enrichment_task = None
            self._graph_enrichment_stop.set()
            if not grpc_termination.done():
                grpc_termination.cancel()
            try:
                await grpc_termination
            except asyncio.CancelledError:
                pass
            except BaseException as exc:
                failures.append(exc)
            try:
                await self.stop()
            except BaseException as exc:
                failures.append(exc)
            _raise_lifecycle_failures(
                "Local Brain runner and termination lifecycle failed",
                failures,
            )
            if expected_stop:
                return await self.grpc_server.wait_for_termination(timeout)
            raise AssertionError("unreachable: unexpected runner termination was not raised")
        failures = []
        result = False
        try:
            result = await grpc_termination
        except BaseException as exc:
            failures.append(exc)
        try:
            await self.stop()
        except BaseException as exc:
            failures.append(exc)
        _raise_lifecycle_failures(
            "Local Brain termination and runner shutdown failed",
            failures,
        )
        return result

    async def _blackboard_prune_loop(self) -> None:
        while True:
            await asyncio.sleep(self._prune_interval_seconds)
            try:
                deleted = await self._storage.prune_expired_blackboard()
            except Exception:
                logger.exception("Local Brain Blackboard prune failed")
                continue
            if deleted:
                logger.info("Local Brain Blackboard prune: deleted=%d", deleted)


async def create_local_brain() -> LocalBrainServer:
    """Create a gracefully degraded local Brain service."""
    logger.info("Initializing Local Brain Service (SqliteBrainStore)")

    from contextunity.brain.core.config import get_core_config as get_brain_config

    brain_config = get_brain_config()

    storage = SqliteBrainStore(
        db_path=brain_config.sqlite_path,
        vector_dim=brain_config.embeddings.dimension,
    )
    validate_local_vector_support(
        enrichment_enabled=brain_config.embedding_enrichment.enabled,
        provider=brain_config.embeddings.provider,
        has_sqlite_vec=storage.has_sqlite_vec(),
    )
    brain = BrainService(
        storage=storage,
        duckdb=DuckDBStore(),
        embedder=get_embedder(brain_config),
    )
    from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort

    from .interceptors import BrainPermissionInterceptor

    shield_url = brain_config.shield_url
    logger.info("Local Brain: shield_url=%s", shield_url or "(disabled)")

    server = grpc.aio.server(
        interceptors=[BrainPermissionInterceptor(shield_url=shield_url, config=brain_config)]
    )
    brain_pb2_grpc.add_BrainServiceServicer_to_server(brain, server)
    _ = server.add_insecure_port(f"127.0.0.1:{brain_config.port}")
    graph_config = getattr(brain_config, "graph_enrichment", None)
    runner = None
    if graph_config is not None:
        runner = GraphEnrichmentRunner(
            storage=storage,
            publication=DocumentGraphPublicationPort(
                storage=storage,
                cell_edges=brain.cell_edge_use_case,
                config=graph_config,
            ),
            config=graph_config,
            tenants=tuple(brain_config.tenants),
            claimant_id=f"brain-local:{brain_config.instance_name}",
        )

    return LocalBrainServer(
        grpc_server=server,
        storage=storage,
        graph_enrichment_runner=runner,
        prune_interval_seconds=getattr(brain_config, "blackboard_prune_interval_seconds", 300.0),
    )
