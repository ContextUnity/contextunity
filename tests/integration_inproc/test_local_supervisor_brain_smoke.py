"""Real ``create_local_brain()`` smoke test — the exact factory
``contextunity local up`` (``packages/cli/src/contextunity/cli/local/
supervisor.py::start_grpc_servers``) calls, not a hand-rolled equivalent.

The existing `services/brain/tests/test_local_factory.py` only proves the
wiring (every dependency mocked: fake interceptor, fake gRPC server, fake
storage) — it never starts a real server or does a real Blackboard
write/read. This proves the actual factory boots a working Brain: real
``SqliteBrainStore``, real ``BrainPermissionInterceptor``, real
``DuckDBStore``, real embedder, real gRPC.

Sandboxes ``HOME`` to a tmp dir first — ``SqliteBrainStore()``'s
default ``db_path`` is ``~/.contextunity/brain_local.sqlite3`` (local mode
means "persist on the developer's machine" by design), which would otherwise
touch the real host filesystem from a test run.

Relies entirely on this directory's autouse ``inproc_auth_env`` fixture
(``conftest.py``) for signing backend / project identity setup and teardown
— it already configures exactly what's needed (``CU_PLATFORM_SECRET``, an
HmacBackend, project identity). Duplicating that setup/teardown manually
inside a single test risks racing the fixture's own lifecycle; every other
test in this directory relies solely on the fixture, and this one does too.
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import sqlite3
from collections.abc import Generator

import pytest
from contextunity.core import TokenBuilder

pytestmark = pytest.mark.inproc


@pytest.fixture(autouse=True)
def _isolate_brain_config(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Prevent an earlier suite lane from leaking a cached SQLite path."""
    from contextunity.brain.core.config import reset_core_config

    reset_core_config()
    yield
    reset_core_config()


def _ephemeral_port() -> int:
    """Bind an ephemeral loopback port so smoke coexists with Compose Brain :50051."""
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.asyncio
async def test_create_local_brain_serves_real_blackboard_write_read(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    db_path = tmp_path / ".contextunity" / "brain_local.sqlite3"
    monkeypatch.setenv("CU_BRAIN_SQLITE_PATH", str(db_path))

    from contextunity.brain.core.config import get_core_config as get_brain_config

    brain_config = get_brain_config()
    monkeypatch.setattr(brain_config, "shield_url", "")
    port = _ephemeral_port()
    monkeypatch.setattr(brain_config, "port", port)

    from contextunity.brain.service.local import create_local_brain

    server = await create_local_brain()
    await server.start()
    try:
        token = TokenBuilder().mint_root(
            user_ctx={},
            permissions=("memory:read", "memory:write"),
            allowed_tenants=("local-smoke",),
            ttl_s=3600.0,
        )
        from contextunity.core.sdk import BrainClient

        client = BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id="local-smoke")
        written = await client.write_blackboard(
            tenant_id="local-smoke",
            scope_path="local.smoke.step1",
            content={"hello": "local mode"},
        )
        read = await client.read_blackboard(ids=[str(written["id"])], tenant_id="local-smoke")
        records = read.get("records")
        assert isinstance(records, list)
        assert len(records) == 1
        assert records[0]["content"] == {"hello": "local mode"}
        await client.channel.close()

        # The on-disk file this test is sandboxing against actually got used —
        # proves HOME redirection worked, not that the write silently no-op'd.
        assert db_path.exists()
    finally:
        await server.stop(grace=2)


@pytest.mark.asyncio
async def test_local_brain_prunes_expired_blackboard_records_in_process(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    db_path = tmp_path / ".contextunity" / "brain_local.sqlite3"
    monkeypatch.setenv("CU_BRAIN_SQLITE_PATH", str(db_path))

    from contextunity.brain.core.config import get_core_config as get_brain_config

    brain_config = get_brain_config()
    monkeypatch.setattr(brain_config, "shield_url", "")
    monkeypatch.setattr(brain_config, "blackboard_prune_interval_seconds", 0.05)
    port = _ephemeral_port()
    monkeypatch.setattr(brain_config, "port", port)

    from contextunity.brain.service.local import create_local_brain

    server = await create_local_brain()
    await server.start()
    try:
        token = TokenBuilder().mint_root(
            user_ctx={},
            permissions=("memory:read", "memory:write"),
            allowed_tenants=("local-prune",),
            ttl_s=3600.0,
        )
        from contextunity.core.sdk import BrainClient

        client = BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id="local-prune")
        await client.write_blackboard(
            tenant_id="local-prune",
            scope_path="local.prune.step1",
            content={"expires": True},
            ttl_seconds=1,
        )
        await client.channel.close()

        with sqlite3.connect(db_path) as db:
            assert db.execute("SELECT COUNT(*) FROM blackboard").fetchone()[0] == 1

        deadline = asyncio.get_running_loop().time() + 2.5
        while asyncio.get_running_loop().time() < deadline:
            with sqlite3.connect(db_path) as db:
                count = db.execute("SELECT COUNT(*) FROM blackboard").fetchone()[0]
            if count == 0:
                break
            await asyncio.sleep(0.05)
        assert count == 0
    finally:
        await server.stop(grace=2)
