"""Two-process reconnect proof for the closed federated delivery protocol."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from contextunity.core.sdk.streaming.delivery import (
    DeliveryStatusRequest,
    FinalDeliveryReceipt,
    parse_delivery_message,
)
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.service.stream_executors import StreamExecutorManager


async def _process_roundtrip(
    process: asyncio.subprocess.Process,
    payload: dict[str, object],
) -> Mapping[str, object]:
    assert process.stdin is not None
    assert process.stdout is not None
    process.stdin.write(json.dumps(payload).encode() + b"\n")
    await process.stdin.drain()
    line = await asyncio.wait_for(process.stdout.readline(), timeout=10)
    if not line:
        stderr = b""
        if process.stderr is not None:
            stderr = await process.stderr.read()
        raise AssertionError(f"executor exited without a response: {stderr.decode()}")
    result: object = json.loads(line)
    assert isinstance(result, Mapping)
    return result


@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded:DeprecationWarning")
@pytest.mark.asyncio
async def test_reconnect_status_recovers_committed_receipt_without_replaying_effect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "contextunity.router.core.config.main.get_core_config",
        lambda: SimpleNamespace(
            federated_delivery=SimpleNamespace(
                max_pending_per_project=16,
                max_message_bytes=64 * 1024,
                ack_timeout_seconds=2.0,
                resume_window_seconds=300,
                max_resume_attempts=1,
            )
        ),
    )
    instance_id = uuid4()
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(Path(__file__).with_name("federated_delivery_process.py")),
        str(instance_id),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    token = ContextToken(
        token_id="two-process-delivery",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
    )
    token_ref = set_current_access_token(token)
    try:
        manager = StreamExecutorManager()
        first: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
        manager.register("project-1", instance_id, ["write"], first)
        task = asyncio.create_task(manager.execute("project-1", "write", {"value": 1}))
        request_payload = await asyncio.wait_for(first.get(), timeout=2)
        assert request_payload is not None

        # The project commits and caches its receipt, but the original stream loses
        # both ACK and final response before Router observes either message.
        lost = await _process_roundtrip(process, request_payload)
        assert lost["effects"] == 1
        assert manager.unregister("project-1", send_queue=first)

        replacement: asyncio.Queue[dict[str, object] | None] = asyncio.Queue()
        manager.register("project-1", instance_id, ["write"], replacement)
        status_payload = await asyncio.wait_for(replacement.get(), timeout=2)
        assert status_payload is not None
        assert isinstance(parse_delivery_message(status_payload), DeliveryStatusRequest)
        recovered = await _process_roundtrip(process, status_payload)
        assert recovered["effects"] == 1
        messages = recovered["messages"]
        assert isinstance(messages, list) and len(messages) == 1
        receipt = parse_delivery_message(messages[0])
        assert isinstance(receipt, FinalDeliveryReceipt)
        assert receipt.effect_state == "committed"
        manager.resolve_receipt("project-1", receipt)

        outcome = await asyncio.wait_for(task, timeout=2)
        assert outcome.result == {"status": "stored"}
        assert replacement.empty()
    finally:
        reset_current_access_token(token_ref)
        if process.stdin is not None:
            process.stdin.write(b"null\n")
            await process.stdin.drain()
            process.stdin.close()
            await process.stdin.wait_closed()
        try:
            await asyncio.wait_for(process.wait(), timeout=10)
        except TimeoutError:
            process.terminate()
            await process.wait()
    assert process.returncode == 0
