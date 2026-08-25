"""CLI process-supervision contracts for the Forge documentation worker."""

from __future__ import annotations

import json
import os
import selectors
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest


def test_local_jobs_worker_subprocess_fails_fast_without_inherited_contract() -> None:
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    )

    env = os.environ.copy()
    for name in (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    ):
        env.pop(name, None)

    completed = subprocess.run(
        [sys.executable, "-m", "contextunity.cli.local.forge_jobs_worker"],
        env=env,
        capture_output=True,
        check=False,
        timeout=10,
    )

    assert completed.returncode != 0
    assert b"RuntimeWarning" not in completed.stderr


@pytest.mark.asyncio
async def test_embedding_worker_rejects_missing_bearer_without_runtime_warning(
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
) -> None:
    from contextunity.cli.local import forge_jobs_worker
    from contextunity.core.exceptions import ConfigurationError

    expected_contract = f"sha256:{'a' * 64}"
    worker_started = False

    async def run_worker(**_kwargs: object) -> None:
        nonlocal worker_started
        worker_started = True

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.delenv("FORGE_DOCS_SERVICE_BEARER", raising=False)
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", lambda _contract: lambda: True)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)

    with pytest.raises(ConfigurationError, match="bounded service configuration"):
        await forge_jobs_worker._run_local_forge_jobs_worker(
            once=False,
            poll_seconds=1.0,
            readiness=forge_jobs_worker._ReadinessReporter(),
        )

    assert worker_started is False
    assert not [warning for warning in recwarn if issubclass(warning.category, RuntimeWarning)]


@pytest.mark.asyncio
async def test_local_jobs_worker_runs_embeddings_in_its_sanitized_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    expected_contract = f"sha256:{'a' * 64}"
    calls: list[tuple[str, object]] = []

    async def run_worker(**kwargs: object) -> None:
        calls.append(("jobs", kwargs["worker_contract"]))
        readiness = kwargs["readiness"]
        on_active = kwargs["on_active"]
        assert callable(readiness)
        assert callable(on_active)
        readiness("active")
        on_active()

    async def run_embeddings(**kwargs: object) -> None:
        calls.append(("embeddings", kwargs))

    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "bounded-writer")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", lambda _contract: lambda: True)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", lambda _service: None)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.run_doc_embedding_loop", run_embeddings)

    await forge_jobs_worker._run_local_forge_jobs_worker(
        once=False,
        poll_seconds=1.0,
        readiness=forge_jobs_worker._ReadinessReporter(),
    )

    assert calls[0] == ("jobs", expected_contract)
    assert calls[1][0] == "embeddings"
    embedding_kwargs = calls[1][1]
    assert isinstance(embedding_kwargs, dict)
    assert embedding_kwargs["brain_url"] == "127.0.0.1:50151"
    assert embedding_kwargs["service_bearer"] == "bounded-writer"
    assert embedding_kwargs["write_contract_context"].lease_id == "lease-1"


def test_stdio_launcher_terminates_and_reaps_owned_docs_worker_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    events: list[str] = []

    def killpg(pid: int, sig: signal.Signals | int) -> None:
        name = sig.name if isinstance(sig, signal.Signals) else str(sig)
        events.append(f"killpg:{pid}:{name}")
        if sig == 0:
            raise ProcessLookupError(pid)

    monkeypatch.setattr(mcp.os, "killpg", killpg)

    class WorkerProcess:
        pid = 42

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            events.append(f"wait:{timeout}")
            return 0

    mcp._terminate_docs_worker(WorkerProcess())

    assert events == ["killpg:42:SIGTERM", "wait:5.0", "killpg:42:0"]


def test_stdio_launcher_reports_worker_that_survives_escalation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, supervisor_process

    events: list[str] = []
    group_alive = True

    def killpg(pid: int, sig: signal.Signals | int) -> None:
        nonlocal group_alive
        name = sig.name if isinstance(sig, signal.Signals) else str(sig)
        events.append(f"killpg:{pid}:{name}")
        if sig == 0:
            if group_alive:
                return
            raise ProcessLookupError(pid)
        if sig is signal.SIGKILL:
            group_alive = False

    monkeypatch.setattr(mcp.os, "killpg", killpg)
    monkeypatch.setattr(supervisor_process, "_PROCESS_GROUP_TERMINATE_GRACE_SECONDS", 0.01)
    monkeypatch.setattr(supervisor_process, "_PROCESS_GROUP_KILL_GRACE_SECONDS", 0.01)

    class StuckWorkerProcess:
        pid = 43

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            events.append(f"wait:{timeout}")
            raise subprocess.TimeoutExpired("forge docs worker", timeout)

    with pytest.raises(RuntimeError, match="still running"):
        mcp._terminate_docs_worker(StuckWorkerProcess())

    assert events[0] == "killpg:43:SIGTERM"
    assert "killpg:43:SIGKILL" in events
    assert events.count("killpg:43:0") >= 2
    assert events[-1] == "wait:0.01"


