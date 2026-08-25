"""Process-boundary replay readback regressions for frozen Forge jobs/v1."""

from __future__ import annotations

import hashlib
import json
import os
import selectors
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Literal, TypeAlias

import pytest
from contextunity.core.types import JsonDict, is_json_dict, is_object_list
from support.frozen_forge_jobs_v1 import create_frozen_forge_jobs_v1_database

from contextunity.forge.documentation.execution import DocumentOperation
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.identity import LocalWorkspace, resolve_workspace_root

SchemaSnapshot: TypeAlias = tuple[int, tuple[tuple[str, str, str], ...]]
TerminalScenario: TypeAlias = Literal["permanent_failure", "same_plan_drift"]


def _json_object(raw: str) -> JsonDict:
    decoded: object = json.loads(raw)
    assert is_json_dict(decoded)
    return decoded


def _schema_snapshot(database: Path) -> SchemaSnapshot:
    with sqlite3.connect(database) as connection:
        user_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        objects = tuple(
            (str(row[0]), str(row[1]), str(row[2]))
            for row in connection.execute(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
            )
        )
    return user_version, objects


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _isolated_environment(tmp_path: Path, workspace_root: Path) -> dict[str, str]:
    port = _free_port()
    home = tmp_path / "home"
    home.mkdir()
    config = tmp_path / "contextunity.yml"
    config.write_text(
        "forge:\n"
        f"  mcp_brain_port: {port}\n"
        f"  mcp_runtime_base_dir: {tmp_path / 'brain-runtime'}\n"
        f"  mcp_brain_sqlite_path: {tmp_path / 'brain.sqlite3'}\n",
        encoding="utf-8",
    )
    return os.environ | {
        "CU_CONTEXTUNITY_CONFIG_FILE": str(config),
        "CU_BRAIN_SQLITE_PATH": str(tmp_path / "brain.sqlite3"),
        "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "forge-runtime"),
        "FORGE_DATA_DIR": str(tmp_path / "forge-data"),
        "FORGE_WORKSPACE_CACHE_ROOT": str(tmp_path / "workspace-cache"),
        "FORGE_WORKSPACE_ROOT": str(workspace_root),
        "HOME": str(home),
        "MONOREPO_ROOT": str(workspace_root),
        "UV_CACHE_DIR": "/tmp/contextunity-uv-cache",
        "XDG_CACHE_HOME": str(tmp_path / "xdg-cache"),
    }


def _frozen_workspace(
    tmp_path: Path, workspace_root: Path
) -> tuple[LocalWorkspace, ForgeJobRepository]:
    workspace = resolve_workspace_root(
        workspace_root, cache_root=tmp_path / "workspace-cache"
    )
    database = workspace.cache_dir / "forge-jobs.sqlite3"
    create_frozen_forge_jobs_v1_database(database)
    return workspace, ForgeJobRepository(database)


def _workspace_root(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "first.md").write_text("# First\n", encoding="utf-8")
    (root / "docs" / "second.md").write_text("# Second\n", encoding="utf-8")
    subprocess.run(["git", "init", "--quiet", str(root)], check=True, timeout=10)
    return root


def _operations(workspace: LocalWorkspace) -> list[DocumentOperation]:
    operations: list[DocumentOperation] = []
    for source_path in ("docs/first.md", "docs/second.md"):
        path = workspace.root / source_path
        operations.append(
            {
                "operation": "upsert",
                "source_path": source_path,
                "path": str(path),
                "service": "contextunity",
                "source_group": "contextunity.docs",
                "revision": hashlib.sha256(path.read_bytes()).hexdigest(),
                "force": False,
            }
        )
    return operations


