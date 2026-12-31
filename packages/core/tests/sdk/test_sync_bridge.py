"""Contract tests for the synchronous Router streaming bridge."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from threading import Event, Lock

import pytest

pytestmark = pytest.mark.unit


def test_sync_router_stream_preserves_explicit_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep direct host selection available to non-framework callers."""
    from contextunity.core.sdk.streaming.sync_bridge import sync_router_stream

    received_hosts: list[str | None] = []

    class _ExplicitHostClient:
        def __init__(self, *, host: str | None) -> None:
            received_hosts.append(host)

        async def __aenter__(self) -> _ExplicitHostClient:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def stream_agent(
            self,
            *,
            graph_name: str,
            payload: object,
            metadata: object,
        ) -> AsyncIterator[tuple[str, dict[str, str], None]]:
            _ = graph_name, payload, metadata
            yield ("result", {"event_type": "result"}, None)

    monkeypatch.setattr(
        "contextunity.core.sdk.clients.router.RouterClient",
        _ExplicitHostClient,
    )

    events = list(
        sync_router_stream(
            graph_name="test-project:test_graph",
            payload={"input": "explicit-host"},
            host="127.0.0.1:50051",
        )
    )

    assert received_hosts == ["127.0.0.1:50051"]
    assert events == [("result", {"event_type": "result"}, None)]


def test_heartbeat_stream_bounds_pending_events_and_stops_on_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bound producer lead and stop its iterator when a sync consumer leaves."""
    from contextunity.core.sdk.streaming.sync_bridge import sync_router_stream

    producer_stopped = Event()
    produced: list[int] = []

    class _StreamingClient:
        def __init__(self, *, host: str | None) -> None:
            _ = host

        async def __aenter__(self) -> _StreamingClient:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def stream_agent(
            self,
            *,
            graph_name: str,
            payload: object,
            metadata: object,
        ) -> AsyncIterator[tuple[str, dict[str, int], None]]:
            _ = graph_name, payload, metadata
            try:
                index = 0
                while True:
                    produced.append(index)
                    yield ("event", {"index": index}, None)
                    index += 1
                    await asyncio.sleep(0.001)
            finally:
                producer_stopped.set()

    monkeypatch.setattr(
        "contextunity.core.sdk.clients.router.RouterClient",
        _StreamingClient,
    )

    stream = sync_router_stream(
        graph_name="test-project:test_graph",
        host="127.0.0.1:50051",
        heartbeat_timeout=0.1,
    )
    try:
        first = next(stream)
        assert first is not None
        assert first[0] == "event"
        time.sleep(0.03)

        assert len(produced) <= 4

        stream.close()
        assert producer_stopped.wait(1.0)
        count_at_close = len(produced)
        time.sleep(0.02)
        assert len(produced) == count_at_close
    finally:
        stream.close()
        assert producer_stopped.wait(1.0)


def test_heartbeat_stream_propagates_source_failures_and_closes_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Surface producer errors to the sync caller and close its async source."""
    from contextunity.core.sdk.streaming.sync_bridge import sync_router_stream

    source_closed = Event()

    class _FailingClient:
        def __init__(self, *, host: str | None) -> None:
            _ = host

        async def __aenter__(self) -> _FailingClient:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def stream_agent(
            self,
            *,
            graph_name: str,
            payload: object,
            metadata: object,
        ) -> AsyncIterator[tuple[str, dict[str, str], None]]:
            _ = graph_name, payload, metadata
            try:
                yield ("result", {"event_type": "result"}, None)
                raise RuntimeError("stream failed")
            finally:
                source_closed.set()

    monkeypatch.setattr(
        "contextunity.core.sdk.clients.router.RouterClient",
        _FailingClient,
    )

    stream = sync_router_stream(
        graph_name="test-project:test_graph",
        host="127.0.0.1:50051",
        heartbeat_timeout=0.1,
    )
    assert next(stream) == ("result", {"event_type": "result"}, None)
    with pytest.raises(RuntimeError, match="stream failed"):
        next(stream)

    assert source_closed.wait(1.0)


