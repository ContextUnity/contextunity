"""LocalSupervisor shutdown contracts."""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.cli.local.supervisor import LocalSupervisor


@pytest.fixture(autouse=True)
def _runtime_operational_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "contextunity.cli.local.mcp_brain_runtime.runtime_operational_env",
        lambda *_args, **_kwargs: {
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
            "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "300",
            "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "2000",
            "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
            "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "0",
        },
    )


@pytest.mark.asyncio
async def test_run_forever_shutdowns_on_cancellation(monkeypatch: pytest.MonkeyPatch) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    shutdown_called = asyncio.Event()

    async def fake_run_embedded() -> None:
        await asyncio.Event().wait()

    async def fake_shutdown() -> None:
        shutdown_called.set()

    monkeypatch.setattr(supervisor, "_run_embedded", fake_run_embedded)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.local.mcp_supervisor.credential_restart_delay",
        lambda _bearer: 86_100.0,
    )

    task = asyncio.create_task(supervisor.run_forever())
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert shutdown_called.is_set()


@pytest.mark.asyncio
async def test_mcp_mode_shutdowns_owned_processes_on_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor.mcp_brain_lease = None
    shutdown_called = asyncio.Event()
    started = asyncio.Event()

    async def fake_ensure_brain() -> bool:
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=lambda: None,
        )
        return False

    async def fake_shutdown() -> None:
        shutdown_called.set()

    def fake_start_forge_mcp(**_kwargs: object) -> str:
        started.set()
        return "reader"

    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "start_forge_mcp", fake_start_forge_mcp)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.local.mcp_supervisor.credential_restart_delay",
        lambda _bearer: 86_100.0,
    )
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.wait_for(started.wait(), timeout=1)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert shutdown_called.is_set()


@pytest.mark.asyncio
async def test_mcp_mode_reuses_reachable_brain(monkeypatch: pytest.MonkeyPatch) -> None:
    """MCP mode records a borrower lease when the shared Brain is reused."""
    from types import SimpleNamespace

    from contextunity.cli.local import mcp_supervisor

    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.grpc_servers = []
    supervisor._workspace_root = Path("/validated/contextunity")
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            brain_url="localhost:50051",
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-test"),
                mcp_brain_read_deadline_ms=30_000,
            ),
        ),
    )
    lease = SimpleNamespace(started=False)
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    monkeypatch.setattr(
        mcp_supervisor,
        "acquire_brain_lease",
        lambda _endpoint, *, runtime_dir, workspace_root, brain_env_overrides: (
            lease
            if runtime_dir == Path("/runtime/contextunity-test")
            and workspace_root == Path("/validated/contextunity")
            and brain_env_overrides["CU_PLATFORM_SECRET"] == "s" * 64
            else None
        ),
    )

    assert await supervisor.ensure_mcp_brain() is False
    assert supervisor.mcp_brain_lease is lease
    assert supervisor.grpc_servers == []


@pytest.mark.asyncio
async def test_mcp_mode_routes_embeddings_to_the_owned_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    started: list[str] = []

    mcp_options: dict[str, object] = {}

    async def fake_shutdown() -> None:
        return None

    async def fake_ensure_brain() -> bool:
        started.append("brain")
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=lambda: None,
        )
        return True

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )

    def start_forge_mcp(**kwargs: object) -> str:
        mcp_options.update(kwargs)
        started.append("forge-mcp")
        return "reader"

    monkeypatch.setattr(supervisor, "start_forge_mcp", start_forge_mcp)
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.local.mcp_supervisor.credential_restart_delay",
        lambda _bearer: 86_100.0,
    )

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.sleep(0)
    supervisor.shutdown_event.set()
    await task

    assert started == ["brain", "forge-mcp"]
    assert mcp_options["write_enabled"] is True
    assert getattr(mcp_options["write_contract_context"], "lease_id") == "writer-lease"


