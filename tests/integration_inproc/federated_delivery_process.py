#!/usr/bin/env python3
"""Isolated child process for the federated-delivery reconnect proof."""

from __future__ import annotations

import json
import queue
import sys
from typing import Any
from uuid import UUID

from contextunity.core.sdk.streaming.bidi import (
    FederatedToolCallContext,
    _DeliveryCache,
    _handle_delivery_request,
    _queue_message,
    _status_receipt,
)
from contextunity.core.sdk.streaming.delivery import (
    DeliveryRequest,
    DeliveryStatusRequest,
    parse_delivery_message,
)
from google.protobuf.json_format import MessageToDict


def main(instance_id: str) -> None:
    """Retain one process-local delivery cache across JSON-lines sessions."""
    cache = _DeliveryCache(16)
    effects = 0
    executor_id = UUID(instance_id)

    def handler(
        _tool: str,
        _args: dict[str, object],
        _ctx: FederatedToolCallContext,
    ) -> dict[str, object]:
        nonlocal effects
        effects += 1
        return {"status": "stored"}

    for line in sys.stdin:
        command: object = json.loads(line)
        if command is None:
            return
        message = parse_delivery_message(command)
        responses: queue.Queue[Any] = queue.Queue()
        if isinstance(message, DeliveryRequest):
            _handle_delivery_request(
                message,
                tool_handler=handler,
                project_id="project-1",
                allowed_tools=frozenset({"write"}),
                allowed_tenants=("tenant-1",),
                executor_instance_id=executor_id,
                cache=cache,
                response_queue=responses,
            )
        elif isinstance(message, DeliveryStatusRequest):
            _queue_message(
                _status_receipt(message, executor_id, cache),
                "project-1",
                responses,
            )
        else:
            raise AssertionError(f"unexpected message: {type(message).__name__}")
        wire_messages: list[dict[str, object]] = []
        while not responses.empty():
            wire = responses.get_nowait()
            if wire is not None:
                wire_messages.append(MessageToDict(wire.payload))
        print(json.dumps({"effects": effects, "messages": wire_messages}), flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: federated_delivery_process.py EXECUTOR_INSTANCE_ID")
    main(sys.argv[1])