def test_heartbeat_stream_propagates_upstream_cancellation_from_empty_relay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Surface upstream cancellation while the sync consumer waits for an event."""
    from contextunity.core.sdk.streaming.sync_bridge import sync_router_stream

    source_closed = Event()

    class _CancellingClient:
        def __init__(self, *, host: str | None) -> None:
            _ = host

        async def __aenter__(self) -> _CancellingClient:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def stream_agent(
            self,
            *,
            graph_name: str,
            payload: object,
            metadata: object,
        ) -> AsyncIterator[tuple[str, dict[str, int], None]]:
            _ = graph_name, payload, metadata
            try:
                yield ("event", {"index": 0}, None)
                raise asyncio.CancelledError("upstream cancellation")
            finally:
                source_closed.set()

    monkeypatch.setattr(
        "contextunity.core.sdk.clients.router.RouterClient",
        _CancellingClient,
    )

    stream = sync_router_stream(
        graph_name="test-project:test_graph",
        host="127.0.0.1:50051",
        heartbeat_timeout=0.05,
    )
    try:
        assert next(stream) == ("event", {"index": 0}, None)
        with pytest.raises(asyncio.CancelledError, match="upstream cancellation"):
            next(stream)
        # The relay is finished, not left waiting on an empty queue.
        with pytest.raises(StopIteration):
            next(stream)
    finally:
        stream.close()

    assert source_closed.wait(1.0)


def test_heartbeat_stream_propagates_upstream_cancellation_after_full_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Drain bounded heartbeat events before surfacing upstream cancellation."""
    from contextunity.core.sdk.streaming.sync_bridge import sync_router_stream

    source_closed = Event()
    produced: list[int] = []

    class _CancellingClient:
        def __init__(self, *, host: str | None) -> None:
            _ = host

        async def __aenter__(self) -> _CancellingClient:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def stream_agent(
            self,
            *,
            graph_name: str,
            payload: object,
            metadata: object,
        ) -> AsyncIterator[tuple[str, dict[str, int], None]]:
            _ = graph_name, payload, metadata
            try:
                for index in range(3):
                    produced.append(index)
                    yield ("event", {"index": index}, None)
                raise asyncio.CancelledError("upstream cancellation after buffered events")
            finally:
                source_closed.set()

    monkeypatch.setattr(
        "contextunity.core.sdk.clients.router.RouterClient",
        _CancellingClient,
    )

    stream = sync_router_stream(
        graph_name="test-project:test_graph",
        host="127.0.0.1:50051",
        heartbeat_timeout=0.05,
    )
    try:
        events = [next(stream), next(stream), next(stream)]
        assert events == [("event", {"index": index}, None) for index in range(3)]
        assert produced == [0, 1, 2]
        with pytest.raises(asyncio.CancelledError, match="upstream cancellation after buffered events"):
            next(stream)
    finally:
        stream.close()

    assert source_closed.wait(1.0)


def test_queued_heartbeat_worker_does_not_start_source_after_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep a queued stream worker from starting after its caller closes."""
    from contextunity.core.narrowing import as_json_dict
    from contextunity.core.sdk.streaming.sync_bridge import sync_router_stream

    release_sources = Event()
    started_lock = Lock()
    started: list[int] = []
    all_workers_started = Event()

    class _SaturatingClient:
        def __init__(self, *, host: str | None) -> None:
            _ = host

        async def __aenter__(self) -> _SaturatingClient:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def stream_agent(
            self,
            *,
            graph_name: str,
            payload: object,
            metadata: object,
        ) -> AsyncIterator[tuple[str, dict[str, int], None]]:
            worker_id = -1
            raw_worker_id = as_json_dict(payload).get("worker_id")
            if isinstance(raw_worker_id, int) and not isinstance(raw_worker_id, bool):
                worker_id = raw_worker_id
            _ = graph_name, metadata
            with started_lock:
                started.append(worker_id)
                if len(started) == 10:
                    all_workers_started.set()
            while not release_sources.is_set():
                await asyncio.sleep(0.005)
                yield ("event", {"worker_id": worker_id}, None)

    monkeypatch.setattr(
        "contextunity.core.sdk.clients.router.RouterClient",
        _SaturatingClient,
    )

    active_streams = [
        sync_router_stream(
            graph_name="test-project:test_graph",
            payload={"worker_id": index},
            host="127.0.0.1:50051",
            heartbeat_timeout=0.01,
        )
        for index in range(10)
    ]
    queued_stream = sync_router_stream(
        graph_name="test-project:test_graph",
        payload={"worker_id": 10},
        host="127.0.0.1:50051",
        heartbeat_timeout=0.01,
    )
    try:
        for stream in active_streams:
            _ = next(stream)
        assert all_workers_started.wait(2.0)
        assert next(queued_stream) is None

        queued_stream.close()
        release_sources.set()
        for stream in active_streams:
            stream.close()

        with started_lock:
            assert sorted(started) == list(range(10))
    finally:
        release_sources.set()
        queued_stream.close()
        for stream in active_streams:
            stream.close()