@pytest.mark.asyncio
async def test_mcp_mode_respects_disabled_doc_embeddings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The configured embedding gate must control the HTTP MCP lifecycle."""
    from types import SimpleNamespace

    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    started: list[str] = []

    async def fake_shutdown() -> None:
        return None

    async def fake_ensure_brain() -> bool:
        started.append("brain")
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="read-only-lease",
            write_enabled=True,
            release=lambda: None,
        )
        return True

    async def forbidden_embedding_loop(**_kwargs: object) -> None:
        raise AssertionError("embedding loop must remain gated off")

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(
        supervisor,
        "start_forge_mcp",
        lambda **_kwargs: started.append("forge-mcp") or "reader",
    )
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        forbidden_embedding_loop,
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.local.mcp_supervisor.credential_restart_delay",
        lambda _bearer: 86_100.0,
    )

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.sleep(0)
    supervisor.shutdown_event.set()
    await task

    assert started == ["brain", "forge-mcp"]


@pytest.mark.asyncio
async def test_mcp_mode_rejects_incompatible_lease_before_forge_initialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An incompatible borrower must release its lease without starting Forge."""
    from types import SimpleNamespace

    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    released: list[bool] = []

    async def fake_ensure_brain() -> bool:
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="read-only-lease",
            write_enabled=False,
            release=lambda: released.append(True),
        )
        return False

    async def fake_shutdown() -> None:
        return None

    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(
        supervisor,
        "start_forge_mcp",
        lambda **_kwargs: pytest.fail("incompatible lease must exit before Forge initialization"),
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        await supervisor.run_mcp_forever()

    assert released == [True]


async def _async_false() -> bool:
    return False


@pytest.mark.asyncio
async def test_mcp_mode_confines_runtime_secret_to_brain_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor

    owner = SimpleNamespace(mcp_brain_lease=None, workspace_root=Path("/validated/contextunity"))
    runtime_dir = Path("/runtime/contextunity-test")
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_runtime_dir=runtime_dir,
                mcp_brain_read_deadline_ms=30_000,
            )
        ),
    )
    monkeypatch.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)

    def acquire(endpoint: str, **kwargs: object) -> SimpleNamespace:
        captured.update(endpoint=endpoint, **kwargs)
        return SimpleNamespace(started=False)

    monkeypatch.setattr(mcp_supervisor, "acquire_brain_lease", acquire)

    assert await mcp_supervisor.ensure_mcp_brain(owner) is False
    assert captured == {
        "endpoint": "127.0.0.1:50151",
        "runtime_dir": runtime_dir,
        "workspace_root": Path("/validated/contextunity"),
        "brain_env_overrides": {
            "CU_PLATFORM_SECRET": "s" * 64,
            "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": "30000",
        },
    }


