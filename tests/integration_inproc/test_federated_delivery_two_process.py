"""Two-process reconnect proof for the closed federated delivery protocol."""

from __future__ import annotations

import asyncio
import json
import sys
from contextvars import Token
from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core.sdk.streaming.delivery import (
    DeliveryStatusRequest,
    FinalDeliveryReceipt,
    parse_delivery_message,
)
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict, is_object_list
from contextunity.router.core.config.main import FederatedDeliverySettings, RouterConfig
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.service.stream_executors import StreamExecutorManager

_DEADLINE_SECONDS = 5.0


def _delivery_config() -> RouterConfig:
    return RouterConfig(
        federated_delivery=FederatedDeliverySettings(
            max_pending_per_project=16,
            max_message_bytes=64 * 1024,
            ack_timeout_seconds=_DEADLINE_SECONDS,
            resume_window_seconds=300,
            max_resume_attempts=1,
        )
    )


async def _process_roundtrip(
    process: asyncio.subprocess.Process,
    payload: ContextUnitPayload,
) -> JsonDict:
    assert process.stdin is not None
    process.stdin.write(json.dumps(payload).encode() + b"\n")
    await process.stdin.drain()
    return await _process_response(process)


async def _process_response(process: asyncio.subprocess.Process) -> JsonDict:
    assert process.stdout is not None
    try:
        line = await asyncio.wait_for(process.stdout.readline(), timeout=_DEADLINE_SECONDS)
    except TimeoutError:
        await _stop_process(process)
        stderr = b""
        if process.stderr is not None:
            stderr = await process.stderr.read()
        raise AssertionError(f"executor did not respond before deadline: {stderr.decode()}") from None
    if not line:
        stderr = b""
        if process.stderr is not None:
            stderr = await process.stderr.read()
        raise AssertionError(f"executor exited without a response: {stderr.decode()}")
    result: object = json.loads(line)
    if not is_json_dict(result):
        raise AssertionError(f"unexpected process payload: {type(result).__name__}")
    return result


async def _process_executor_id(process: asyncio.subprocess.Process) -> UUID:
    ready = await _process_response(process)
    raw_executor_id = ready.get("executor_id")
    if not isinstance(raw_executor_id, str):
        raise AssertionError("executor did not report an instance identifier")
    return UUID(raw_executor_id)


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    if process.stdin is not None:
        try:
            process.stdin.write(b"null\n")
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            process.stdin.close()
    try:
        await asyncio.wait_for(process.wait(), timeout=_DEADLINE_SECONDS)
    except TimeoutError:
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=_DEADLINE_SECONDS)
        except TimeoutError:
            process.kill()
            await asyncio.wait_for(process.wait(), timeout=_DEADLINE_SECONDS)


@pytest.mark.filterwarnings("ignore:This process .* is multi-threaded:DeprecationWarning")
@pytest.mark.asyncio
async def test_reconnect_status_recovers_committed_receipt_without_replaying_effect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "contextunity.router.core.config.main.get_core_config",
        _delivery_config,
    )
    token = ContextToken(
        token_id="two-process-delivery",
        user_id="user-1",
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
    )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(Path(__file__).with_name("federated_delivery_process.py")),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    token_ref: Token[ContextToken | None] | None = None
    task: asyncio.Task[object] | None = None
    try:
        token_ref = set_current_access_token(token)
        instance_id = await _process_executor_id(process)
        manager = StreamExecutorManager()
        first: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()
        manager.register("project-1", instance_id, ["write"], first)
        task = asyncio.create_task(manager.execute("project-1", "write", {"value": "one"}))
        request_payload = await asyncio.wait_for(first.get(), timeout=_DEADLINE_SECONDS)
        assert request_payload is not None

        lost = await _process_roundtrip(process, request_payload)
        assert lost["effects"] == 1
        assert manager.unregister("project-1", send_queue=first)

        replacement: asyncio.Queue[ContextUnitPayload | None] = asyncio.Queue()
        manager.register("project-1", instance_id, ["write"], replacement)
        status_payload = await asyncio.wait_for(replacement.get(), timeout=_DEADLINE_SECONDS)
        assert status_payload is not None
        assert isinstance(parse_delivery_message(status_payload), DeliveryStatusRequest)
        recovered = await _process_roundtrip(process, status_payload)
        assert recovered["effects"] == 1
        raw_messages = recovered.get("messages")
        if not is_object_list(raw_messages) or raw_messages.__len__() != 1:
            raise AssertionError("reconnect must return exactly one cached receipt")
        receipt = parse_delivery_message(raw_messages[0])
        assert isinstance(receipt, FinalDeliveryReceipt)
        assert receipt.effect_state == "committed"
        manager.resolve_receipt("project-1", receipt)

        outcome = await asyncio.wait_for(task, timeout=_DEADLINE_SECONDS)
        assert outcome.result == {"status": "stored"}
        assert replacement.empty()
    finally:
        if task is not None and not task.done():
            task.cancel()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        if token_ref is not None:
            reset_current_access_token(token_ref)
        await _stop_process(process)
    assert process.returncode == 0
