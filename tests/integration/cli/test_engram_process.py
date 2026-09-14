"""Cross-process proof for the public Engram CLI commands."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Generator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.consolidation import ConsolidationRequest
from contextunity.core.engrams import EngramEvidenceUuidRef, EngramKind, EngramQuery, ProposeEngramInput
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope

from tests.integration.brain.engram_test_support import (
    PLATFORM_SECRET,
    TENANT_ID,
    USER_ID,
    brain_server,
    brain_service,
    engram_command,
    engram_config,
    engram_verified_subject,
    serialized_test_token,
    source_cell_id,
)

pytestmark = pytest.mark.integration


async def _run_cli(*args: str, env: dict[str, str]) -> tuple[int, str, str]:
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "contextunity.cli.main",
        *args,
        cwd=Path.cwd(),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=15)
    except TimeoutError:
        process.kill()
        await process.wait()
        pytest.fail("Engram CLI process timed out")
    if process.returncode is None:
        raise RuntimeError("Engram CLI process did not report an exit status")
    return process.returncode, stdout.decode(), stderr.decode()


def _cli_environment(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    config_dir = tmp_path / "config"
    home.mkdir()
    config_dir.mkdir()
    return {
        "CU_CONFIG_DIR": str(config_dir),
        "CU_PLATFORM_SECRET": PLATFORM_SECRET,
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "PYTHONNOUSERSITE": "1",
    }


def _consolidation_request() -> ConsolidationRequest:
    """Build the public no-evidence request that Brain must terminate without a Worker write."""
    return ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))


def _consolidation_run_count(store: SqliteBrainStore) -> int:
    """Read the isolated test ledger to prove denied and read-only CLI calls do not add runs."""
    with store.get_sqlite_connection() as db:
        row = db.execute("SELECT COUNT(*) AS run_count FROM consolidation_runs").fetchone()
    assert row is not None
    value = row["run_count"]
    assert isinstance(value, int)
    return value


@pytest.fixture
def process_config() -> Generator[BrainConfig, None, None]:
    config = engram_config()
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_engram_cli_process_curates_reads_and_denies_non_admin_without_leak(
    tmp_path: Path, process_config: BrainConfig
) -> None:
    config = process_config
    store = SqliteBrainStore(db_path=str(tmp_path / "engrams.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    input_path = tmp_path / "engram.json"
    input_path.write_text(json.dumps(engram_command(cell_id).model_dump(mode="json")), encoding="utf-8")
    assert input_path.stat().st_size <= 1024 * 1024
    authorized = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ)
    non_admin = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.BRAIN_READ)
    environment = _cli_environment(tmp_path)

    async with brain_server(brain_service(store), config) as host:
        curate_status, curate_stdout, curate_stderr = await _run_cli(
            "memory",
            "engrams",
            "curate",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token",
            authorized,
            "--json",
            env=environment,
        )
        assert curate_status == 0, curate_stderr
        curated = json.loads(curate_stdout)
        engram_id = curated["engram_id"]
        show_status, show_stdout, show_stderr = await _run_cli(
            "memory",
            "engrams",
            "show",
            "--engram-id",
            engram_id,
            "--scope-mode",
            "tenant",
            "--url",
            host,
            "--token",
            authorized,
            "--json",
            env=environment,
        )
        list_status, list_stdout, list_stderr = await _run_cli(
            "memory", "engrams", "list", "--limit", "1", "--url", host, "--token", authorized, "--json", env=environment
        )
        denied_status, denied_stdout, denied_stderr = await _run_cli(
            "memory",
            "engrams",
            "curate",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token",
            non_admin,
            "--json",
            env=environment,
        )

    assert show_status == list_status == 0, f"show={show_stderr}; list={list_stderr}"
    assert json.loads(show_stdout) == curated
    assert json.loads(list_stdout)["engrams"] == [curated]
    [dependency] = curated["provenance"]["dependencies"]
    assert dependency["content_hash"].startswith("sha256:")
    assert dependency["manifest_hash"].startswith("sha256:")
    assert dependency["owner_user_id"] == USER_ID
    assert denied_status != 0
    denied_output = denied_stdout + denied_stderr
    assert engram_id not in denied_output
    assert "operator-approved source material" not in denied_output
    assert "engram-source.md" not in curate_stdout + show_stdout + list_stdout
    records = await store.query_engrams(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        query=EngramQuery(),
    )
    assert len(records) == 1
    assert str(records[0].engram_id) == engram_id


@pytest.mark.asyncio
async def test_engram_cli_process_proposes_draft_and_denies_non_admin_without_markdown_leak(
    tmp_path: Path, process_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "proposal.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    proposal = ProposeEngramInput(
        operation_id=uuid4(),
        markdown="# Review-only draft",
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )
    input_path = tmp_path / "proposal.json"
    input_path.write_text(proposal.model_dump_json(), encoding="utf-8")
    authorized = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ)
    non_admin = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.BRAIN_READ)
    environment = _cli_environment(tmp_path)

    async with brain_server(brain_service(store), process_config) as host:
        status, stdout, stderr = await _run_cli(
            "memory",
            "engrams",
            "propose",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token",
            authorized,
            "--json",
            env=environment,
        )
        denied_status, denied_stdout, denied_stderr = await _run_cli(
            "memory",
            "engrams",
            "propose",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token",
            non_admin,
            "--json",
            env=environment,
        )

    assert status == 0, stderr
    created = json.loads(stdout)
    assert set(created) == {"engram_id", "revision", "kind", "materialization_state", "governance_state"}
    assert created["revision"] == 1
    assert created["kind"] == "runbook"
    assert created["materialization_state"] == "draft"
    assert created["governance_state"] == "review_required"
    assert proposal.markdown not in stdout
    assert denied_status != 0
    assert proposal.markdown not in denied_stdout + denied_stderr
    records = await store.query_engrams(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        query=EngramQuery(),
    )
    assert records == ()


@pytest.mark.asyncio
async def test_consolidation_cli_process_replays_gate_off_and_reads_without_dispatch(
    tmp_path: Path, process_config: BrainConfig
) -> None:
    """Exercise production CLI, SDK, interceptor, and Brain ledger through real gRPC."""
    store = SqliteBrainStore(db_path=str(tmp_path / "consolidation.sqlite3"), vector_dim=8)
    request = _consolidation_request()
    denied_request = _consolidation_request()
    input_path = tmp_path / "consolidation.json"
    denied_input_path = tmp_path / "denied-consolidation.json"
    input_path.write_text(request.model_dump_json(), encoding="utf-8")
    denied_input_path.write_text(denied_request.model_dump_json(), encoding="utf-8")
    authorized = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ)
    non_admin = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.BRAIN_READ)
    environment = _cli_environment(tmp_path)

    async with brain_server(brain_service(store), process_config) as host:
        first_status, first_stdout, first_stderr = await _run_cli(
            "brain",
            "consolidate",
            "trigger",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token",
            authorized,
            "--json",
            env=environment,
        )
        replay_status, replay_stdout, replay_stderr = await _run_cli(
            "brain",
            "consolidate",
            "trigger",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token",
            authorized,
            "--json",
            env=environment,
        )
        first = json.loads(first_stdout)
        run_id = first["run_id"]
        assert isinstance(run_id, str)
        status_status, status_stdout, status_stderr = await _run_cli(
            "brain",
            "consolidate",
            "status",
            "--run-id",
            run_id,
            "--url",
            host,
            "--token",
            authorized,
            "--json",
            env=environment,
        )
        explain_status, explain_stdout, explain_stderr = await _run_cli(
            "brain",
            "consolidate",
            "explain",
            "--run-id",
            run_id,
            "--url",
            host,
            "--token",
            authorized,
            "--json",
            env=environment,
        )
        denied_status, denied_stdout, denied_stderr = await _run_cli(
            "brain",
            "consolidate",
            "trigger",
            "--input",
            str(denied_input_path),
            "--url",
            host,
            "--token",
            non_admin,
            "--json",
            env=environment,
        )

    assert first_status == replay_status == status_status == explain_status == 0, (
        f"first={first_stderr}; replay={replay_stderr}; status={status_stderr}; explain={explain_stderr}"
    )
    replay = json.loads(replay_stdout)
    assert first["status"] == "gate_off"
    assert first["worker_workflow_id"] is None
    assert first["worker_run_id"] is None
    assert replay == first
    expected_read = {"run": first, "next_action": "none"}
    assert json.loads(status_stdout) == expected_read
    assert json.loads(explain_stdout) == expected_read
    assert _consolidation_run_count(store) == 1
    stored = await store.get_consolidation_run(
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        run_id=UUID(run_id),
    )
    assert stored is not None
    assert stored.run.model_dump(mode="json") == first
    assert denied_status != 0
    denied_output = denied_stdout + denied_stderr
    assert run_id not in denied_output
    assert str(denied_request.operation_id) not in denied_output