@pytest.mark.asyncio
async def test_mcp_mode_expires_credential_then_shutdowns_and_releases_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor

    events: list[str] = []
    owner = SimpleNamespace(
        dev_mode=False,
        shutdown_event=asyncio.Event(),
        mcp_brain_lease=None,
    )

    class Lease:
        lease_id = "lease-1"
        write_enabled = True

        def release(self) -> None:
            events.append("release")

    async def ensure() -> bool:
        owner.mcp_brain_lease = Lease()
        return True

    def start(**_kwargs: object) -> str:
        events.append("start")
        return "reader-bearer"

    async def shutdown() -> None:
        events.append("shutdown")

    owner.ensure_mcp_brain = ensure
    owner.start_forge_mcp = start
    owner.shutdown = shutdown
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_brain_runtime_dir=Path("/runtime/test"))),
    )
    monkeypatch.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(mcp_supervisor, "credential_restart_delay", lambda _bearer: 0.0)

    await mcp_supervisor.run_mcp_lifecycle(owner)

    assert events == ["start", "shutdown", "release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.parametrize("child_name", ("forge-mcp", "forge-jobs-worker"))
@pytest.mark.asyncio
async def test_mcp_child_death_fails_lifecycle_then_releases_lease(
    monkeypatch: pytest.MonkeyPatch,
    child_name: str,
) -> None:
    from contextunity.cli.local import mcp_supervisor

    events: list[str] = []
    owner = SimpleNamespace(
        dev_mode=False,
        shutdown_event=asyncio.Event(),
        subprocesses={},
        mcp_brain_lease=None,
    )

    class Lease:
        lease_id = "lease-1"
        write_enabled = True

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            events.append("release")

    async def ensure() -> bool:
        owner.mcp_brain_lease = Lease()
        return True

    def start(**_kwargs: object) -> str:
        owner.subprocesses[child_name] = SimpleNamespace(poll=lambda: 17)
        return "reader"

    async def shutdown() -> None:
        events.append("shutdown")

    owner.ensure_mcp_brain = ensure
    owner.start_forge_mcp = start
    owner.shutdown = shutdown
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_brain_runtime_dir=Path("/runtime/test"))),
    )
    monkeypatch.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(mcp_supervisor, "credential_restart_delay", lambda _bearer: 86_100.0)

    with pytest.raises(RuntimeError, match=child_name):
        await asyncio.wait_for(mcp_supervisor.run_mcp_lifecycle(owner), timeout=1)

    assert events == ["shutdown", "release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.asyncio
async def test_mcp_brain_death_fails_lifecycle_then_releases_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor

    events: list[str] = []
    owner = SimpleNamespace(
        dev_mode=False,
        shutdown_event=asyncio.Event(),
        subprocesses={},
        mcp_brain_lease=None,
    )

    class Lease:
        lease_id = "lease-1"
        write_enabled = True

        @staticmethod
        def runtime_alive() -> bool:
            return False

        def release(self) -> None:
            events.append("release")

    async def ensure() -> bool:
        owner.mcp_brain_lease = Lease()
        return True

    async def shutdown() -> None:
        events.append("shutdown")

    owner.ensure_mcp_brain = ensure
    owner.start_forge_mcp = lambda **_kwargs: "reader"
    owner.shutdown = shutdown
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_brain_runtime_dir=Path("/runtime/test"))),
    )
    monkeypatch.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(mcp_supervisor, "credential_restart_delay", lambda _bearer: 86_100.0)

    with pytest.raises(RuntimeError, match="managed runtime exited or its source contract changed"):
        await asyncio.wait_for(mcp_supervisor.run_mcp_lifecycle(owner), timeout=1)

    assert events == ["shutdown", "release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.asyncio
async def test_mcp_cleanup_retains_lease_while_writer_survives() -> None:
    from contextunity.cli.local.mcp_supervisor import _cleanup_mcp_lifecycle

    released = False

    def release() -> None:
        nonlocal released
        released = True

    async def shutdown() -> None:
        return None

    owner = SimpleNamespace(
        mcp_brain_lease=SimpleNamespace(release=release),
        subprocesses={"forge-jobs-worker": SimpleNamespace(poll=lambda: None)},
        shutdown=shutdown,
    )

    errors = await _cleanup_mcp_lifecycle(owner)

    assert not released
    assert owner.mcp_brain_lease is not None
    assert [str(error) for error in errors] == [
        "Local MCP Brain lease retained while background writers remain active: forge-jobs-worker"
    ]


@pytest.mark.asyncio
async def test_cancelled_brain_acquisition_reclaims_lease_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_supervisor

    started = threading.Event()
    complete = threading.Event()
    released: list[str] = []
    owner = SimpleNamespace(mcp_brain_lease=None, workspace_root=Path("/validated/contextunity"))

    class Lease:
        started = False

        def release(self) -> None:
            released.append("release")

    def acquire(*_args: object, **_kwargs: object) -> Lease:
        started.set()
        assert complete.wait(timeout=1)
        return Lease()

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_runtime_dir=Path("/runtime/test"),
                mcp_brain_read_deadline_ms=30_000,
            )
        ),
    )
    monkeypatch.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    monkeypatch.setattr(mcp_supervisor, "acquire_brain_lease", acquire)

    task = asyncio.create_task(mcp_supervisor.ensure_mcp_brain(owner))
    assert await asyncio.to_thread(started.wait, 1)
    task.cancel()
    await asyncio.sleep(0)
    complete.set()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert released == ["release"]
    assert owner.mcp_brain_lease is None