def test_stdio_cleanup_kills_descendant_with_credential_and_lease_context(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A departed worker leader cannot leave an inherited writer process alive."""
    from contextunity.cli.local import mcp, supervisor_process

    marker = tmp_path / "child-inherited-context"
    child_program = (
        "import os, signal, time\n"
        "from pathlib import Path\n"
        "assert os.environ['FORGE_DOCS_SERVICE_BEARER'] == 'bounded-writer'\n"
        "assert os.environ['CU_FORGE_LOCAL_MCP_LEASE_ID'] == 'lease-1'\n"
        "Path(os.environ['CHILD_MARKER']).write_text('inherited', encoding='utf-8')\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "time.sleep(60)\n"
    )
    leader_program = (
        "import subprocess, sys\n"
        f"child = subprocess.Popen([sys.executable, '-c', {child_program!r}])\n"
        "print(child.pid, flush=True)\n"
    )
    leader = subprocess.Popen(
        [sys.executable, "-c", leader_program],
        env=os.environ
        | {
            "CHILD_MARKER": str(marker),
            "CU_FORGE_LOCAL_MCP_LEASE_ID": "lease-1",
            "FORGE_DOCS_SERVICE_BEARER": "bounded-writer",
        },
        stdout=subprocess.PIPE,
        start_new_session=True,
    )
    assert leader.stdout is not None
    child_pid = int(leader.stdout.readline())
    assert leader.wait(timeout=5) == 0
    marker_deadline = time.monotonic() + 2
    while not marker.exists() and time.monotonic() < marker_deadline:
        time.sleep(0.01)
    assert marker.read_text(encoding="utf-8") == "inherited"
    monkeypatch.setattr(supervisor_process, "_PROCESS_GROUP_TERMINATE_GRACE_SECONDS", 0.1)
    monkeypatch.setattr(supervisor_process, "_PROCESS_GROUP_KILL_GRACE_SECONDS", 0.5)

    try:
        mcp._terminate_docs_worker(leader)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                state = (Path(f"/proc/{child_pid}/stat").read_text(encoding="utf-8").split())[2]
            except FileNotFoundError:
                break
            if state == "Z":
                break
            time.sleep(0.01)
        else:
            pytest.fail("credential-bearing worker descendant survived process-group cleanup")
    finally:
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            pass
        else:
            os.kill(child_pid, signal.SIGKILL)


def test_real_stdio_mcp_shutdown_writes_only_json_rpc_to_stdout() -> None:
    """Operational teardown output must not corrupt the FastMCP stdio stream."""
    process = subprocess.Popen(
        [sys.executable, "-c", "from contextunity.cli.main import app; app()", "local", "mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    assert process.stdin is not None
    assert process.stdout is not None
    stdout_lines: list[str] = []
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)

    def request(payload: dict[str, object]) -> dict[str, object]:
        process.stdin.write(json.dumps(payload) + "\n")
        process.stdin.flush()
        deadline = time.monotonic() + 90
        while True:
            remaining = deadline - time.monotonic()
            assert remaining > 0, "stdio MCP response timed out"
            ready = selector.select(timeout=remaining)
            assert ready, "stdio MCP response timed out"
            line = process.stdout.readline()
            assert line, "stdio MCP closed stdout"
            stdout_lines.append(line)
            response = json.loads(line)
            if response.get("id") == payload["id"]:
                return response

    try:
        initialize = request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "stdio-protocol-test", "version": "1"},
                },
            }
        )
        assert "result" in initialize
        process.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}) + "\n")
        process.stdin.flush()
        tools = request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_definitions = tools.get("result", {}).get("tools")
        assert isinstance(tool_definitions, list)
        tool_names = {tool.get("name") for tool in tool_definitions if isinstance(tool, dict)}
        assert {"search_docs", "get_doc"} <= tool_names

        def call_tool(call_id: int, name: str, arguments: dict[str, object]) -> tuple[dict[str, object], str]:
            response = request(
                {
                    "jsonrpc": "2.0",
                    "id": call_id,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                }
            )
            result = response.get("result")
            assert isinstance(result, dict)
            content = result.get("content")
            assert isinstance(content, list) and content
            first_content = content[0]
            assert isinstance(first_content, dict)
            text = first_content.get("text")
            assert isinstance(text, str)
            return result, text

        search_result, search_text = call_tool(3, "search_docs", {"query": "ContextUnity", "limit": 1})
        assert search_result.get("isError") is not True
        search_payload = json.loads(search_text)
        assert isinstance(search_payload, dict)
        items = search_payload.get("items")
        assert isinstance(items, list)
        source_path = items[0].get("source_path") if items and isinstance(items[0], dict) else "docs/missing.md"
        assert isinstance(source_path, str)

        get_result, get_text = call_tool(4, "get_doc", {"source_path": source_path, "limit": 1})
        if items:
            assert get_result.get("isError") is not True
            assert json.loads(get_text).get("records")
        else:
            assert get_result.get("isError") is True
            assert get_text
    finally:
        selector.close()
        process.terminate()
        _ = process.wait(timeout=30)
        stdout_lines.extend(process.stdout.read().splitlines(keepends=True))
        assert process.stderr is not None
        _ = process.stderr.read()

    assert stdout_lines
    for line in stdout_lines:
        assert line.strip()
        assert json.loads(line).get("jsonrpc") == "2.0"
