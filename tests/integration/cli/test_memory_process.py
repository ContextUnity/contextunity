"""Production CLI processes across credentials, gRPC authorization, and Brain storage."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import CellEdgesConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.context_retrieval import RetrieveContextExplanation
from contextunity.core.narrowing import as_json_dict
from contextunity.core.parsing import json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchCellsItem
from pydantic import TypeAdapter

from services.brain.tests.engram_evidence_test_support import TENANT_ID, engram_command, source_cell_id
from tests.integration.brain.engram_test_support import (
    PLATFORM_SECRET,
    brain_client,
    brain_server,
    brain_service,
    engram_config,
    serialized_test_token,
    store_local_cli_profile,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def memory_process_config() -> Generator[BrainConfig, None, None]:
    config = engram_config()
    config.cell_edges = CellEdgesConfig(enabled=True)
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _environment(tmp_path: Path, *permissions: str) -> dict[str, str]:
    config_dir = tmp_path / "config"
    config_dir.mkdir(exist_ok=True)
    env = {
        "CU_CONFIG_DIR": str(config_dir),
        "CU_PLATFORM_SECRET": PLATFORM_SECRET,
        "CU_TOKEN": serialized_test_token(*permissions),
        "PATH": os.environ["PATH"],
        "PYTHONNOUSERSITE": "1",
        "NO_COLOR": "1",
        "TERM": "dumb",
    }
    store_local_cli_profile(env)
    return env


async def _run_cli(*args: str, env: dict[str, str], cwd: Path) -> tuple[int, str, str]:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "contextunity.cli.main",
        *args,
        cwd=cwd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=20)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    assert process.returncode is not None
    return process.returncode, stdout.decode(), stderr.decode()


@pytest.mark.asyncio
async def test_memory_search_process_scopes_limits_and_distinguishes_terminal_decisions(
    tmp_path: Path, memory_process_config: BrainConfig
) -> None:
    """Render one scoped Cell before its summary and distinguish empty from gate-off."""
    store = SqliteBrainStore(str(tmp_path / "search.sqlite3"), vector_dim=8)
    for ordinal, scope in enumerate(("outside.docs", "project.docs", "project.docs")):
        await store.upsert_cell(
            tenant_id=TENANT_ID,
            cell_id=f"00000000-0000-4000-8000-00000000000{ordinal}",
            cell_kind="fact",
            content=f"process searchable sentinel {ordinal}",
            scope_path=scope,
        )
    environment = _environment(tmp_path, Permissions.BRAIN_READ)
    args = (
        "memory",
        "cells",
        "search",
        "--tenant",
        TENANT_ID,
        "--query",
        "process searchable",
        "--scope-mode",
        "exact",
        "--scope-path",
        "project.docs",
        "--limit",
        "1",
        "--json",
    )
    async with brain_server(brain_service(store), memory_process_config) as host:
        status, stdout, stderr = await _run_cli(*args, "--url", host, env=environment, cwd=tmp_path)
        assert status == 0, stderr
        items = TypeAdapter(list[SearchCellsItem]).validate_json(stdout)
        assert [item.kind for item in items] == ["cell", "summary"]
        cell, summary = items
        assert cell.kind == "cell" and summary.kind == "summary"
        assert cell.cell.content == "process searchable sentinel 1"
        assert cell.cell.scope_path == "project.docs"
        assert summary.summary.decision == "applied"
        empty_status, empty_stdout, empty_stderr = await _run_cli(
            *args, "--query", "absent needle", "--url", host, env=environment, cwd=tmp_path
        )
        assert empty_status == 0, empty_stderr
        [empty] = TypeAdapter(list[SearchCellsItem]).validate_json(empty_stdout)
        assert empty.kind == "summary" and empty.summary.decision == "applied"
    memory_process_config.search_cells = memory_process_config.search_cells.model_copy(update={"enabled": False})
    async with brain_server(brain_service(store), memory_process_config) as host:
        gate_status, gate_stdout, gate_stderr = await _run_cli(*args, "--url", host, env=environment, cwd=tmp_path)
    assert gate_status == 0, gate_stderr
    [gate] = TypeAdapter(list[SearchCellsItem]).validate_json(gate_stdout)
    assert gate.kind == "summary" and gate.summary.decision == "gate_off"
    assert len(await store.query_cells(tenant_id=TENANT_ID)) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("rejection", ["missing-token", "permission", "tenant", "bound"])
async def test_memory_search_process_rejects_without_cell_data(
    tmp_path: Path, memory_process_config: BrainConfig, rejection: str
) -> None:
    """Keep credential, authority, tenant, and bound failures distinct from empty success."""
    store = SqliteBrainStore(str(tmp_path / "denied.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id=TENANT_ID, cell_kind="fact", content="PRIVATE-PROCESS-CELL")
    permission = Permissions.ADMIN_READ if rejection == "permission" else Permissions.BRAIN_READ
    environment = _environment(tmp_path, permission)
    if rejection == "missing-token":
        environment.pop("CU_TOKEN")
        # Keep the profile and blank its token, so the refusal is about the token.
        credentials = tmp_path / "config" / "credentials.json"
        stored = as_json_dict(json_loads(credentials.read_text(encoding="utf-8")))
        profiles = as_json_dict(stored["profiles"])
        profiles = {**profiles, "local": {**as_json_dict(profiles["local"]), "token": ""}}
        credentials.write_text(json.dumps({**stored, "profiles": profiles}), encoding="utf-8")
    async with brain_server(brain_service(store), memory_process_config) as host:
        status, stdout, stderr = await _run_cli(
            "memory",
            "cells",
            "search",
            "--query",
            "PRIVATE",
            "--tenant",
            "tenant-b" if rejection == "tenant" else TENANT_ID,
            "--limit",
            "101" if rejection == "bound" else "1",
            "--json",
            "--url",
            host,
            env=environment,
            cwd=tmp_path,
        )
    assert status != 0
    assert "Unknown operator profile" not in stdout + stderr
    assert ("No operator token found" in stdout + stderr) == (rejection == "missing-token")
    assert '"kind": "cell"' not in stdout + stderr
    assert '"kind": "summary"' not in stdout + stderr
    assert "PRIVATE-PROCESS-CELL" not in stdout + stderr
    assert len(await store.query_cells(tenant_id=TENANT_ID)) == 1


@pytest.mark.asyncio
async def test_memory_retrieve_process_exposes_only_graph_or_fallback_explanation(
    tmp_path: Path, memory_process_config: BrainConfig
) -> None:
    """Expose only closed explanation fields while preserving graph and fallback outcomes."""
    store = SqliteBrainStore(str(tmp_path / "retrieve.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    environment = _environment(tmp_path, Permissions.BRAIN_READ)
    args = ("memory", "retrieve", "--explain", "--json")
    async with brain_server(brain_service(store), memory_process_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as writer:
            parent = await writer.curate_engram(engram_command(cell_id))
        for query, expected in (
            ("operator-approved source material", ("context_applied", "graph", "none", 1)),
            ("no possible keyword match", ("no_evidence", "graph_then_vector", "vector_once", 0)),
        ):
            status, stdout, stderr = await _run_cli(
                *args, "--query", query, "--url", host, env=environment, cwd=tmp_path
            )
            assert status == 0, stderr
            explanation = RetrieveContextExplanation.model_validate_json(stdout)
            assert (
                explanation.outcome,
                explanation.source,
                explanation.fallback,
                explanation.matched_ref_count,
            ) == expected
            assert set(json.loads(stdout)) == {"outcome", "source", "fallback", "matched_ref_count"}
            assert parent.markdown not in stdout
            assert str(cell_id) not in stdout
            assert str(parent.engram_id) not in stdout
    status, stdout, _ = await _run_cli(
        *args, "--query", "operator-approved source material", "--url", host, env=environment, cwd=tmp_path
    )
    assert status != 0
    assert "no_evidence" not in stdout
    assert parent.markdown not in stdout


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command",
    [("memory", "cells", "show"), ("memory", "retrieve", "--query", "ignored", "--explain", "explain")],
)
async def test_memory_process_rejects_unregistered_command_aliases(tmp_path: Path, command: tuple[str, ...]) -> None:
    """Keep exact search and retrieve entrypoints without unadmitted aliases."""
    status, stdout, stderr = await _run_cli(*command, env=_environment(tmp_path, Permissions.BRAIN_READ), cwd=tmp_path)
    assert status != 0
    assert "No such command" in stdout + stderr or "Got unexpected extra argument" in stdout + stderr
