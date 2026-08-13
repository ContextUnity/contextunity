"""Server entry point for gRPC service."""

from __future__ import annotations

import asyncio
import signal

import grpc
from contextunity.core import (
    brain_pb2_grpc,
    get_contextunit_logger,
    setup_logging,
)

from ..graph_enrichment.runner import GraphEnrichmentRunner
from ..storage.protocols.document_graph import DocumentGraphStoragePort
from .brain_service import BrainService

logger = get_contextunit_logger(__name__)

_RUNNER_STOP_TIMEOUT_SECONDS = 2.0


async def _stop_runner(task: asyncio.Task[None], stop: asyncio.Event) -> BaseException | None:
    """Signal, then cancel and await a runner that does not stop promptly."""
    stop.set()
    cancelled_by_owner = False
    if not task.done():
        try:
            await asyncio.wait_for(
                asyncio.shield(task),
                timeout=_RUNNER_STOP_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            task.cancel()
            cancelled_by_owner = True
            # Do not release the service drain while a mutator still owns work.
            # A cancellation-resistant runner keeps shutdown fail-closed here.
        except asyncio.CancelledError as cancellation:
            current_task = asyncio.current_task()
            if current_task is not None and current_task.cancelling():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    return cancellation
                except BaseException as exc:
                    return BaseExceptionGroup(
                        "Runner cancellation and cleanup failed",
                        [cancellation, exc],
                    )
                return cancellation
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


async def serve():
    """Start the gRPC server."""
    from contextunity.brain.core.config import get_core_config

    brain_config = get_core_config()  # Load service config once
    setup_logging(config=brain_config, service_name="contextunity.brain")

    # Build interceptor list: security + domain permission checks
    from .interceptors import BrainPermissionInterceptor

    interceptors: list[grpc.aio.ServerInterceptor] = [
        BrainPermissionInterceptor(
            shield_url=brain_config.shield_url,
            config=brain_config,
        ),
    ]

    server = grpc.aio.server(
        interceptors=interceptors,
        options=(
            ("grpc.so_reuseport", 1 if brain_config.grpc_reuse_port else 0),
            ("grpc.max_send_message_length", 50 * 1024 * 1024),
            ("grpc.max_receive_message_length", 50 * 1024 * 1024),
        ),
    )

    brain = BrainService()
    from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort

    # Verify the migration-owned schema; startup never bootstraps lifecycle DDL.
    await brain.storage.ensure_schema(
        vector_dim=brain_config.postgres.vector_dim,
        allow_canonical_lifecycle_bootstrap=False,
    )

    brain_pb2_grpc.add_BrainServiceServicer_to_server(brain, server)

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
    publication = (
        DocumentGraphPublicationPort(
            storage=brain.storage,
            cell_edges=brain.cell_edge_use_case,
            config=brain_config.graph_enrichment,
        )
        if isinstance(brain.storage, DocumentGraphStoragePort)
        else None
    )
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
        done, _ = await asyncio.wait(
            {runner_task, shutdown_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if runner_task in done:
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
