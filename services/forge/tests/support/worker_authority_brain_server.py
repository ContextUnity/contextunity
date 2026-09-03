"""Ephemeral Brain gRPC server for real local-worker client transport tests."""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.cell_source import (
    CellSourceResult,
    decode_cell_source_command_from_contextunit,
    encode_cell_source_result,
)
from contextunity.core.narrowing import as_str
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import ContextUnitPayload


class _UnavailableEmbeddingCapability:
    """Record the real client RPC and return a deterministic non-ready capability."""

    def __init__(
        self,
        started: Path,
        observation: Path,
        blocking_ingest_started: Path | None = None,
        block_embedding_capability: bool = False,
    ) -> None:
        self._started = started
        self._observation = observation
        self._blocking_ingest_started = blocking_ingest_started
        self._block_embedding_capability = block_embedding_capability

    async def GetEmbeddingCapability(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        payload = ContextUnit.from_protobuf(request).payload
        authorization = next(
            (
                value
                for key, value in (context.invocation_metadata() or ())
                if key.lower() == "authorization"
            ),
            "",
        )
        capability: ContextUnitPayload = {
            "status": "unavailable",
            "reason_code": "test_transport",
        }
        self._observation.write_text(
            json.dumps(
                {
                    "authorization_scheme": authorization.partition(" ")[0],
                    "capability": capability,
                    "tenant_id": as_str(payload.get("tenant_id")),
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        self._started.touch()
        if self._block_embedding_capability:
            await asyncio.Event().wait()
        return ContextUnit(payload=capability).to_protobuf(contextunit_pb2)

    async def IngestDocument(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Block one real documentation-ingest RPC after the worker claims its job."""
        del request, context
        if self._blocking_ingest_started is None:
            raise RuntimeError("unexpected document ingest")
        self._blocking_ingest_started.touch()
        await asyncio.Event().wait()
        raise AssertionError("blocked document ingest resumed")


class _DocumentIngestLifecycle:
    """Block a real document-ingest RPC until the test releases one outcome."""

    def __init__(
        self,
        *,
        ingress: Path,
        release: Path,
        observation: Path,
        terminal_failure: bool,
    ) -> None:
        self._ingress = ingress
        self._release = release
        self._observation = observation
        self._terminal_failure = terminal_failure

    async def GetEmbeddingCapability(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Keep the production local-worker embedding preflight unavailable."""
        del request, context
        capability: ContextUnitPayload = {
            "status": "unavailable",
            "reason_code": "test_transport",
        }
        return ContextUnit(payload=capability).to_protobuf(contextunit_pb2)

    async def IngestDocument(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Observe one production client request before producing its controlled result."""
        payload = ContextUnit.from_protobuf(request).payload
        command = decode_cell_source_command_from_contextunit(payload)
        authorization = next(
            (
                value
                for key, value in (context.invocation_metadata() or ())
                if key.lower() == "authorization"
            ),
            "",
        )
        self._observation.write_text(
            json.dumps(
                {
                    "authorization_scheme": authorization.partition(" ")[0],
                    "record_count": len(command.records),
                    "tenant_id": command.subject.tenant_id,
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        self._ingress.touch()
        while not self._release.exists():
            await asyncio.sleep(0.01)
        if self._terminal_failure:
            await context.abort(grpc.StatusCode.PERMISSION_DENIED, "controlled terminal failure")
        result = CellSourceResult(
            outcome="created",
            source_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
            revision_id=uuid.UUID("22222222-2222-4222-8222-222222222222"),
            previous_revision_id=None,
            state="active",
            record_count=len(command.records),
            embedding_jobs_queued=0,
        )
        return ContextUnit(payload=encode_cell_source_result(result)).to_protobuf(contextunit_pb2)


@contextmanager
def unavailable_embedding_capability_server(
    runtime_dir: Path,
    *,
    block_document_ingest: bool = False,
    block_embedding_capability: bool = False,
) -> Generator[tuple[str, Path, Path], None, None]:
    """Serve one real Brain SDK capability route until the caller exits."""
    started = runtime_dir / "embedding-started"
    observation = runtime_dir / "embedding-rpc-observation.json"
    blocking_ingest_started = (
        runtime_dir / "document-ingest-started" if block_document_ingest else None
    )
    ready = threading.Event()
    stop = threading.Event()
    endpoint: list[str] = []
    failures: list[BaseException] = []

    def run() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def serve() -> None:
            server = grpc.aio.server()
            servicer = _UnavailableEmbeddingCapability(
                started,
                observation,
                blocking_ingest_started,
                block_embedding_capability,
            )
            handler = grpc.method_handlers_generic_handler(
                "contextunity.brain.BrainService",
                {
                    "GetEmbeddingCapability": grpc.unary_unary_rpc_method_handler(
                        servicer.GetEmbeddingCapability,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    ),
                    "IngestDocument": grpc.unary_unary_rpc_method_handler(
                        servicer.IngestDocument,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    ),
                },
            )
            server.add_generic_rpc_handlers((handler,))
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            endpoint.append(f"127.0.0.1:{port}")
            ready.set()
            while not stop.is_set():
                await asyncio.sleep(0.01)
            await server.stop(0)

        try:
            loop.run_until_complete(serve())
        except BaseException as error:
            failures.append(error)
            ready.set()
        finally:
            loop.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    if not ready.wait(15):
        raise TimeoutError("Brain capability server did not start")
    if failures:
        raise failures[0]
    try:
        yield endpoint[0], started, observation
    finally:
        stop.set()
        thread.join(15)
        if thread.is_alive():
            raise TimeoutError("Brain capability server did not stop")
        if failures:
            raise failures[0]


@contextmanager
def document_ingest_lifecycle_server(
    runtime_dir: Path,
    *,
    terminal_failure: bool,
) -> Generator[tuple[str, Path, Path], None, None]:
    """Serve one controlled real Brain document-ingest boundary for a worker process."""
    runtime_dir.mkdir(parents=True, exist_ok=True)
    ingress = runtime_dir / "document-ingest-entered"
    release = runtime_dir / "document-ingest-release"
    observation = runtime_dir / "document-ingest-observation.json"
    ready = threading.Event()
    stop = threading.Event()
    endpoint: list[str] = []
    failures: list[BaseException] = []

    def run() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def serve() -> None:
            server = grpc.aio.server()
            servicer = _DocumentIngestLifecycle(
                ingress=ingress,
                release=release,
                observation=observation,
                terminal_failure=terminal_failure,
            )
            handler = grpc.method_handlers_generic_handler(
                "contextunity.brain.BrainService",
                {
                    "GetEmbeddingCapability": grpc.unary_unary_rpc_method_handler(
                        servicer.GetEmbeddingCapability,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    ),
                    "IngestDocument": grpc.unary_unary_rpc_method_handler(
                        servicer.IngestDocument,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    ),
                },
            )
            server.add_generic_rpc_handlers((handler,))
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            endpoint.append(f"127.0.0.1:{port}")
            ready.set()
            while not stop.is_set():
                await asyncio.sleep(0.01)
            await server.stop(0)

        try:
            loop.run_until_complete(serve())
        except BaseException as error:
            failures.append(error)
            ready.set()
        finally:
            loop.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    if not ready.wait(15):
        raise TimeoutError("Brain document-ingest server did not start")
    if failures:
        raise failures[0]
    try:
        yield endpoint[0], ingress, observation
    finally:
        stop.set()
        thread.join(15)
        if thread.is_alive():
            raise TimeoutError("Brain document-ingest server did not stop")
        if failures:
            raise failures[0]
