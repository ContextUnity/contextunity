"""Disposable production stdio server for Code Map publication tests."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from contextunity.forge.config import ForgeConfig

_selector_barrier_local = threading.local()


def _install_selector_barrier() -> None:
    """Hold each test request at real selector resolution until every read overlaps."""
    ready_dir = os.environ.get("CU_TEST_SELECTOR_READY_DIR")
    if ready_dir is None:
        return
    expected = int(os.environ["CU_TEST_SELECTOR_CALLS"])
    deadline = time.monotonic() + float(os.environ.get("CU_TEST_SELECTOR_TIMEOUT", "10"))
    from contextunity.forge.workspace.code_map import index_queries

    original = getattr(index_queries, "_resolve_one")

    def barrier(connection: object, selector: str, **kwargs: object) -> object:
        if not getattr(_selector_barrier_local, "entered", False):
            _selector_barrier_local.entered = True
            marker = Path(ready_dir) / f"{os.getpid()}-{threading.get_ident()}"
            Path(ready_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                marker.touch(exist_ok=False)
            except FileExistsError as error:
                raise RuntimeError("selector barrier marker was reused") from error
            while True:
                markers = list(Path(ready_dir).iterdir())
                if len(markers) == expected:
                    break
                if len(markers) > expected:
                    raise RuntimeError("selector barrier observed duplicate request resolution")
                if time.monotonic() >= deadline:
                    raise TimeoutError("selector barrier did not observe all MCP calls")
                time.sleep(0.01)
        return original(connection, selector, **kwargs)  # type: ignore[arg-type]

    setattr(index_queries, "_resolve_one", barrier)


def _configure() -> None:
    config = ForgeConfig(
        monorepo_root=os.environ["MONOREPO_ROOT"],
        workspace_root=os.environ["FORGE_WORKSPACE_ROOT"],
        local_evidence_cache_root=os.environ["FORGE_WORKSPACE_CACHE_ROOT"],
        mcp_runtime_dir=os.environ["CU_FORGE_MCP_RUNTIME_DIR"],
        mcp_capacity_global=int(os.environ["CU_FORGE_MCP_CAPACITY_GLOBAL"]),
        mcp_capacity_heavy=int(os.environ["CU_FORGE_MCP_CAPACITY_HEAVY"]),
        mcp_capacity_long_poll=int(os.environ["CU_FORGE_MCP_CAPACITY_LONG_POLL"]),
    )
    import contextunity.forge.workspace.identity as workspace_identity
    import contextunity.forge.workspace.runtime as workspace_runtime

    workspace_identity.get_env = os.environ.get
    workspace_runtime.get_config = lambda: config
    workspace_runtime._cache_root = lambda: config.workspace_cache_root
    from contextunity.forge.workspace.identity import resolve_workspace

    expected_database = os.environ["CU_TEST_CODE_MAP_DATABASE"]
    workspace = resolve_workspace(config, cache_root=Path(config.workspace_cache_root))
    actual_database = workspace.cache_dir / "code-map.sqlite"
    if str(actual_database) != expected_database or not actual_database.is_file():
        raise RuntimeError(f"test Code Map cache mismatch: {actual_database}")


if __name__ == "__main__":
    _configure()
    _install_selector_barrier()
    from contextunity.forge.mcp.server import create_local_mcp

    create_local_mcp().run("stdio", show_banner=False)
