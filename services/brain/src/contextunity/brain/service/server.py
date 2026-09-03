"""Server entry point for gRPC service."""

from __future__ import annotations

import asyncio
import signal

from contextunity.core import (
    get_contextunit_logger,
    setup_logging,
)

from ..graph_enrichment.runner import GraphEnrichmentRunner
from ..storage.protocols.document_graph import DocumentGraphStoragePort
from ._shutdown import TaskShutdownTimeout, stop_owned_task
from .composition import BrainServerComposition, create_production_brain_server_composition

logger = get_contextunit_logger(__name__)


async def _stop_runner(task: asyncio.Task[None], stop: asyncio.Event) -> BaseException | None:
    """Stop the runner without releasing the gRPC drain while it still runs."""
    return await stop_owned_task(task, stop=stop)


def _raise_lifecycle_failures(message: str, failures: list[BaseException]) -> None:
    if not failures:
        return
    if len(failures) == 1:
        raise failures[0]
    raise BaseExceptionGroup(message, failures)


async def serve(composition: BrainServerComposition | None = None) -> None:
    """Start the gRPC server."""
    resolved_composition = composition or create_production_brain_server_composition()
    brain_config = resolved_composition.config
    setup_logging(config=brain_config, service_name="contextunity.brain")
    await resolved_composition.readiness.ensure_ready()
    server = resolved_composition.server
    brain = resolved_composition.service

    from contextunity.core.grpc_utils import graceful_shutdown, start_grpc_server

    runtime_handle = await start_grpc_server(
        server,
        "brain",
        brain_config.port,
        host=brain_config.host,
        instance_name=brain_config.instance_name,
        tenants=brain_config.tenants,
        redis_url=brain_config.redis.url,
        config=brain_config,
    )

    runner_stop = asyncio.Event()
    runner_shutdown_failures: list[BaseException] = []
    runner_task: asyncio.Task[None] | None = None

    async def _before_stop() -> None:
        runner_stop.set()
        if runner_task is None:
            return
        runner_failure = await _stop_runner(runner_task, runner_stop)
        if runner_failure is not None:
            if isinstance(runner_failure, asyncio.CancelledError):
                raise runner_failure
            runner_shutdown_failures.append(runner_failure)
            if isinstance(runner_failure, TaskShutdownTimeout):
                # graceful_shutdown logs ordinary hook Exceptions before stopping gRPC.
                # Keep the drain closed until this still-live mutator reaches a terminal state.
                raise BaseExceptionGroup(
                    "Brain runner shutdown left the service drain blocked",
                    [runner_failure, asyncio.CancelledError()],
                )

    if brain_config.graph_enrichment.enabled:
        from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort

        publication = (
            DocumentGraphPublicationPort(
                storage=brain.storage,
                cell_edges=brain.cell_edge_use_case,
                config=brain_config.graph_enrichment,
            )
            if isinstance(brain.storage, DocumentGraphStoragePort)
            else None
        )
        runner_task = asyncio.create_task(
            GraphEnrichmentRunner(
                storage=brain.storage,
                publication=publication,
                config=brain_config.graph_enrichment,
                tenants=tuple(brain_config.tenants),
                claimant_id=f"brain-server:{brain_config.instance_name}",
            ).serve(runner_stop),
            name="brain-document-graph-runner",
        )
    shutdown_task = asyncio.create_task(
        graceful_shutdown(
            server,
            "Brain",
            runtime_handle=runtime_handle,
            before_stop=_before_stop,
        ),
        name="brain-grpc-shutdown",
    )
    failures: list[BaseException] = []
    try:
        lifecycle_tasks = {shutdown_task}
        if runner_task is not None:
            lifecycle_tasks.add(runner_task)
        done, _ = await asyncio.wait(
            lifecycle_tasks,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if runner_task is not None and runner_task in done:
            try:
                await runner_task
            except BaseException as exc:
                failures.append(exc)
            else:
                failures.append(
                    RuntimeError("Brain graph enrichment runner terminated unexpectedly")
                )
            if not shutdown_task.done():
                signal.raise_signal(signal.SIGTERM)
        try:
            await shutdown_task
        except BaseException as exc:
            failures.append(exc)
    except BaseException as exc:
        failures.append(exc)
    finally:
        if runner_task is not None:
            runner_failure = await _stop_runner(runner_task, runner_stop)
            if runner_failure is not None and all(runner_failure is not item for item in failures):
                failures.append(runner_failure)
        for runner_failure in runner_shutdown_failures:
            if all(runner_failure is not item for item in failures):
                failures.append(runner_failure)
        if not shutdown_task.done():
            shutdown_task.cancel()
            try:
                await shutdown_task
            except asyncio.CancelledError:
                pass
            except BaseException as exc:
                failures.append(exc)
    _raise_lifecycle_failures("Brain runner and service lifecycle failed", failures)


if __name__ == "__main__":
    # .env loaded in serve() via get_core_config()
    asyncio.run(serve())
