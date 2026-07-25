"""LocalSupervisor shutdown contracts."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.cli.local.supervisor import LocalSupervisor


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

    def fake_start_forge_mcp(**_kwargs: object) -> None:
        started.set()

    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "start_forge_mcp", fake_start_forge_mcp)
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=False,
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
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            brain_url="localhost:50051",
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-test"),
            ),
        ),
    )
    lease = SimpleNamespace(started=False)
    monkeypatch.setattr(
        mcp_supervisor,
        "acquire_brain_lease",
        lambda _endpoint, *, runtime_dir: lease if runtime_dir == Path("/runtime/contextunity-test") else None,
    )

    assert await supervisor.ensure_mcp_brain() is False
    assert supervisor.mcp_brain_lease is lease
    assert supervisor.grpc_servers == []


@pytest.mark.asyncio
async def test_mcp_mode_starts_brain_embedding_and_forge_lifecycle(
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

    async def fake_embedding_loop(
        *,
        brain_url: str | None = None,
        on_ready: object = None,
        write_contract_context: object = None,
    ) -> None:
        assert brain_url == "127.0.0.1:50151"
        assert getattr(write_contract_context, "lease_id", None) == "writer-lease"
        started.append("embeddings")
        assert callable(on_ready)
        on_ready()
        await asyncio.Event().wait()

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=True,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )

    def start_forge_mcp(**kwargs: object) -> None:
        mcp_options.update(kwargs)
        started.append("forge-mcp")

    monkeypatch.setattr(supervisor, "start_forge_mcp", start_forge_mcp)
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        fake_embedding_loop,
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.sleep(0)
    supervisor.shutdown_event.set()
    await task

    assert started == ["brain", "embeddings", "forge-mcp"]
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
            write_enabled=False,
            release=lambda: None,
        )
        return True

    async def forbidden_embedding_loop(**_kwargs: object) -> None:
        raise AssertionError("embedding loop must remain gated off")

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=False,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(
        supervisor,
        "start_forge_mcp",
        lambda **_kwargs: started.append("forge-mcp"),
    )
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        forbidden_embedding_loop,
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    task = asyncio.create_task(supervisor.run_mcp_forever())
    await asyncio.sleep(0)
    supervisor.shutdown_event.set()
    await task

    assert started == ["brain", "forge-mcp"]


@pytest.mark.asyncio
async def test_mcp_mode_propagates_embedding_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed required embedding consumer must stop the MCP runtime."""
    from types import SimpleNamespace

    supervisor = LocalSupervisor.__new__(LocalSupervisor)
    supervisor.dev_mode = False
    supervisor.shutdown_event = asyncio.Event()
    supervisor._shutdown_started = False
    shutdown_called = False

    async def fake_shutdown() -> None:
        nonlocal shutdown_called
        shutdown_called = True

    async def fake_ensure_brain() -> bool:
        supervisor.mcp_brain_lease = SimpleNamespace(
            lease_id="writer-lease",
            write_enabled=True,
            release=lambda: None,
        )
        return True

    async def failed_embedding_loop(**_kwargs: object) -> None:
        raise RuntimeError("embedding consumer failed")

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_doc_embeddings_enabled=True,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-tests"),
            )
        ),
    )
    monkeypatch.setattr(supervisor, "ensure_mcp_brain", fake_ensure_brain)
    monkeypatch.setattr(supervisor, "start_forge_mcp", lambda **_kwargs: None)
    monkeypatch.setattr(
        "contextunity.cli.local.doc_embeddings.run_doc_embedding_loop",
        failed_embedding_loop,
    )
    monkeypatch.setattr(supervisor, "shutdown", fake_shutdown)

    with pytest.raises(RuntimeError, match="embedding consumer failed"):
        await asyncio.wait_for(supervisor.run_mcp_forever(), timeout=0.2)

    assert shutdown_called is True


async def _async_false() -> bool:
    return False
