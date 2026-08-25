"""Ephemeral Brain gRPC server for real local-worker client transport tests."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.narrowing import as_str
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import ContextUnitPayload


class _UnavailableEmbeddingCapability:
    """Record the real client RPC and return a deterministic non-ready capability."""

    def __init__(self, started: Path, observation: Path) -> None:
        self._started = started
        self._observation = observation

    async def GetEmbeddingCapability(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[
            contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit
        ],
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
        return ContextUnit(payload=capability).to_protobuf(contextunit_pb2)


@contextmanager
def unavailable_embedding_capability_server(
    runtime_dir: Path,
) -> Generator[tuple[str, Path, Path], None, None]:
    """Serve one real Brain SDK capability route until the caller exits."""
    started = runtime_dir / "embedding-started"
    observation = runtime_dir / "embedding-rpc-observation.json"
    ready = threading.Event()
    stop = threading.Event()
    endpoint: list[str] = []
    failures: list[BaseException] = []

    def run() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def serve() -> None:
            server = grpc.aio.server()
            servicer = _UnavailableEmbeddingCapability(started, observation)
            handler = grpc.method_handlers_generic_handler(
                "contextunity.brain.BrainService",
                {
                    "GetEmbeddingCapability": grpc.unary_unary_rpc_method_handler(
                        servicer.GetEmbeddingCapability,
                        request_deserializer=contextunit_pb2.ContextUnit.FromString,
                        response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
                    )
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
