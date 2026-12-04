"""Real ``create_local_brain()`` smoke test — the exact factory
``contextunity local up`` (``packages/cli/src/contextunity/cli/local/
supervisor.py::start_grpc_servers``) calls, not a hand-rolled equivalent.

The existing `services/brain/tests/test_local_factory.py` only proves the
wiring (every dependency mocked: fake interceptor, fake gRPC server, fake
storage) — it never starts a real server or does a real Blackboard
write/read. This proves the actual factory boots a working Brain: real
``SqliteBrainStore``, real ``BrainPermissionInterceptor``, real
``DuckDBStore``, real embedder, real gRPC.

Sandboxes ``HOME`` and pins ``CU_BRAIN_SQLITE_PATH`` to a tmp dir first — the
default ``SqliteBrainStore`` path is ``<config dir>/db/brain.sqlite3`` (local
mode means "persist on the developer's machine" by design), which would
otherwise touch the real host filesystem from a test run.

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
from contextlib import contextmanager
from pathlib import Path

import pytest
from contextunity.core import TokenBuilder
from contextunity.core.sdk.payload import get_dict_list, get_json_dict, get_required_str

pytestmark = pytest.mark.inproc


def _ephemeral_port() -> int:
    """Bind an ephemeral loopback port so smoke coexists with Compose Brain :50051."""
    with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _isolate_local_brain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    prune_interval_seconds: float | None = None,
) -> Generator[tuple[Path, int], None, None]:
    """Reset Brain config, sandbox SQLite onto tmp_path, and bind an ephemeral port."""
    from contextunity.brain.core.config import get_core_config as get_brain_config
    from contextunity.brain.core.config import reset_core_config
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig

    reset_core_config()
    monkeypatch.setenv("HOME", str(tmp_path))
    db_path = tmp_path / ".contextunity" / "brain_local.sqlite3"
    monkeypatch.setenv("CU_BRAIN_SQLITE_PATH", str(db_path))
    brain_config = get_brain_config()
    monkeypatch.setattr(brain_config, "local_mode", True)
    monkeypatch.setattr(brain_config, "redis", RedisConfig(enabled=False))
    monkeypatch.setattr(
        brain_config,
        "security",
        SharedSecurityConfig(platform_secret="test-secret-1234"),
    )
    monkeypatch.setattr(brain_config, "shield_url", "")
    if prune_interval_seconds is not None:
        monkeypatch.setattr(brain_config, "blackboard_prune_interval_seconds", prune_interval_seconds)
    port = _ephemeral_port()
    monkeypatch.setattr(brain_config, "port", port)
    try:
        yield db_path, port
    finally:
        reset_core_config()


def _blackboard_row_count(db_path: Path) -> int:
    with sqlite3.connect(db_path) as db:
        row = db.execute("SELECT COUNT(*) FROM blackboard").fetchone()
    if row is None:
        pytest.fail("blackboard COUNT query returned no row")
    count = row[0]
    if not isinstance(count, int):
        pytest.fail("blackboard COUNT was not an int")
    return count


@pytest.mark.asyncio
async def test_create_local_brain_serves_real_blackboard_write_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.local import create_local_brain
    from contextunity.core.sdk import BrainClient

    with _isolate_local_brain(tmp_path, monkeypatch) as (db_path, port):
        server = await create_local_brain()
        await server.start()
        try:
            token = TokenBuilder().mint_root(
                user_ctx={},
                permissions=("memory:read", "memory:write"),
                allowed_tenants=("local-smoke",),
                ttl_s=3600.0,
            )
            client = BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id="local-smoke")
            written = await client.write_blackboard(
                tenant_id="local-smoke",
                scope_path="local.smoke.step1",
                content={"hello": "local mode"},
            )
            record_id = get_required_str(written, "id", label="written.id")
            read = await client.read_blackboard(ids=[record_id], tenant_id="local-smoke")
            records = get_dict_list(read, "records")
            assert len(records) == 1
            assert get_json_dict(records[0], "content") == {"hello": "local mode"}
            await client.channel.close()

            # The on-disk file this test is sandboxing against actually got used —
            # proves HOME redirection worked, not that the write silently no-op'd.
            assert db_path.exists()
        finally:
            await server.stop(grace=2)


@pytest.mark.asyncio
async def test_local_brain_prunes_expired_blackboard_records_in_process(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.local import create_local_brain
    from contextunity.core.sdk import BrainClient

    with _isolate_local_brain(tmp_path, monkeypatch, prune_interval_seconds=0.05) as (db_path, port):
        server = await create_local_brain()
        await server.start()
        try:
            token = TokenBuilder().mint_root(
                user_ctx={},
                permissions=("memory:read", "memory:write"),
                allowed_tenants=("local-prune",),
                ttl_s=3600.0,
            )
            client = BrainClient(host=f"127.0.0.1:{port}", token=token, tenant_id="local-prune")
            await client.write_blackboard(
                tenant_id="local-prune",
                scope_path="local.prune.step1",
                content={"expires": True},
                ttl_seconds=1,
            )
            await client.channel.close()

            assert _blackboard_row_count(db_path) == 1

            count = 1
            deadline = asyncio.get_running_loop().time() + 2.5
            while asyncio.get_running_loop().time() < deadline:
                count = _blackboard_row_count(db_path)
                if count == 0:
                    break
                await asyncio.sleep(0.05)
            assert count == 0
        finally:
            await server.stop(grace=2)
