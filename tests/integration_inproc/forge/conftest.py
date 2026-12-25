"""Forge BrainAdminClient transport fixtures."""

from __future__ import annotations

from collections.abc import AsyncIterator

import grpc
import pytest
from contextunity.core import brain_pb2_grpc

from tests.integration_inproc.forge.recording_brain_servicer import RecordingBrainAdminServicer
from tests.integration_inproc.loopback import serve_loopback


@pytest.fixture
async def brain_admin_grpc_server() -> AsyncIterator[tuple[str, RecordingBrainAdminServicer]]:
    """Run the recording Brain service surface over an actual grpc.aio channel."""
    servicer = RecordingBrainAdminServicer()

    def register(server: grpc.aio.Server) -> None:
        brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)

    async with serve_loopback(register) as address:
        yield address, servicer


@pytest.fixture
def resolved_operator_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the bearer source used by the production client."""
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", "resolved-operator-bearer")
