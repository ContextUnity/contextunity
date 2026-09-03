"""Concurrent private-secret creation evidence for local MCP Brain runtime."""

from __future__ import annotations

import multiprocessing
import stat
from pathlib import Path

import pytest

pytestmark = pytest.mark.forge_mcp


def _create_runtime_secret(runtime_dir: str, barrier: object) -> None:
    from contextunity.cli.local.mcp_brain_runtime import local_mcp_platform_secret

    wait = getattr(barrier, "wait")
    wait(timeout=5)
    _ = local_mcp_platform_secret("127.0.0.1:50151", runtime_dir=Path(runtime_dir))


@pytest.mark.integration
def test_concurrent_first_use_creates_one_private_runtime_secret(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(3)
    processes = [context.Process(target=_create_runtime_secret, args=(str(runtime_dir), barrier)) for _ in range(2)]
    started_processes = processes[:0]
    primary_error: BaseException | None = None
    try:
        for process in processes:
            process.start()
            started_processes.append(process)
        barrier.wait(timeout=5)
        for process in processes:
            process.join(timeout=5)

        assert [process.exitcode for process in processes] == [0, 0]
        assert stat.S_IMODE(runtime_dir.stat().st_mode) == 0o700
        secrets = list(runtime_dir.glob("*.secret"))
        assert len(secrets) == 1
        assert stat.S_IMODE(secrets[0].stat().st_mode) == 0o600
    except BaseException as error:
        primary_error = error
        raise
    finally:
        cleanup_error: BaseException | None = None
        for process in started_processes:
            try:
                if process.is_alive():
                    process.terminate()
                process.join(timeout=5)
                if process.is_alive():
                    process.kill()
                    process.join(timeout=5)
                process.close()
            except BaseException as error:
                if cleanup_error is None:
                    cleanup_error = error
        if primary_error is None and cleanup_error is not None:
            raise cleanup_error