def _interrupted_job(
    repository: ForgeJobRepository,
    workspace: LocalWorkspace,
    scenario: TerminalScenario,
) -> str:
    job = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:interrupted-replay",
        revision="frozen-replay-request",
        payload={
            "service": None,
            "force": False,
            "paths": ["docs/first.md", "docs/second.md"],
            "deleted_source_paths": [],
        },
    )
    job_id = job["job_id"]
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="replay-subprocess-test")
    assert claim is not None
    repository.bind_plan(
        claim,
        plan_digest=hashlib.sha256(
            json.dumps(_operations(workspace), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        items_total=2,
    )
    if scenario == "permanent_failure":
        repository.update_progress(claim, items_total=2, items_completed=0, items_failed=1)
    else:
        repository.update_progress(claim, items_total=2, items_completed=1, items_failed=0)
    return job_id


def _read_real_stdio_status(
    environment: dict[str, str], workspace_root: Path, job_id: str
) -> JsonDict:
    process = subprocess.Popen(
        [sys.executable, "-c", "from contextunity.cli.main import app; app()", "local", "mcp"],
        cwd=workspace_root,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        start_new_session=True,
    )
    stdin = process.stdin
    stdout = process.stdout
    assert stdin is not None
    assert stdout is not None
    selector = selectors.DefaultSelector()
    selector.register(stdout, selectors.EVENT_READ)

    def request(payload: dict[str, object]) -> JsonDict:
        stdin.write(json.dumps(payload) + "\n")
        stdin.flush()
        deadline = time.monotonic() + 45
        while True:
            remaining = deadline - time.monotonic()
            assert remaining > 0, "stdio MCP response timed out"
            assert selector.select(timeout=remaining), "stdio MCP response timed out"
            line = stdout.readline()
            assert line, "stdio MCP closed stdout"
            response = _json_object(line)
            if response.get("id") == payload["id"]:
                return response

    try:
        initialized = request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "replay-subprocess-test", "version": "1"},
                },
            }
        )
        assert "result" in initialized
        stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
            + "\n"
        )
        stdin.flush()
        for request_id in range(2, 32):
            response = request(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": "tools/call",
                    "params": {"name": "get_doc_job_status", "arguments": {"job_id": job_id}},
                }
            )
            result = response.get("result")
            assert is_json_dict(result) and result.get("isError") is not True
            content = result.get("content")
            assert is_object_list(content) and content
            first: object = content[0]
            assert is_json_dict(first)
            text = first.get("text")
            assert isinstance(text, str)
            status = _json_object(text)
            if status.get("status") in {"failed", "succeeded"}:
                return status
            time.sleep(0.1)
        pytest.fail("real Forge worker did not reach a terminal state")
    finally:
        selector.close()
        process.terminate()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=30)
        if process.stderr is not None:
            process.stderr.close()


@pytest.mark.parametrize(
    ("scenario", "expected_row", "expected"),
    [
        (
            "permanent_failure",
            {
                "state": "failed",
                "error_code": "documentation_item_failed",
                "items_completed": 1,
                "items_failed": 1,
            },
            {
                "status": "failed",
                "files_total": 2,
                "files_completed": 1,
                "files_failed": 1,
                "error_code": "FORGE_DOC_JOB_FAILED",
                "failure_reason": "documentation_item_failed",
            },
        ),
        (
            "same_plan_drift",
            {
                "state": "succeeded",
                "error_code": None,
                "items_completed": 2,
                "items_failed": 0,
            },
            {
                "status": "succeeded",
                "files_total": 2,
                "files_completed": 2,
                "files_failed": 0,
                "error_code": None,
                "failure_reason": None,
            },
        ),
    ],
)
def test_frozen_v1_replay_terminal_state_survives_real_worker_and_stdio_status_readback(
    tmp_path: Path,
    scenario: TerminalScenario,
    expected_row: dict[str, object],
    expected: dict[str, object],
) -> None:
    workspace_root = _workspace_root(tmp_path)
    environment = _isolated_environment(tmp_path, workspace_root)
    workspace, repository = _frozen_workspace(tmp_path, workspace_root)
    database = workspace.cache_dir / "forge-jobs.sqlite3"
    schema_before = _schema_snapshot(database)
    job_id = _interrupted_job(repository, workspace, scenario)
    interrupted = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
    expected_interrupted = (0, 1) if scenario == "permanent_failure" else (1, 0)
    assert interrupted["state"] == "running"
    assert (interrupted["items_completed"], interrupted["items_failed"]) == expected_interrupted

    status = _read_real_stdio_status(environment, workspace_root, job_id)
    reopened_repository = ForgeJobRepository(database)
    reopened = reopened_repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
    receipt = reopened_repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=f"forge:{workspace.workspace_id}:docs/second.md",
    )

    assert {key: reopened[key] for key in expected_row} == expected_row
    assert status["job_id"] == job_id
    assert {key: status[key] for key in expected} == expected
    assert receipt is not None and receipt["job_id"] == job_id
    assert _schema_snapshot(database) == schema_before
